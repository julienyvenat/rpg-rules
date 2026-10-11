"""Appariement FR↔EN des entités.

Principe (docs/spec-v1.md) : on apparie sur des champs neutres en langue, jamais en comparant les textes.

1. Les `data` des deux langues sont neutres : les entités dont le `data` est identique (après les
   conversions d'unités faites à l'analyse) forment un groupe. Un groupe d'une entité par langue est apparié
   d'office. Les identifiants de classe, d'aptitude, de colonne et de don, qui dérivent d'un nom, sont
   traduits par position (aptitudes et colonnes dans l'ordre du document) ou via l'appariement déjà fait.
2. Les groupes de plusieurs entités (états, termes du glossaire, objets magiques jumeaux…) sont départagés
   par une empreinte neutre : nombres et dés extraits (unités converties) et liens croisés
   vers/depuis des entités déjà appariées. La prose, sa longueur et sa mise en forme ne comptent pas.
   Une paire n'est retenue que si elle est le meilleur choix des deux côtés avec une marge suffisante.
3. Ce qui reste est apparié par `PAIRING_ERRATA` (errata.py, avec preuve de page). Toute entité restante,
   FR ou EN, non appariée ou appariée deux fois, est une erreur bloquante.
4. Les écarts de `data` entre PDF (`DATA_DIVERGENCES`) sont listés dans errata.py ; tout autre écart bloque.
"""
from __future__ import annotations

import json
import copy
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import units
from .align import hungarian
from .errata import DATA_DIVERGENCES, PAIRING_ERRATA
from .monsters import KEYWORDS as MONSTER_KEYWORDS

PLAIN_TYPES = ["spell", "monster", "magic_item", "equipment", "glossary_term", "species", "feat"]
MARGIN = 1.0  # écart de coût minimal avec le deuxième meilleur candidat, des deux côtés
MAX_ROUNDS = 8
REF_WEIGHT = 4.0
FP_WEIGHT = 1.0

_EN_UNIT = re.compile(r"(\d[\d,]*)(?:-| )?(foot|feet|ft\.?|miles?|pounds?|lb\.?)\b", re.IGNORECASE)
_FR_UNIT = re.compile(r"(\d+(?:,\d+)?)(?:[   ])?(m|km|kg)\b")
_THOUSANDS = re.compile(r"(?<=\d)[   ,](?=\d{3}\b)")
_TOKEN = re.compile(r"\d+d\d+|\d+")


def dumps(x) -> str:
    return json.dumps(x, sort_keys=True, ensure_ascii=False)


# --- empreinte neutre -------------------------------------------------------------------------------------


def _numbers(md: str, lang: str) -> Counter:
    out: Counter = Counter()
    if lang == "en":
        for m in _EN_UNIT.finditer(md):
            u = m.group(2).lower()
            kind = "ft" if u.startswith("f") else "mi" if u.startswith("mi") else "lb"
            out[m.group(1).replace(",", "") + kind] += 1
        rest = _EN_UNIT.sub(" ", md)
    else:
        for m in _FR_UNIT.finditer(md):
            try:
                if m.group(2) == "m":
                    out[f"{units.m_to_ft(m.group(1))}ft"] += 1
                elif m.group(2) == "km":
                    out[f"{units.km_to_miles(m.group(1))}mi"] += 1
                else:
                    out[f"{units.kg_to_lb(m.group(1))}lb".replace(".0lb", "lb")] += 1
            except units.UnitError:
                out["?"] += 1
        rest = _FR_UNIT.sub(" ", md)
    rest = _THOUSANDS.sub("", rest)
    return out + Counter(_TOKEN.findall(rest))


@dataclass
class Fingerprint:
    numbers: Counter


def fingerprint(md: str, lang: str) -> Fingerprint:
    return Fingerprint(_numbers(md, lang))


def _jaccard_cost(a, b) -> float:
    if isinstance(a, Counter):
        union = sum((a | b).values())
        return 1 - (sum((a & b).values()) / union if union else 1)
    union = len(a | b)
    return 1 - (len(a & b) / union if union else 1)


def fingerprint_cost(a: Fingerprint, b: Fingerprint) -> float:
    return 3 * _jaccard_cost(a.numbers, b.numbers)


# --- appariement ------------------------------------------------------------------------------------------


