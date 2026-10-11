from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import pymupdf

FOOTER_TOP = 740.0
FULL_WIDTH_MARGIN = 20.0
BASELINE_TOLERANCE = 1.5
SMALL_FONT_SIZE = 7.0
SMALL_FONT_TOLERANCE = 5.0
WIDE_TABLE_OFFSET = 40.0
WIDE_TABLE_PROBE = 80.0
SPAN_GAP = 2.5


@dataclass(frozen=True)
class Span:
    page: int
    text: str
    font: str
    size: float
    flags: int
    bbox: tuple[float, float, float, float]
    origin: tuple[float, float]

    @property
    def bold(self) -> bool:
        return bool(self.flags & 16) or "Bold" in self.font

    @property
    def italic(self) -> bool:
        return bool(self.flags & 2) or "Italic" in self.font


@dataclass
class Line:
    page: int
    column: int
    y: float
    spans: list[Span] = field(default_factory=list)

    @property
    def x0(self) -> float:
        return self.spans[0].bbox[0]

    @property
    def raw(self) -> str:
        out = ""
        prev: Span | None = None
        for s in self.spans:
            gap = prev is not None and s.bbox[0] - prev.bbox[2] > SPAN_GAP
            if gap and not out.endswith((" ", "\t")) and not s.text.startswith((" ", "\t")):
                out += " "
            out += s.text
            prev = s
        return out

    @property
    def text(self) -> str:
        return normalize_space(self.raw)

    @property
    def main(self) -> Span:
        for s in self.spans:
            if s.text.strip():
                return s
        return self.spans[0]

    @property
    def font(self) -> str:
        return self.main.font

    @property
    def size(self) -> float:
        return self.main.size

    @property
    def indented(self) -> bool:
        return self.raw.startswith("\t")


@dataclass(frozen=True)
class TocEntry:
    level: int
    title: str
    page: int


def normalize_space(text: str) -> str:
    text = re.sub("\u00ad\\s*$", "-", text).replace("\u00ad", "").replace("\u200b", "")
    return re.sub("[ \t\u00a0]+", " ", text).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return "".join(c for c in text if c == "\t" or unicodedata.category(c) != "Cc")


def _r(v: float) -> float:
    return round(float(v), 2)


def _page_lines(page: pymupdf.Page) -> list[Line]:
    width = page.rect.width
    mid = width / 2
    raw_lines: list[tuple[int, float, list[Span]]] = []
    for block in page.get_text("dict", sort=False)["blocks"]:
        for line in block.get("lines", []):
            if line["dir"] != (1.0, 0.0):
                continue
            spans = [
                Span(
                    page=page.number + 1,
                    text=_clean(s["text"]),
                    font=s["font"],
                    size=_r(s["size"]),
                    flags=int(s["flags"]),
                    bbox=tuple(_r(v) for v in s["bbox"]),
                    origin=(_r(s["origin"][0]), _r(s["origin"][1])),
                )
                for s in line["spans"]
                if s["text"]
            ]
            if not spans or not any(s.text.strip() for s in spans):
                continue
            y = max(s.origin[1] for s in spans if s.text.strip())
            if y > FOOTER_TOP:
                continue
            x0 = min(s.bbox[0] for s in spans)
            x1 = max(s.bbox[2] for s in spans if s.text.strip())
            if x0 < mid - FULL_WIDTH_MARGIN and x1 > mid + FULL_WIDTH_MARGIN:
                column = -1
            else:
                column = 0 if x0 < mid else 1
            raw_lines.append((column, y, spans))

    raw_lines = _widen_tables(raw_lines, mid)
    merged: list[Line] = []
    for column, y, spans in sorted(raw_lines, key=lambda t: (t[0], t[1], t[2][0].bbox[0])):
        target = None
        for cand in reversed(merged[-6:]):
            if cand.column != column:
                continue
            small = all(s.size < SMALL_FONT_SIZE for s in spans if s.text.strip()) or all(
                s.size < SMALL_FONT_SIZE for s in cand.spans if s.text.strip()
            )
            tol = SMALL_FONT_TOLERANCE if small else BASELINE_TOLERANCE
            if abs(cand.y - y) <= tol:
                target = cand
                break
        if target is None:
            merged.append(Line(page=page.number + 1, column=column, y=y, spans=list(spans)))
        else:
            if all(s.size < SMALL_FONT_SIZE for s in target.spans if s.text.strip()):
                target.y = y
            target.spans = sorted(target.spans + list(spans), key=lambda s: (s.bbox[0], s.origin[1]))

    full_ys = sorted(l.y for l in merged if l.column == -1)

    def key(l: Line):
        band = sum(1 for fy in full_ys if fy <= l.y)
        return (band, l.column, l.y, l.x0)

    return sorted(merged, key=key)


def _main_span(spans: list[Span]) -> Span:
    return next((s for s in spans if s.text.strip()), spans[0])


def _is_table_header(spans: list[Span]) -> bool:
    m = _main_span(spans)
    return m.font.startswith("GillSans-SemiBold") and 9.1 <= m.size <= 9.35


