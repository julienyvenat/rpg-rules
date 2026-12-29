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
    "Abadar", "Abadarcorp", "AbadarCorp", "Absalom", "Absalomian", "Akiton", "Akitonian", "Aballon", "Apostae",
    "Aucturn", "Azlant", "Azlanti", "Bretheda", "Castrovel", "Castrovelian", "Daimalko", "Desna", "Drift Engine",
    "Drift Lore", "Drift beacon", "the Drift", "The Drift", "Embri", "Eox", "Eoxian", "the Gap", "The Gap",
    "Golarion", "Hylax", "Ibra", "Idari", "Liavara", "Liavaran", "Lost Omens", "Near Space", "the Newborn",
    "Pact Worlds", "Pharasma", "Pulonis", "Skyfire Legion", "Starfinder Society", "Starstone", "the Swarm",
    "The Swarm", "Talavet", "Triaxus", "Triaxian", "Triune", "the Vast", "The Vast", "Verces", "Vercite", "Vesk-2",
    "Veskarium", "Weydan", "Yaraesa",
)
# Peuples propres à Starfinder et la Diaspora, recherchés sans tenir compte de la casse et avec leurs dérivés (« the
# diaspora worm », « Shirren-eye », « kasathan ») ; les expressions courantes de RESERVED (« the vast ») gardent leur casse.
PEOPLES = ("Barathu", "Diaspora", "Kasatha", "Lashunta", "Pahtra", "Shirren", "Skittermander", "Vesk", "Ysoki")
RESERVED_RE = re.compile(
    r"\b(" + "|".join([re.escape(term) for term in RESERVED] + [f"(?i:{re.escape(term)}\\w*)" for term in PEOPLES]) + r")\b")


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
# Jets et actions en ligne : `[[/r 4d8[healing] #Soins]]`, `[[/act climb]]{Athletics}` (un niveau de crochets dans l'expression).
ROLL_RE = re.compile(r"\[\[/(?P<cmd>r|br|gmr|act)\s+(?P<expr>(?:[^\[\]]|\[[^\[\]]*\])+?)\]\](?:\{(?P<label>[^}]*)\})?")


def _roll(match):
    if match.group("label"):
        return match.group("label")
    expr = match.group("expr").split("#", 1)[0].strip()
    if match.group("cmd") == "act":
        return expr.split()[0].replace("-", " ").title()
    return re.sub(r"\[[^\]]*\]", "", expr).strip()


def resolve_inline(text):
    text = INLINE_RE.sub(lambda m: "" if m.group("kind") in ("Localize", "Embed") else _inline(m), text)
    return ROLL_RE.sub(_roll, text)


class _Markdown(HTMLParser):
    """HTML des descriptions Foundry vers Markdown : paragraphes, gras, italique, listes, tableaux, titres, séparateurs."""

    BLOCKS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.current: list[str] = []
        self.items = 0  # profondeur de <li> ouverts : un <p> dans un élément de liste n'ouvre pas de bloc
        self.table: list[list[str]] | None = None
        self.cell: list[str] | None = None

    def flush(self):
        text = re.sub(r"[ \t]+", " ", "".join(self.current)).strip()
        if text and text != "-":
            self.blocks.append(text)
        self.current = []

    def write(self, value):
        (self.cell if self.cell is not None else self.current).append(value)

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.flush()
            self.table = []
        elif self.table is not None:
            if tag == "tr":
                self.table.append([])
            elif tag in ("td", "th"):
                self.cell = []
            elif tag in ("strong", "b"):
                self.write("**")
            elif tag in ("em", "i"):
                self.write("*")
            elif tag == "br" or tag in self.BLOCKS:
                self.write(" ")
        elif tag in self.BLOCKS:
            if tag in ("p", "div") and self.items:
                self.write(" ")
                return
            self.flush()
            if tag == "li":
                self.items += 1
                self.current.append("- ")
            elif tag[0] == "h" and tag[1:].isdigit():
                self.current.append("#" * min(int(tag[1:]) + 1, 6) + " ")
        elif tag in ("strong", "b"):
            self.write("**")
        elif tag in ("em", "i"):
            self.write("*")
        elif tag == "hr":
            self.flush()
            self.blocks.append("---")
        elif tag == "br":
            self.write(" ")

    def handle_endtag(self, tag):
        if tag == "table" and self.table is not None:
            rows = [row for row in self.table if any(row)]
            self.table = None
            if rows:
                width = max(len(row) for row in rows)
                lines = ["| " + " | ".join(row + [""] * (width - len(row))) + " |" for row in rows]
                lines.insert(1, "|" + "---|" * width)
                self.blocks.append("\n".join(lines))
        elif self.table is not None:
            if tag in ("td", "th") and self.cell is not None:
                text = re.sub(r"\s+", " ", "".join(self.cell)).strip().replace("|", "\\|")
                if self.table:
                    self.table[-1].append(text)
                self.cell = None
            elif tag in ("strong", "b"):
                self.write("**")
            elif tag in ("em", "i"):
                self.write("*")
        elif tag in self.BLOCKS:
            if tag in ("p", "div") and self.items:
                return
            if tag == "li":
                self.items = max(0, self.items - 1)
            self.flush()
        elif tag in ("strong", "b"):
            self.write("**")
        elif tag in ("em", "i"):
            self.write("*")

    def handle_data(self, data):
        self.write(data)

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

