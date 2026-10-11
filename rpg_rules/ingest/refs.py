"""Liens croisés : remplissage de `refs` par correspondance des noms connus dans `text_md`.

Cibles : états, termes du glossaire, sorts, monstres et objets magiques. La correspondance porte
sur des noms entiers (jamais un morceau de mot) et, par défaut, sans tenir compte de la casse.

Règle d'exclusion des mots courants (pour éviter « light », « action », « shield »…) :

1. Mises en valeur typographiques du SRD : un passage en italique (`*…*`) égal au nom d'un sort
   ou d'un objet magique, ou un passage en gras (`**…**`) égal au nom d'un monstre, est un lien
   (casse ignorée) ; ce passage n'est alors plus lu comme texte courant (« *Darkness* » est le sort,
   pas le terme du glossaire). C'est la seule façon de citer un sort, un objet ou un monstre dont le nom
   tient en un seul mot (« *Light* », « *Shield* », « **Wolf** »).
2. Texte courant : sont cherchés les noms d'états et de termes du glossaire, et les noms de
   plusieurs mots des sorts, monstres et objets.
   - Si le nom n'apparaît jamais en minuscules dans le corpus du PDF (tous les textes importés),
     la casse est ignorée (« prone condition » et « Prone » trouvent l'état).
   - Sinon c'est aussi un mot courant (« per day », « magic », « speed ») : seule la graphie du
     SRD, avec majuscules, compte, et pour un nom d'un seul mot jamais en début de phrase
     (« the Magic action » → Magic ; « Speed is… » → rien).
   - Un nom d'un seul mot accolé à un autre mot à majuscule (« Legendary Resistance »,
     « Spell Slot ») n'est pas un lien, sauf si ce mot est un mot-outil de début de phrase
     (« The Prone condition », liste SENTENCE_OPENERS).
   - Un nom d'un seul mot en début de phrase reste un lien quand il est suivi d'une virgule ou d'un
     point-virgule (élément de liste : « Charmed, Frightened, or Poisoned ») ; après une étiquette de
     stat block (« **Immunities** Charmed, … »), seule une valeur de liste ou seule sur sa ligne compte.
   - Un nom étiqueté du glossaire suivi de son étiquette (« Dash action », « Prone condition »)
     compte toujours, casse ignorée.
3. En cas de chevauchement, la correspondance la plus longue l'emporte (« Bright Light » avant
   « Light ») ; une entité ne se cite pas elle-même.
"""
from __future__ import annotations

import re

from .common import strip_md

TARGET_TYPES = ["condition", "glossary_term", "spell", "magic_item", "monster"]
PLAIN_SINGLE_WORD_TYPES = {"condition", "glossary_term"}
ITALIC_TYPES = ("spell", "magic_item")
BOLD_TYPES = ("monster",)
TAG_WORDS = {"en": {"action": "action", "condition": "condition"}, "fr": {"action": "action", "condition": "état"}}
# Mots-outils qui, en tête de phrase, portent une majuscule sans former un titre avec le mot suivant.
SENTENCE_OPENERS = {
    "en": {
        "a", "an", "the", "your", "its", "their", "his", "her", "this", "that", "these", "those", "each",
        "every", "any", "no", "if", "while", "when", "whenever", "with", "without", "on", "in", "as", "and", "or",
        "you", "it", "they", "until", "unless", "after", "before", "once",
    },
    "fr": {
        "le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "au", "aux", "votre", "vos", "son", "sa",
        "ses", "leur", "leurs", "ce", "cet", "cette", "ces", "chaque", "tout", "toute", "tous", "toutes",
        "aucun", "aucune", "si", "lorsque", "lorsqu", "quand", "pendant", "avec", "sans", "sur", "sous", "dans",
        "en", "comme", "et", "ou", "vous", "il", "elle", "ils", "elles", "jusqu", "jusqu’à", "à", "sauf",
        "après", "avant", "par", "pour", "que", "qu", "qui", "dès", "chacun", "chacune", "une fois", "puis",
        "mais", "donc", "or", "ni", "car", "tant", "dont", "où", "se", "s",
    },
}
# Séparateurs de mots : l'apostrophe anglaise (possessif « 's ») et l'élision française (« l’État », « d’Invisibilité »).
_LEFT = {
    "en": r"(?<![\w’'-])",
    "fr": r"(?<![\w-])(?:(?<![’'])|(?<=\b[ldjnsctmLDJNSCTM][’'])|(?<=\bqu[’'])|(?<=\bQu[’']))",
}
_RIGHT = {"en": r"(?![\w-]|’(?!s\b))", "fr": r"(?![\w-])"}
SENTENCE_PUNCT = {"en": ".!?:\n|#-—“(", "fr": ".!?:\n|#-—«(“"}

