"""Import des règles d'une transcription Foundry VTT sous licence ORC (CDC Systèmes de règles multiples, lot 4, SR-10).

Lit les fichiers JSON d'un compendium du dépôt `foundryvtt/pf2e` (un document par fichier), garde le texte des règles
(Licensed Material) et laisse de côté l'automatisation propre à Foundry (« rule elements »), les icônes et le Reserved
Material : une phrase qui cite un terme réservé est retirée, une entrée dont le nom en cite un est écartée
(docs/starfinder-2e.md). Le balisage de Foundry (HTML, `@UUID`, `@Check`, `@Damage`, `[[/r …]]`) devient du Markdown.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

# Noms propres de l'univers de Starfinder et de Golarion (Reserved Material de Paizo), recherchés comme mots entiers.
RESERVED = (
    "Absalom", "Akiton", "Aballon", "Apostae", "Azlant", "Bretheda", "Castrovel", "Desna", "Diaspora", "Drift Engine",
    "Drift beacon", "the Drift", "Embri", "Eox", "Golarion", "Hylax", "Ibra", "Idari", "Liavara", "Lost Omens",
    "Near Space", "Pact Worlds", "Pharasma", "Starfinder Society", "Starstone", "Talavet", "Triaxus", "Triune", "Verces",
    "Weydan", "Yaraesa",
)
RESERVED_RE = re.compile(r"\b(" + "|".join(re.escape(term) for term in RESERVED) + r")\b")


def reserved_terms(text):
    return sorted(set(RESERVED_RE.findall(text or "")))


def _inline(match):
    """Texte affiché d'un lien ou d'un jet Foundry : le libellé entre accolades, sinon une forme lisible."""
    kind, body, label = match.group("kind"), match.group("body"), match.group("label")
    if label:
        return label
    if kind == "UUID":
        return body.rsplit(".", 1)[-1]
    if kind == "Check":
        parts = body.split("|")
        options = dict(part.split(":", 1) for part in parts[1:] if ":" in part)
        name = parts[0].replace("-", " ")
        dc = options.get("dc", "")
        if dc.isdigit():
            return f"DC {dc} {name} check" if name == "flat" else f"DC {dc} {name}"
        if "basic" in parts:
            return f"basic {name} save"
        return f"{name} check" if name == "flat" else name
    if kind == "Damage":
        return re.sub(r"\[([^\]]*)\]", r" \1", body).split("|")[0].replace(",", " plus ")
    if kind == "Template":
        options = dict(part.split(":", 1) for part in body.split("|") if ":" in part)
        shape = options.get("type", body.split("|")[0])
        distance = options.get("distance")
        return f"{distance}-foot {shape}" if distance else shape
    return body


INLINE_RE = re.compile(r"@(?P<kind>UUID|Check|Damage|Template|Localize|Embed)\[(?P<body>(?:[^\[\]]|\[[^\[\]]*\])*)\](?:\{(?P<label>[^}]*)\})?")
ROLL_RE = re.compile(r"\[\[/(?:r|br|gmr)\s+(?P<expr>[^\]#]+?)(?:\s*#[^\]]*)?\]\](?:\{(?P<label>[^}]*)\})?")


def resolve_inline(text):
    text = INLINE_RE.sub(lambda m: "" if m.group("kind") in ("Localize", "Embed") else _inline(m), text)
    text = ROLL_RE.sub(lambda m: m.group("label") or re.sub(r"\[[^\]]*\]", "", m.group("expr")).strip(), text)
    return text


class _Markdown(HTMLParser):
    """HTML des descriptions Foundry vers Markdown : paragraphes, gras, italique, listes, titres, séparateurs."""

    BLOCKS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.current: list[str] = []
        self.lists: list[str] = []

    def flush(self):
        text = re.sub(r"[ \t]+", " ", "".join(self.current)).strip()
        if text:
            self.blocks.append(text)
        self.current = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self.flush()
            if tag == "li":
                self.current.append("- ")
            elif tag[0] == "h" and tag[1:].isdigit():
                self.current.append("#" * min(int(tag[1:]) + 1, 6) + " ")
        elif tag in ("strong", "b"):
            self.current.append("**")
        elif tag in ("em", "i"):
            self.current.append("*")
        elif tag == "hr":
            self.flush()
            self.blocks.append("---")
        elif tag == "br":
            self.current.append(" ")
        elif tag in ("td", "th") and self.current:
            self.current.append(" | ")

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            self.flush()
        elif tag in ("strong", "b"):
            self.current.append("**")
        elif tag in ("em", "i"):
            self.current.append("*")

    def handle_data(self, data):
        self.current.append(data)

    def markdown(self):
        self.flush()
        out = []
        for previous, block in zip([""] + self.blocks, self.blocks):
            joined = block.startswith("- ") and previous.startswith("- ")
            out.append(("\n" if joined else "\n\n") + block if out else block)
        return "".join(out).replace("** **", " ").replace("****", "")


def to_markdown(value):
    parser = _Markdown()
    parser.feed(resolve_inline(html.unescape(value or "")))
    return parser.markdown()


def drop_reserved(markdown):
    """Retire chaque phrase qui cite un terme réservé ; renvoie (texte, phrases retirées)."""
    kept_blocks, removed = [], []
    for block in markdown.split("\n"):
        sentences = re.split(r"(?<=[.!?])\s+", block)
        kept = [s for s in sentences if not reserved_terms(s)]
        removed.extend(s for s in sentences if reserved_terms(s))
        line = " ".join(kept)
        if line.strip() or not block.strip():
            kept_blocks.append(line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept_blocks)).strip()
    return text, removed