def _is_table_font(spans: list[Span]) -> bool:
    m = _main_span(spans)
    return m.font.startswith("GillSans") and 9.1 <= m.size <= 10.0


def _rows_aligned(raw_lines: list[tuple[int, float, list[Span]]], hy: float) -> bool:
    def rows(col: int) -> list[float]:
        return sorted(
            y for c, y, sp in raw_lines if c == col and hy + 1.0 < y < hy + WIDE_TABLE_PROBE and _is_table_font(sp)
        )

    left, right = rows(0), rows(1)
    if not left or not right:
        return False
    matched = sum(1 for y in right if any(abs(y - y2) < 1.0 for y2 in left))
    return matched / len(right) >= 0.8


def _table_run(raw_lines: list[tuple[int, float, list[Span]]], col: int, hy: float) -> list[float]:
    """Hauteurs des lignes de tableau d'une colonne sous un en-tête (en-tête compris), écart maximal 45 pt."""
    ys = sorted(y for c, y, sp in raw_lines if c == col and y > hy - 1.0 and _is_table_font(sp))
    run: list[float] = []
    for y in ys:
        if run and y - run[-1] > 45:  # cellules multi-lignes : les lignes d'un même tableau restent proches
            break
        run.append(y)
    return run


def _rows_span_aligned(raw_lines: list[tuple[int, float, list[Span]]], hy: float) -> bool:
    """Deux moitiés d'un même tableau pleine largeur (« Lever | Up » à gauche, « Down » à droite) : sous des
    en-têtes à la même hauteur, les lignes de tableau des deux colonnes commencent et finissent à la même hauteur."""
    left, right = _table_run(raw_lines, 0, hy + 1.0), _table_run(raw_lines, 1, hy + 1.0)
    return bool(left and len(right) >= 3 and abs(left[0] - right[0]) < 1.0 and abs(left[-1] - right[-1]) < 1.0)


def _widen_tables(raw_lines: list[tuple[int, float, list[Span]]], mid: float):
    groups: list[tuple[int, float, list[Span]]] = []
    for col, y, spans in sorted((r for r in raw_lines if _is_table_header(r[2])), key=lambda r: (r[0], r[1])):
        if groups and groups[-1][0] == col and abs(groups[-1][1] - y) < 1.0:
            groups[-1][2].extend(spans)
        else:
            groups.append((col, y, list(spans)))

    def text(spans: list[Span]) -> str:
        return normalize_space(" ".join(x.text for x in sorted(spans, key=lambda x: x.bbox[0])))

    wide_ys: list[float] = []
    half_ys: list[float] = []
    for col, y, spans in groups:
        if col != 0:
            continue
        for c2, y2, right in groups:
            if c2 == 1 and abs(y2 - y) < 1.0:
                if text(spans) == text(right):
                    break
                if min(x.bbox[0] for x in right) > mid + WIDE_TABLE_OFFSET or _rows_aligned(raw_lines, y):
                    wide_ys.append(y)
                elif _rows_span_aligned(raw_lines, y):
                    half_ys.append(y)
                break
    wide_ys.extend(y for col, y, spans in raw_lines if col == -1 and _is_table_font(spans))
    out = list(raw_lines)
    for hy in half_ys:
        # La moitié droite rejoint la colonne de gauche : elle se lit dans le même tableau, après son texte.
        right = set(_table_run(raw_lines, 1, hy))
        out = [(0, y, sp) if c == 1 and y in right and _is_table_font(sp) else (c, y, sp) for c, y, sp in out]
    if not wide_ys:
        return out
    order = sorted(range(len(out)), key=lambda i: out[i][1])
    for seed in sorted(set(wide_ys)):
        pos = next(n for n, i in enumerate(order) if abs(out[i][1] - seed) < 1.0)
        top = seed
        for i in reversed(order[:pos]):
            col, y, spans = out[i]
            if top - y > 20:
                break
            m = _main_span(spans)
            if _is_table_font(spans):
                out[i] = (-1, y, spans)
                top = y
            elif m.font.startswith("GillSans-SemiBold") and 10.2 <= m.size <= 10.8:
                out[i] = (-1, y, spans)
                break
            else:
                break
        last = seed
        for i in order[pos:]:
            col, y, spans = out[i]
            if y - last > 20 or not _is_table_font(spans):
                break
            out[i] = (-1, y, spans)
            last = y
    return out


def _cache_file(pdf_path: Path, cache_dir: Path) -> Path:
    code = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    return cache_dir / f"extract-{sha256_file(pdf_path)[:16]}-{code}.json"


def _line_to_json(l: Line) -> dict:
    return {"page": l.page, "column": l.column, "y": l.y, "spans": [asdict(s) for s in l.spans]}


def _line_from_json(d: dict) -> Line:
    spans = [
        Span(
            page=s["page"],
            text=s["text"],
            font=s["font"],
            size=s["size"],
            flags=s["flags"],
            bbox=tuple(s["bbox"]),
            origin=tuple(s["origin"]),
        )
        for s in d["spans"]
    ]
    return Line(page=d["page"], column=d["column"], y=d["y"], spans=spans)


