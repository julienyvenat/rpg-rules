"""Alignement des sections FR sur les sections EN.

Le PDF FR n'a pas de sommaire : sa structure vient des polices (même mise en page que l'EN).
Les titres des deux langues forment une forêt (rang déduit de la taille). On apparie les
sections EN du sommaire à leurs titres FR en descendant l'arbre : les frères de même taille
sont appariés par position, sauf quand la position est démentie par une signature neutre
(nombres et dés du texte), ce qui arrive pour les listes triées par ordre alphabétique
(classes, espèces, monstres…) dont l'ordre diffère entre langues. Aucun texte n'est comparé.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .extract import Line
from .markdown import line_kind
from .sections import SectionNode, _heading_text

RANK = {26.0: 0, 18.0: 1, 14.77: 2, 14.0: 2, 12.0: 3}
REASSIGN_GAIN = 0.15
LOW_SIM_REPORT = 0.5

_UNIT = re.compile(
    r"\d[\d.,]*\s*(?:-?\s*(?:foot|feet|ft\.?|miles?|mi\.|km|kg|lb\.?|pounds?)\b|\s?m\b)", re.IGNORECASE
)
_THOUSANDS = re.compile(r"(?<=\d)[   ,](?=\d{3}\b)")
_TOKEN = re.compile(r"\d+d\d+|\d+")


class AlignError(ValueError):
    pass


@dataclass(eq=False)
class Head:
    start: int
    end: int
    size: float
    page: int
    text: str
    rank: int
    sidebar: bool = False
    sub_end: int = 0
    parent: "Head | None" = None
    kids: list["Head"] = field(default_factory=list)
    node: SectionNode | None = None


def collect_heads(lines: list[Line]) -> tuple[list[Head], list[Head]]:
    """Titres retenus (forêt de rangs) et titres d'encadré, dans l'ordre du document."""
    heads: list[Head] = []
    sidebars: list[Head] = []
    i = 0
    while i < len(lines):
        kind = line_kind(lines[i])
        if kind == "heading" and lines[i].size in RANK:
            text, j = _heading_text(lines, i)
            heads.append(Head(i, j, lines[i].size, lines[i].page, text, RANK[lines[i].size]))
            i = j
        elif kind == "sidebar_title":
            text, j = _heading_text(lines, i)
            sidebars.append(Head(i, j, lines[i].size, lines[i].page, text, 4, sidebar=True))
            i = j
        else:
            i += 1
    stack: list[Head] = []
    for h in heads:
        while stack and stack[-1].rank >= h.rank:
            stack.pop()
        h.parent = stack[-1] if stack else None
        if h.parent:
            h.parent.kids.append(h)
        stack.append(h)
    for k, h in enumerate(heads):
        h.sub_end = len(lines)
        for g in heads[k + 1:]:
            if g.rank <= h.rank:
                h.sub_end = g.start
                break
    return heads, sidebars


def signature(lines: list[Line], h: Head) -> Counter:
    """Nombres et dés du texte de la section, hors valeurs en unités locales (pieds/mètres, lb/kg)."""
    sig: Counter = Counter()
    for l in lines[h.end:h.sub_end]:
        t = _UNIT.sub(" ", l.text)
        t = _THOUSANDS.sub("", t)
        sig.update(_TOKEN.findall(t))
    return sig


def similarity(a: Counter, b: Counter) -> float | None:
    if not a and not b:
        return None
    union = sum((a | b).values())
    return sum((a & b).values()) / union if union else None


def hungarian(cost: list[list[float]]) -> list[int]:
    """Affectation de coût minimal (matrice carrée) ; renvoie, pour chaque ligne, la colonne choisie."""
    n = len(cost)
    INF = float("inf")
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [INF] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    out = [0] * n
    for j in range(1, n + 1):
        out[p[j] - 1] = j - 1
    return out


@dataclass
class Alignment:
    nodes: list[SectionNode]
    errors: list[str]
    stats: dict


class _Aligner:
    def __init__(self, en_lines: list[Line], fr_lines: list[Line], en_nodes: list[SectionNode]):
        self.en_lines, self.fr_lines = en_lines, fr_lines
        self.en_nodes = en_nodes
        self.errors: list[str] = []
        self.pairs: dict[str, tuple[Head, float | None, str]] = {}
        self._sig: dict[tuple[int, int], Counter] = {}
        self.permuted: list[str] = []

    def sig(self, side: int, h: Head) -> Counter:
        key = (side, h.start)
        if key not in self._sig:
            self._sig[key] = signature(self.en_lines if side == 0 else self.fr_lines, h)
        return self._sig[key]

    def relevant(self, h: Head) -> bool:
        return h.node is not None or any(self.relevant(k) for k in h.kids)

    def pair(self, E: list[Head], F: list[Head], where: str) -> list[tuple[Head, Head, float | None, str]]:
        sims = [[similarity(self.sig(0, e), self.sig(1, f)) for f in F] for e in E]
        n = len(E)
        value = lambda s: s if s is not None else 0.5
        cost = [
            [(1 - value(s)) + 0.02 * abs(i - j) / n for j, s in enumerate(row)]
            for i, row in enumerate(sims)
        ]
        choice = hungarian(cost)
        gain = sum(value(sims[i][j]) - value(sims[i][i]) for i, j in enumerate(choice))
        if gain < REASSIGN_GAIN * n:
            return [(e, f, sims[i][i], "positional") for i, (e, f) in enumerate(zip(E, F))]
        self.permuted.append(where)
        return [(E[i], F[j], sims[i][j], "assigned") for i, j in enumerate(choice)]

    def match(self, e: Head, f: Head, where: str) -> None:
        sizes = sorted({k.size for k in e.kids} | {k.size for k in f.kids})
        for s in sizes:
            E = [k for k in e.kids if k.size == s]
            F = [k for k in f.kids if k.size == s]
            if not any(self.relevant(k) for k in E):
                continue
            if len(E) != len(F):
                self.errors.append(
                    f"sections sous « {where} » : {len(E)} titres EN de taille {s} contre {len(F)} en FR"
                )
                continue
            for ee, ff, s_, how in self.pair(E, F, f"{where} / {e.text}"):
                if not self.relevant(ee):
                    continue
                if ee.node is not None:
                    self.pairs[ee.node.id] = (ff, s_, how)
                self.match(ee, ff, ee.text)


def align_sections(en_lines: list[Line], en_nodes: list[SectionNode], fr_lines: list[Line]) -> Alignment:
    """Sections FR : mêmes identifiants, hiérarchie et ordre que les sections EN, titres et positions FR."""
    en_heads, en_side = collect_heads(en_lines)
    fr_heads, fr_side = collect_heads(fr_lines)
    by_start = {h.start: h for h in en_heads + en_side}
    for n in en_nodes:
        h = by_start.get(n.start)
        if h is None:
            raise AlignError(f"titre EN du sommaire non retenu : {n.title!r}")
        h.node = n
    al = _Aligner(en_lines, fr_lines, en_nodes)
    errors = al.errors

    en_roots = [h for h in en_heads if h.parent is None]
    fr_roots = [h for h in fr_heads if h.parent is None]
    if len(en_roots) != len(fr_roots):
        errors.append(f"{len(en_roots)} chapitres EN contre {len(fr_roots)} en FR")
        en_roots = fr_roots = []
    chapters = []
    for e, f in zip(en_roots, fr_roots):
        chapters.append((e, f))
        if e.node is not None:
            al.pairs[e.node.id] = (f, None, "chapter")
        al.match(e, f, e.text)

    # encadrés (titres de petite taille, hors forêt) : appariés par ordre dans le chapitre
    def in_chapter(side: list[Head], roots: list[Head], k: int) -> list[Head]:
        lo = roots[k].start
        hi = roots[k + 1].start if k + 1 < len(roots) else 1 << 60
        return [s for s in side if lo <= s.start < hi]

    for k, (e, f) in enumerate(chapters):
        es, fs = in_chapter(en_side, en_roots, k), in_chapter(fr_side, fr_roots, k)
        if len(es) != len(fs):
            errors.append(f"encadrés du chapitre « {e.text} » : {len(es)} en EN contre {len(fs)} en FR")
            continue
        for a, b in zip(es, fs):
            if a.node is not None:
                al.pairs[a.node.id] = (b, None, "sidebar")

    out: list[SectionNode] = []
    seen: dict[int, str] = {}
    for n in en_nodes:
        got = al.pairs.get(n.id)
        if got is None:
            errors.append(f"section EN sans équivalent FR : {n.id}")
            continue
        h = got[0]
        if h.start in seen:
            errors.append(f"titre FR utilisé deux fois : {h.text!r} ({seen[h.start]} et {n.id})")
            continue
        seen[h.start] = n.id
        out.append(
            SectionNode(
                id=n.id, title=h.text, toc_level=n.toc_level, depth=n.depth, order=n.order,
                parent_id=n.parent_id, toc_page=h.page, start=h.start, heading_end=h.end, sidebar=h.sidebar,
            )
        )
    out.sort(key=lambda x: x.start)
    low = sorted(
        f"{nid} : « {p[0].text} » ({p[1]:.2f})"
        for nid, p in al.pairs.items()
        if p[1] is not None and p[1] < LOW_SIM_REPORT
    )
    stats = {
        "matched": len(out),
        "expected": len(en_nodes),
        "assigned_by_signature_under": sorted(set(al.permuted)),
        "low_similarity": low,
    }
    return Alignment(nodes=out, errors=errors, stats=stats)