_ITALIC = re.compile(r"(?<![*\\])\*(?!\*)(?P<t>[^*\n]+?)(?<![*\\])\*(?!\*)")
_BOLD = re.compile(r"(?<![*\\])\*\*(?!\*)(?P<t>[^*\n]+?)(?<![*\\])\*\*(?!\*)")


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace("’", "'")).strip().casefold()


def _alternation(names: list[str]) -> str:
    return "|".join(re.escape(n) for n in sorted(set(names), key=lambda n: (-len(n), n)))


class Linker:
    def __init__(self, entities: dict[str, list[dict]], corpus: list[str], lang: str):
        self.lang = lang
        left, right = _LEFT[lang], _RIGHT[lang]
        self.openers = SENTENCE_OPENERS[lang]
        self.sentence_punct = SENTENCE_PUNCT[lang]
        self.by_key: dict[str, dict[str, str]] = {t: {} for t in TARGET_TYPES}
        for t in TARGET_TYPES:
            for e in entities.get(t, []):
                self.by_key[t].setdefault(_key(e["name"][lang]), e["id"])
        text = "\n".join(strip_md(c) for c in corpus)
        plain: dict[str, str] = {}
        for t in TARGET_TYPES:
            for e in entities.get(t, []):
                name = e["name"][lang]
                if " " not in name and t not in PLAIN_SINGLE_WORD_TYPES:
                    continue
                plain.setdefault(name, e["id"])
        lower_names = [n.lower() for n in plain]
        found = set(re.findall(left + "(" + _alternation(lower_names) + ")" + right, text)) if lower_names else set()
        self.plain_ids = {_key(n): i for n, i in plain.items()}
        self.condition_keys = {k for k, i in self.plain_ids.items() if i.startswith("condition/")}
        # Une abréviation en capitales (« JS ») est traitée comme un mot courant : jamais en en-tête de tableau
        # ni en début de phrase, seulement dans le texte (« JS de Dex »).
        common = [n for n in plain if n.lower() in found or (n.isupper() and " " not in n and len(n) <= 3)]
        ci = [n for n in plain if n not in common]
        cs = common
        tagged = []
        for t in ("condition", "glossary_term"):
            for e in entities.get(t, []):
                for tag in e["data"].get("tags", []):
                    if tag in TAG_WORDS[lang]:
                        word, name = TAG_WORDS[lang][tag], e["name"][lang]
                        tagged.append((f"{name} {word}" if lang == "en" else f"{word} {name}", e["id"]))
        self.tag_ids = {_key(n): i for n, i in tagged}
        self.rx_ci = re.compile(left + "(?:" + _alternation(ci + [n for n, _ in tagged]) + ")" + right, re.I)
        self.rx_cs = re.compile(left + "(?:" + _alternation(cs) + ")" + right) if cs else None
        self.common = {_key(n) for n in cs}

    def _emphasis(self, md: str) -> set[str]:
        out = set()
        for rx, types in ((_ITALIC, ITALIC_TYPES), (_BOLD, BOLD_TYPES)):
            for m in rx.finditer(md):
                k = _key(strip_md(m.group("t")).rstrip(".,;:"))
                for t in types:
                    if k in self.by_key[t]:
                        out.add(self.by_key[t][k])
                        break
        return out

    def _sentence_start(self, text: str, a: int) -> bool:
        stripped = text[:a].rstrip(" \t")
        return not stripped or stripped[-1] in self.sentence_punct

    @staticmethod
    def _list_item(text: str, b: int, or_line_end: bool = False) -> bool:
        """Mot suivi d'une virgule ou d'un point-virgule (« Charmed, Frightened, or Poisoned ») : un élément
        de liste, pas un début de phrase. Après une étiquette de stat block, une valeur seule en fin de ligne l'est aussi."""
        nxt = text[b:b + 1]
        return nxt in (",", ";") or (or_line_end and (nxt in ("", "\n") or text[b:].lstrip(" \t").startswith("(")))

    def _in_title_phrase(self, text: str, a: int, b: int) -> bool:
        """Mot accolé à un autre mot à majuscule (« Legendary Resistance », « Spell Slot »), sauf si ce
        voisin est lui-même un nom d'état (liste d'états « Blinded Grappled Poisoned … »)."""
        prev = re.search(r"(\S+)[ \t]+$", text[:a])
        word = prev.group(1) if prev else ""
        if self.lang == "fr":
            word = re.split(r"[’']", word, maxsplit=1)[-1]  # « L’Action » : le mot est « Action »
        if (
            prev
            and word[:1].isupper()
            and word[-1] not in ".,;:!?)”»"
            and word.casefold() not in self.openers
            and _key(word) not in self.condition_keys
        ):
            return True
        nxt = re.match(r"[ \t]+(\S+)", text[b:])
        return bool(nxt and nxt.group(1)[:1].isupper() and _key(nxt.group(1)) not in self.condition_keys)

    def _mask_emphasis(self, md: str) -> str:
        """Remplace les passages déjà liés par la mise en valeur (« *Darkness* » = le sort) pour qu'ils ne
        soient pas aussi lus comme texte courant (le terme du glossaire « Darkness »)."""
        for rx, types in ((_ITALIC, ITALIC_TYPES), (_BOLD, BOLD_TYPES)):
            def sub(m, types=types):
                k = _key(strip_md(m.group("t")).rstrip(".,;:"))
                return "\u25ca" if any(k in self.by_key[t] for t in types) else m.group(0)
            md = rx.sub(sub, md)
        return md

    def _plain(self, md: str) -> set[str]:
        md = self._mask_emphasis(md)
        # Les libellés en gras (« **Senses** », « ***Bite.*** ») sont des frontières, pas du texte courant.
        # Une étiquette de stat block (« **Immunities** », sans point final) introduit une valeur : ce qui la
        # suit n'est pas un début de phrase (« **Immunities** Charmed, … » cite l'état Charmed).
        text = re.sub(r"(?<![*\\])\*\*(?!\*)([^*\n.]+?)(?<![*\\])\*\*(?!\*)", r"\n\1 =", md)
        text = strip_md(re.sub(r"(?<![*\\])(\*{2,3})(?!\*)([^*\n]+?)(?<![*\\])\1(?!\*)", r"\n\2\n", text))
        spans = []
        for m in self.rx_ci.finditer(text):
            if " " not in m.group(0) and m.group(0)[:1].isupper() and self._in_title_phrase(text, m.start(), m.end()):
                continue
            spans.append((m.start(), m.end(), m.group(0)))
        if self.rx_cs is not None:
            for m in self.rx_cs.finditer(text):
                if " " not in m.group(0) and (
                    (self._sentence_start(text, m.start()) and not self._list_item(text, m.end()))
                    or self._in_title_phrase(text, m.start(), m.end())
                    or (text[:m.start()].rstrip(" \t").endswith("=") and not self._list_item(text, m.end(), True))
                ):
                    continue
                spans.append((m.start(), m.end(), m.group(0)))
        out = set()
        taken: list[tuple[int, int]] = []
        for a, b, t in sorted(spans, key=lambda s: (-(s[1] - s[0]), s[0])):
            if any(a < y and x < b for x, y in taken):
                continue
            taken.append((a, b))
            k = _key(t)
            target = self.tag_ids.get(k) or self.plain_ids.get(k)
            if target:
                out.add(target)
        return out

    def refs(self, entity: dict) -> list[str]:
        md = entity["text_md"].get(self.lang) or ""
        found = self._emphasis(md) | self._plain(md)
        found.discard(entity["id"])
        return sorted(found)


def link_all(entities: dict[str, list[dict]], corpus: list[str], lang: str) -> None:
    linker = Linker(entities, corpus, lang)
    for items in entities.values():
        for e in items:
            e["refs"] = linker.refs(e)