@dataclass
class PairResult:
    pairs: dict[str, str] = field(default_factory=dict)  # id FR provisoire -> id EN
    methods: dict[str, str] = field(default_factory=dict)  # id FR -> méthode
    fr_data: dict[str, dict] = field(default_factory=dict)  # id FR -> data traduit dans l'espace des ids EN
    fr_localized: dict[str, dict] = field(default_factory=dict)  # mêmes identifiants neutres que data
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class Pairer:
    def __init__(self, en: dict[str, list[dict]], fr: dict[str, list[dict]]):
        self.en, self.fr = en, fr
        self.res = PairResult()
        for lang, entities in (("en", en), ("fr", fr)):
            counts = Counter(e["id"] for items in entities.values() for e in items)
            for entity_id, count in sorted(counts.items()):
                if count > 1:
                    self.error(f"{lang}: identifiant en double : {entity_id} ({count} entités)")
        self.en_by_id = {e["id"]: e for v in en.values() for e in v}
        self.fr_by_id = {e["id"]: e for v in fr.values() for e in v}
        self.rev: dict[str, str] = {}
        self.fr_view: dict[str, dict] = {e["id"]: e["data"] for v in fr.values() for e in v}
        self.divergences_used: set[str] = set()
        self.fp: dict[tuple[str, str], Fingerprint] = {}

    # outils
    def error(self, msg: str) -> None:
        self.res.errors.append(msg)

    def link(self, fr_id: str, en_id: str, method: str) -> None:
        if fr_id in self.res.pairs or en_id in self.rev:
            self.error(f"entité appariée deux fois : {fr_id} / {en_id}")
            return
        self.res.pairs[fr_id] = en_id
        self.rev[en_id] = fr_id
        self.res.methods[fr_id] = method

    def unpaired(self, typ: str) -> tuple[list[dict], list[dict]]:
        return (
            [e for e in self.en.get(typ, []) if e["id"] not in self.rev],
            [f for f in self.fr.get(typ, []) if f["id"] not in self.res.pairs],
        )

    def fingerprint(self, e: dict, lang: str) -> Fingerprint:
        key = (lang, e["id"])
        if key not in self.fp:
            self.fp[key] = fingerprint(e["text_md"][lang], lang)
        return self.fp[key]

    # écarts de données déclarés
    def apply_divergences(self) -> None:
        for en_id, d in sorted(DATA_DIVERGENCES.items()):
            en, fr = self.en_by_id.get(en_id), self.fr_by_id.get(d["fr_id"])
            if en is None or fr is None:
                self.error(f"errata obsolète : écart de données {en_id} / {d['fr_id']} introuvable")
                continue
            data = dict(self.fr_view[fr["id"]])
            for key, v in d["fields"].items():
                if data.get(key) != v["fr"] or en["data"].get(key) != v["en"]:
                    self.error(f"errata obsolète : écart de données {en_id} {key}")
                    continue
                data[key] = v["en"]
                self.res.warnings.append(
                    f"{en_id}: {key} = {v['fr']} en FR et {v['en']} en EN, écart connu de la source (errata)"
                )
            self.fr_view[fr["id"]] = data

    # groupes de données identiques
    def groups(self, typ: str) -> list[tuple[list[dict], list[dict]]]:
        ge, gf = defaultdict(list), defaultdict(list)
        for e in self.unpaired(typ)[0]:
            ge[dumps(e["data"])].append(e)
        for f in self.unpaired(typ)[1]:
            gf[dumps(self.fr_view[f["id"]])].append(f)
        out = []
        for k in sorted(set(ge) | set(gf)):
            E, F = ge.get(k, []), gf.get(k, [])
            if len(E) != len(F):
                self.error(
                    f"{typ}: {len(F)} entité(s) FR contre {len(E)} EN avec des données neutres identiques : "
                    f"FR {sorted(f['id'] for f in F)} / EN {sorted(e['id'] for e in E)}"
                )
                continue
            out.append((E, F))
        return out

    def pair_plain(self, typ: str) -> list[tuple[list[dict], list[dict]]]:
        ambiguous = []
        for E, F in self.groups(typ):
            if len(E) == 1:
                self.link(F[0]["id"], E[0]["id"], "data")
            else:
                ambiguous.append((E, F))
        return ambiguous

    # classes, sous-classes, origines : identifiants dérivés de noms
    def _class_signature(self, e: dict, lang: str) -> str:
        d = e["data"]
        prog = [
            [r["level"], r["proficiency_bonus"], r["spell_slots"], len(r["features"]),
             [r["columns"][k] for k in e["localized"][lang]["progression_columns"]]]
            for r in d["progression"]
        ]
        sig = {k: d[k] for k in d if k not in ("features", "subclasses", "progression")}
        sig |= {"progression": prog, "feature_levels": [f["level"] for f in d["features"]], "n_sub": len(d["subclasses"])}
        return dumps(sig)

    def pair_classes(self) -> None:
        ge, gf = defaultdict(list), defaultdict(list)
        for e in self.en["class"]:
            ge[self._class_signature(e, "en")].append(e)
        for f in self.fr["class"]:
            gf[self._class_signature(f, "fr")].append(f)
        for k in sorted(set(ge) | set(gf)):
            E, F = ge.get(k, []), gf.get(k, [])
            if len(E) == len(F) == 1:
                self.link(F[0]["id"], E[0]["id"], "data")
            else:
                self.error(
                    f"class: appariement impossible sur les données neutres : EN {[e['id'] for e in E]} / "
                    f"FR {[f['id'] for f in F]}"
                )
        for f in self.fr["class"]:
            e = self.en_by_id.get(self.res.pairs.get(f["id"], ""))
            if e is None:
                continue
            fm = self._translate_class(f, e)
            self.fr_view[f["id"]] = fm

    def _feature_map(self, fe: list[dict], ee: list[dict], what: str) -> dict[str, str]:
        m: dict[str, str] = {}
        reverse: dict[str, str] = {}
        if [x["level"] for x in fe] != [x["level"] for x in ee]:
            self.error(f"{what}: niveaux des aptitudes différents entre FR et EN")
            return m
        for a, b in zip(fe, ee):
            if m.setdefault(a["feature_id"], b["feature_id"]) != b["feature_id"]:
                self.error(f"{what}: aptitude {a['feature_id']} appariée à deux aptitudes EN")
            if reverse.setdefault(b["feature_id"], a["feature_id"]) != a["feature_id"]:
                self.error(f"{what}: aptitude EN {b['feature_id']} appariée à deux aptitudes FR")
        return m

    def _translate_localized(self, f: dict, features: dict[str, str], columns: dict[str, str] | None = None) -> None:
        loc = copy.deepcopy(f["localized"]["fr"])
        for feature in loc["features"]:
            fid = feature["feature_id"]
            if fid not in features:
                self.error(f"{f['id']}: description FR sans aptitude neutre : {fid}")
                continue
            feature["feature_id"] = features[fid]
        if columns is not None:
            loc["progression_columns"] = [columns.get(k, k) for k in loc["progression_columns"]]
        self.res.fr_localized[f["id"]] = loc

    def _translate_class(self, f: dict, e: dict) -> dict:
        d = dict(f["data"])
        fm = self._feature_map(f["data"]["features"], e["data"]["features"], e["id"])
        d["features"] = [{"level": x["level"], "feature_id": fm.get(x["feature_id"], x["feature_id"])} for x in d["features"]]
        fc, ec = f["localized"]["fr"]["progression_columns"], e["localized"]["en"]["progression_columns"]
        if len(fc) != len(ec):
            self.error(f"{e['id']}: nombre de colonnes de progression différent entre FR et EN")
        ck = dict(zip(fc, ec))
        self._translate_localized(f, fm, ck)
        prog = []
        for r in d["progression"]:
            r = dict(r)
            r["features"] = sorted(fm.get(x, x) for x in r["features"])
            r["columns"] = {ck.get(k, k): v for k, v in r["columns"].items()}
            prog.append(r)
        d["progression"] = prog
        return d

    def pair_subclasses(self) -> None:
        by_class_en = defaultdict(list)
        for e in self.en["subclass"]:
            by_class_en[e["data"]["class_id"]].append(e)
        by_class_fr = defaultdict(list)
        for f in self.fr["subclass"]:
            by_class_fr[self.res.pairs.get(f["data"]["class_id"], "?" + f["data"]["class_id"])].append(f)
        for cid in sorted(set(by_class_en) | set(by_class_fr)):
            E, F = by_class_en.get(cid, []), by_class_fr.get(cid, [])
            sig = lambda e: [x["level"] for x in e["data"]["features"]]
            ge, gf = defaultdict(list), defaultdict(list)
            for e in E:
                ge[dumps(sig(e))].append(e)
            for f in F:
                gf[dumps(sig(f))].append(f)
            for k in sorted(set(ge) | set(gf)):
                a, b = ge.get(k, []), gf.get(k, [])
                if len(a) == len(b) == 1:
                    self.link(b[0]["id"], a[0]["id"], "classe")
                else:
                    self.error(f"subclass: appariement impossible sous {cid} : EN {[x['id'] for x in a]} / FR {[x['id'] for x in b]}")
        for f in self.fr["subclass"]:
            e = self.en_by_id.get(self.res.pairs.get(f["id"], ""))
            if e is None:
                continue
            fm = self._feature_map(f["data"]["features"], e["data"]["features"], e["id"])
            self._translate_localized(f, fm)
            self.fr_view[f["id"]] = {
                "class_id": self.res.pairs.get(f["data"]["class_id"], f["data"]["class_id"]),
                "features": [{"level": x["level"], "feature_id": fm.get(x["feature_id"], x["feature_id"])} for x in f["data"]["features"]],
            }
        # classes : liste des sous-classes
        for f in self.fr["class"]:
            if f["id"] in self.fr_view and f["id"] in self.res.pairs:
                d = dict(self.fr_view[f["id"]])
                d["subclasses"] = sorted(self.res.pairs.get(s, s) for s in f["data"]["subclasses"])
                self.fr_view[f["id"]] = d

    def pair_backgrounds(self) -> None:
        """Les origines se distinguent par leurs caractéristiques et compétences ; leur don d'origine (identifiant
        dérivé d'un nom) apparie à son tour les dons concernés."""
        key = lambda d: dumps({k: v for k, v in d.items() if k != "feat"})
        ge, gf = defaultdict(list), defaultdict(list)
        for e in self.en["background"]:
            ge[key(e["data"])].append(e)
        for f in self.fr["background"]:
            gf[key(f["data"])].append(f)
        for k in sorted(set(ge) | set(gf)):
            E, F = ge.get(k, []), gf.get(k, [])
            if len(E) != len(F) or len(E) != 1:
                self.error(f"background: appariement impossible : EN {[e['id'] for e in E]} / FR {[f['id'] for f in F]}")
                continue
            self.link(F[0]["id"], E[0]["id"], "données")
            ffeat, efeat = F[0]["data"]["feat"], E[0]["data"]["feat"]
            if ffeat in self.res.pairs or efeat in self.rev:
                if self.res.pairs.get(ffeat) != efeat:
                    self.error(f"{E[0]['id']}: don d'origine {ffeat} / {efeat} incohérent avec l'appariement des dons")
            elif ffeat in self.fr_by_id and efeat in self.en_by_id:
                self.link(ffeat, efeat, "origine")

    def finish_backgrounds(self) -> None:
        for f in self.fr["background"]:
            d = dict(f["data"])
            d["feat"] = self.res.pairs.get(d["feat"], d["feat"])
            self.fr_view[f["id"]] = d

    def pair_conditions(self) -> None:
        names = MONSTER_KEYWORDS["fr"]["conditions"]
        en_by_slug = {e["id"].split("/", 1)[1]: e for e in self.en["condition"]}
        for f in self.fr["condition"]:
            slug = names.get(f["name"]["fr"].casefold())
            e = en_by_slug.get(slug) if slug else None
            if e is None:
                self.error(f"condition: état FR sans équivalent dans le dictionnaire des états : {f['id']}")
            else:
                self.link(f["id"], e["id"], "dictionnaire")

    # départage des groupes ambigus
    def _refs_context(self):
        paired_en = set(self.rev)
        inc_en: dict[str, set] = defaultdict(set)
        inc_fr: dict[str, set] = defaultdict(set)
        for e in self.en_by_id.values():
            if e["id"] in paired_en:
                for r in e["refs"]:
                    inc_en[r].add(e["id"])
        for f in self.fr_by_id.values():
            if f["id"] in self.res.pairs:
                for r in f["refs"]:
                    inc_fr[r].add(self.res.pairs[f["id"]])
        return paired_en, inc_en, inc_fr

    def _cost_matrix(self, E, F, ctx):
        paired_en, inc_en, inc_fr = ctx
        P = self.res.pairs

        def j(a: set, b: set) -> float:
            return 0.5 if not a and not b else 1 - len(a & b) / len(a | b)

        out_e = [{r for r in e["refs"] if r in paired_en} for e in E]
        in_e = [inc_en.get(e["id"], set()) for e in E]
        out_f = [{P[r] for r in f["refs"] if r in P} for f in F]
        in_f = [inc_fr.get(f["id"], set()) for f in F]
        fe = [self.fingerprint(e, "en") for e in E]
        ff = [self.fingerprint(f, "fr") for f in F]
        return [
            [
                FP_WEIGHT * fingerprint_cost(fe[i], ff[k]) + REF_WEIGHT * (j(out_e[i], out_f[k]) + j(in_e[i], in_f[k]))
                for k in range(len(F))
            ]
            for i in range(len(E))
        ]

    def _solve(self, E: list[dict], F: list[dict], ctx) -> int:
        if len(E) == 1:
            self.link(F[0]["id"], E[0]["id"], "élimination")
            return 1
        C = self._cost_matrix(E, F, ctx)
        choice = hungarian(C)
        n = 0
        for i, k in enumerate(choice):
            row_best = min(range(len(F)), key=lambda x: (C[i][x], x))
            col_best = min(range(len(E)), key=lambda x: (C[x][k], x))
            if row_best != k or col_best != i:
                continue
            row_alt = min((C[i][x] for x in range(len(F)) if x != k), default=math.inf)
            col_alt = min((C[x][k] for x in range(len(E)) if x != i), default=math.inf)
            if min(row_alt, col_alt) - C[i][k] >= MARGIN:
                self.link(F[k]["id"], E[i]["id"], "empreinte")
                n += 1
        return n

    def apply_pairing_errata(self, pools: list[tuple[str, list[dict], list[dict]]]) -> None:
        in_pools = {f["id"] for _, _, F in pools for f in F}
        for fr_id, d in sorted(PAIRING_ERRATA.items()):
            if fr_id not in in_pools:
                continue
            e = self.en_by_id.get(d["en"])
            if e is None:
                self.error(f"errata obsolète : {d['en']} introuvable")
            elif fr_id in self.res.pairs or d["en"] in self.rev:
                self.error(f"errata en double : {fr_id} / {d['en']} déjà apparié")
            elif dumps(self.fr_view[fr_id]) != dumps(e["data"]):
                self.error(f"errata invalide : {fr_id} / {d['en']} ont des données neutres différentes")
            else:
                self.link(fr_id, d["en"], "errata")

    def resolve(self, pools: list[tuple[str, list[dict], list[dict]]]) -> None:
        self.apply_pairing_errata(pools)
        for _ in range(MAX_ROUNDS):
            progress = 0
            ctx = self._refs_context()
            for typ, E, F in pools:
                E = [e for e in E if e["id"] not in self.rev]
                F = [f for f in F if f["id"] not in self.res.pairs]
                if E and F:
                    progress += self._solve(E, F, ctx)
                    ctx = self._refs_context()
            if not progress:
                break
        for typ, E, F in pools:
            E = [e for e in E if e["id"] not in self.rev]
            F = [f for f in F if f["id"] not in self.res.pairs]
            if len(E) == len(F) == 1:
                self.link(F[0]["id"], E[0]["id"], "élimination")

    def run(self) -> PairResult:
        # Ne pas laisser les index par identifiant masquer des entités en double.
        if self.res.errors:
            return self.res
        self.apply_divergences()
        early: list[tuple[str, list[dict], list[dict]]] = []
        self.pair_classes()
        self.pair_subclasses()
        self.pair_backgrounds()
        for typ in ("spell", "monster", "species", "feat"):
            early += [(typ, E, F) for E, F in self.pair_plain(typ)]
        self.resolve(early)
        self.finish_backgrounds()
        self.pair_conditions()
        late: list[tuple[str, list[dict], list[dict]]] = []
        for typ in ("magic_item", "equipment", "glossary_term"):
            late += [(typ, E, F) for E, F in self.pair_plain(typ)]
        self.resolve(late)
        for fr_id in sorted(PAIRING_ERRATA):
            if self.res.methods.get(fr_id) != "errata":
                self.error(f"errata obsolète : {fr_id} n'est dans aucun groupe ambigu")
        for typ in sorted(self.en):
            for e in self.en[typ]:
                if e["id"] not in self.rev:
                    self.error(f"{typ}: entité EN sans équivalent FR : {e['id']}")
            for f in self.fr[typ]:
                if f["id"] not in self.res.pairs:
                    self.error(f"{typ}: entité FR sans équivalent EN : {f['id']}")
        self.check_data()
        self.res.fr_data = self.fr_view
        return self.res

    def check_data(self) -> None:
        for fr_id, en_id in sorted(self.res.pairs.items()):
            e, d = self.en_by_id[en_id], self.fr_view[fr_id]
            ed = e["data"]
            if e["type"] == "class":
                ed = dict(ed) | {
                    "subclasses": sorted(ed["subclasses"]),
                    "progression": [dict(r) | {"features": sorted(r["features"])} for r in ed["progression"]],
                }
            if dumps(ed) != dumps(d):
                diff = sorted(k for k in set(ed) | set(d) if dumps(ed.get(k)) != dumps(d.get(k)))
                self.error(f"{en_id}: données neutres FR et EN différentes ({diff}) et écart non listé dans errata.py")