INDENT_STEP = 8.0
INDENT_TOLERANCE = 0.6
MIN_TAB_LINES = 10


def _infer_indents(lines: list[Line]) -> list[Line]:
    """Alinéas de la traduction FR : le PDF EN marque le début d'un paragraphe par une tabulation, le PDF FR
    par un décalage de 8 pt. Dans un document sans tabulation, une ligne de corps isolée décalée de 8 pt par
    rapport à la marge de sa colonne (hors blocs décalés par une illustration) reçoit la tabulation et la
    position de marge, comme dans le PDF EN."""
    if sum(1 for l in lines if l.raw.startswith("\t")) >= MIN_TAB_LINES:
        return lines
    margin: dict[int, float] = {}
    for col in (0, 1):
        xs = [round(l.x0, 1) for l in lines if l.column == col and l.font.startswith("Cambria")]
        if xs:
            margin[col] = max(set(xs), key=xs.count)

    def shifted(l: Line) -> bool:
        return (
            l.column in margin
            and l.font.startswith("Cambria")
            and abs(l.x0 - margin[l.column] - INDENT_STEP) <= INDENT_TOLERANCE
        )

    out: list[Line] = []
    for k, l in enumerate(lines):
        near = [
            m for m in (lines[k - 1] if k else None, lines[k + 1] if k + 1 < len(lines) else None)
            if m is not None and m.page == l.page and m.column == l.column
        ]
        if shifted(l) and not any(shifted(m) for m in near):
            first = l.spans[0]
            spans = [replace(first, text="\t" + first.text, bbox=(first.bbox[0] - INDENT_STEP, *first.bbox[1:]))]
            out.append(Line(page=l.page, column=l.column, y=l.y, spans=spans + l.spans[1:]))
        else:
            out.append(l)
    return out


def extract_lines(pdf_path: Path | str, cache_dir: Path | str | None = None) -> list[Line]:
    pdf_path = Path(pdf_path)
    cache: Path | None = None
    if cache_dir is not None:
        cache_dir = Path(cache_dir)
        cache = _cache_file(pdf_path, cache_dir)
        if cache.exists():
            return [_line_from_json(d) for d in json.loads(cache.read_text(encoding="utf-8"))]
    with pymupdf.open(pdf_path) as doc:
        lines = _infer_indents([l for page in doc for l in _page_lines(page)])
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps([_line_to_json(l) for l in lines], ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache)
    return lines


def extract_spans(pdf_path: Path | str, cache_dir: Path | str | None = None) -> list[Span]:
    return [s for l in extract_lines(pdf_path, cache_dir) for s in l.spans]


def read_toc(pdf_path: Path | str) -> list[TocEntry]:
    with pymupdf.open(pdf_path) as doc:
        return [TocEntry(level=e[0], title=normalize_space(e[1]), page=e[2]) for e in doc.get_toc(simple=True)]


def read_cover_title(pdf_path: Path | str) -> str:
    """Titre courant du document (première ligne de l'en-tête de page)."""
    with pymupdf.open(pdf_path) as doc:
        return normalize_space(doc[0].get_text().split("\n")[0])


HEADING_LEVELS: dict[float, int] = {26.0: 1, 18.0: 2, 14.0: 3}
HEADING_FONT = "GillSans-SemiBold"


def detect_headings(
    lines: list[Line], levels: dict[float, int] = HEADING_LEVELS, font: str = HEADING_FONT
) -> list[TocEntry]:
    out: list[TocEntry] = []
    prev: Line | None = None
    for l in lines:
        if l.font.startswith(font) and l.size in levels:
            lvl = levels[l.size]
            if (
                out
                and prev is not None
                and prev.font == l.font
                and prev.size == l.size
                and prev.page == l.page
                and prev.column == l.column
                and 0 < l.y - prev.y <= l.size * 1.4
            ):
                last = out.pop()
                out.append(TocEntry(level=lvl, title=join_lines([last.title, l.text]), page=last.page))
            else:
                out.append(TocEntry(level=lvl, title=l.text, page=l.page))
            prev = l
        else:
            prev = None
    return out


_HYPHEN_END = re.compile(r"(?<=[A-Za-zÀ-ÿ])-$")
_COMPOUND_END = re.compile(r"[\w]-[A-Za-zÀ-ÿ]+-$")


def join_mode(left: str, right: str) -> str:
    if not left or not right:
        return "concat"
    if _HYPHEN_END.search(left) and right[:1].islower():
        return "concat" if _COMPOUND_END.search(left) else "hyphen"
    if left.endswith("/") and re.search(r"https?://\S+$", left):
        return "concat"
    if re.search(r"[A-Za-zÀ-ÿ]/$", left) and right[:1].isalpha():  # « Enlarge/ » puis « Reduce »
        return "concat"
    return "space"


def join_pair(left: str, right: str) -> str:
    mode = join_mode(left, right)
    if mode == "hyphen":
        return left[:-1] + right
    if mode == "concat":
        return left + right
    return left + " " + right


def join_lines(texts: list[str]) -> str:
    out = ""
    for t in texts:
        out = join_pair(out, normalize_space(t))
    return out
