from __future__ import annotations

import re
from dataclasses import dataclass, field

from .extract import SPAN_GAP, Line, Span, join_mode, join_pair, normalize_space

HEADING_SIZES: dict[float, int] = {26.0: 1, 18.0: 2, 14.77: 3, 14.0: 3, 12.0: 4}
PARAGRAPH_GAP = 1.45
ROW_GAP = 13.8
OUTDENT = 4.0
BULLET = re.compile(r"^[•●▪]\s*")
NUMBERED = re.compile(r"^(\d+)[:.]\s+")
COLON = {"en": ":", "fr": " :"}
CAPTION_SPLIT_GAP = 30.0
CAPTION_SPLIT_TOLERANCE = 15.0


def line_kind(line: Line) -> str:
    font, size = line.font, line.size
    if font.startswith("GillSans-Bold-SC700") and size >= 10.5:
        return "sidebar_title"
    if font.startswith("GillSans-SemiBold") and size >= 11.5 and size <= 30:
        return "heading"
    if font.startswith("GillSans-SemiBold") and 10.2 <= size <= 10.8:
        return "table_caption"
    if font.startswith("GillSans-SemiBold") and 9.1 <= size <= 9.35:
        return "table_header"
    if (font.startswith("GillSans") and 8.5 <= size < 9.1 and "SC700" not in font) or font.startswith("ScalaSans"):
        return "sidebar"
    if font.startswith("GillSans") and 9.4 <= size <= 9.85:
        return "table_cell"
    return "body"


def is_sidebar_line(line: Line) -> bool:
    return line_kind(line) in ("sidebar", "sidebar_title")


def heading_level(line: Line) -> int:
    best = min(HEADING_SIZES, key=lambda s: abs(s - line.size))
    return HEADING_SIZES[best]


def _style(span: Span) -> tuple[bool, bool]:
    return (span.bold, span.italic)


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("*", "\\*").replace("|", "\\|")


@dataclass
class Runs:
    items: list[list] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(t for t, _ in self.items)

    def add_line(self, line: Line) -> None:
        runs = []
        prev: Span | None = None
        for sp in line.spans:
            t = sp.text.replace("\t", " ").replace("\u00a0", " ")
            if not t:
                continue
            gap = prev is not None and sp.bbox[0] - prev.bbox[2] > SPAN_GAP
            if gap and not t[:1].isspace() and not runs[-1][0][-1:].isspace():
                t = " " + t
            runs.append([t, _style(sp)])
            prev = sp
        while runs and not runs[0][0].strip():
            runs.pop(0)
        while runs and not runs[-1][0].strip():
            runs.pop()
        if not runs:
            return
        runs[0][0] = runs[0][0].lstrip()
        runs[-1][0] = re.sub("\u00ad$", "-", runs[-1][0].rstrip())
        for r in runs:
            r[0] = r[0].replace("\u00ad", "").replace("\u200b", "")
        if self.items:
            left = self.items[-1][0]
            mode = join_mode(left, runs[0][0])
            if mode == "hyphen":
                self.items[-1][0] = left[:-1]
            elif mode == "space":
                self.items.append([" ", (False, False)])
        self.items.extend(runs)

    def strip_prefix(self, n: int) -> None:
        while n > 0 and self.items:
            t = self.items[0][0]
            if len(t) <= n:
                n -= len(t)
                self.items.pop(0)
            else:
                self.items[0][0] = t[n:]
                n = 0
        if self.items:
            self.items[0][0] = self.items[0][0].lstrip()

    def markdown(self) -> str:
        merged: list[list] = []
        for t, st in self.items:
            if merged and (merged[-1][1] == st or not t.strip()):
                merged[-1][0] += t
            elif merged and not merged[-1][0].strip():
                merged[-1] = [merged[-1][0] + t, st]
            else:
                merged.append([t, st])
        out = []
        for t, (b, i) in merged:
            t = re.sub(r"\s+", " ", t)
            core = t.strip()
            if not core:
                out.append(" ")
                continue
            lead = " " if t[:1].isspace() else ""
            trail = " " if t[-1:].isspace() else ""
            mark = "***" if b and i else "**" if b else "*" if i else ""
            out.append(f"{lead}{mark}{_escape(core)}{mark}{trail}")
        return re.sub(r" {2,}", " ", "".join(out)).strip()


def _cells(line_spans: list[Span], starts: list[float]) -> list[list[Span]]:
    bounds = [s - 6 for s in starts] + [10_000.0]
    out: list[list[Span]] = [[] for _ in starts]
    last: int | None = None
    filled = [sp for sp in line_spans if sp.text.strip()]
    if len(filled) == 1 and filled[0].italic and filled[0].bbox[0] < bounds[1]:
        # libellé de groupe en italique, plus long que la première colonne : il reste dans la première
        out[0].append(filled[0])
        return out
    for sp in line_spans:
        if not sp.text.strip():
            if sp.text and last is not None:  # espace entre deux spans d'une même cellule (« 1–2, » puis « Darkness »)
                out[last].append(sp)
            continue
        best, best_ov = 0, -1e9
        for i in range(len(starts)):
            lo, hi = bounds[i], bounds[i + 1]
            ov = min(sp.bbox[2], hi) - max(sp.bbox[0], lo)
            if ov > best_ov:
                best, best_ov = i, ov
        out[best].append(sp)
        last = best
    return out


def _column_starts(header_lines: list[Line]) -> list[float]:
    best = max(header_lines, key=lambda l: sum(1 for sp in l.spans if sp.text.strip()))
    xs: list[float] = []
    for sp in best.spans:
        if sp.text.strip() and all(abs(sp.bbox[0] - x) > 8 for x in xs):
            xs.append(sp.bbox[0])
    return sorted(xs)


def _is_header_span(sp: Span) -> bool:
    return sp.font.startswith("GillSans-SemiBold") and 9.1 <= sp.size <= 9.35


def _is_kv_line(line: Line) -> bool:
    spans = [sp for sp in line.spans if sp.text.strip()]
    return bool(spans) and _is_header_span(spans[0]) and any(not sp.bold for sp in spans)


def _cell_text(spans: list[Span]) -> str:
    return normalize_space("".join(s.text for s in spans))


def _cell_markdown(runs: Runs) -> str:
    """Contenu d'une cellule : seul l'italique est conservé (le gras des cellules est typographique), et
    seulement si la cellule mélange italique et texte droit (une cellule toute en italique est un libellé
    de ligne ou de groupe, pas une mise en valeur : « Simple Melee Weapons »)."""
    items = [(t, (False, i)) for t, (_, i) in runs.items]
    if all(i for t, (_, i) in items if t.strip()):
        items = [(t, (False, False)) for t, _ in items]
    return Runs([list(it) for it in items]).markdown()


class _Table:
    def __init__(self, header_lines: list[Line]):
        self.starts = _column_starts(header_lines)
        self.header = [""] * len(self.starts)
        for l in header_lines:
            for i, c in enumerate(_cells(l.spans, self.starts)):
                self.header[i] = join_pair(self.header[i], _cell_text(c))
        self.signature = " ".join(l.text for l in header_lines)
        self.rows: list[list[Runs]] = []
        self.last: Line | None = None
        self.split: list[tuple[float, str]] | None = None

    def add(self, line: Line) -> None:
        cells = _cells(line.spans, self.starts)
        new_row = (
            self.last is None
            or not self.rows
            or line.page != self.last.page
            or line.column != self.last.column
            or line.y - self.last.y >= ROW_GAP
        )
        if new_row:
            self.rows.append([Runs() for _ in cells])
        for runs, c in zip(self.rows[-1], cells):
            if c:
                runs.add_line(Line(line.page, line.column, line.y, c))
        self.last = line

    def markdown(self) -> str:
        def fmt(cells: list[str]) -> str:
            return "| " + " | ".join(cells) + " |"

        def render(cols: list[int]) -> str:
            header = [_escape(self.header[i]) for i in cols]
            out = [fmt(header), "| " + " | ".join("---" for _ in header) + " |"]
            for r in self.rows:
                cells = [_cell_markdown(r[i]) for i in cols]
                if any(cells):
                    out.append(fmt(cells))
            return "\n".join(out)

        if not self.split:
            return render(list(range(len(self.header))))
        # Légendes côte à côte (« Temperature » / « Wind ») : un tableau par légende.
        groups: list[list[int]] = [[] for _ in self.split]
        for i, x in enumerate(self.starts):
            g = max([0] + [n for n, (gx, _) in enumerate(self.split) if x >= gx - CAPTION_SPLIT_TOLERANCE])
            groups[g].append(i)
        parts = []
        for (_, caption), cols in zip(self.split, groups):
            parts.append("**" + _escape(caption) + "**")
            if cols:
                parts.append(render(cols))
        return "\n\n".join(parts)


def caption_groups(line: Line) -> list[tuple[float, str]]:
    """Découpe une ligne de légende en légendes côte à côte (écart horizontal important)."""
    groups: list[list] = []
    prev: Span | None = None
    for sp in line.spans:
        if not sp.text.strip():
            continue
        if prev is None or sp.bbox[0] - prev.bbox[2] > CAPTION_SPLIT_GAP:
            groups.append([sp.bbox[0], sp.text])
        else:
            groups[-1][1] = groups[-1][1] + (" " if sp.bbox[0] - prev.bbox[2] > SPAN_GAP else "") + sp.text
        prev = sp
    return [(x, normalize_space(t)) for x, t in groups]


def _continues(prev: Line, line: Line, across_gap: bool = False) -> bool:
    if line_kind(line) != "body" or line.indented:
        return False
    if prev.page == line.page and prev.column == line.column and not across_gap:
        return line.y - prev.y <= line.size * PARAGRAPH_GAP and prev.x0 - line.x0 <= OUTDENT
    return True


def defer_sidebars(lines: list[Line]) -> list[Line]:
    out = list(lines)
    i = 0
    while i < len(out):
        if not is_sidebar_line(out[i]) or i == 0 or line_kind(out[i - 1]) != "body":
            i += 1
            continue
        j = i
        while j < len(out) and is_sidebar_line(out[j]):
            j += 1
        k = j
        prev = out[i - 1]
        while k < len(out) and _continues(prev, out[k], across_gap=k == j):
            prev = out[k]
            k += 1
        if k > j:
            out[i:k] = out[j:k] + out[i:j]
            i = k
        else:
            i = j
    return out


def _plain_markdown(lines: list[Line], lang: str = "en") -> str:
    lines = defer_sidebars(lines)
    blocks: list[str] = []
    para: Runs | None = None
    para_kind = ""
    para_list = False
    para_first: Line | None = None
    para_last: Line | None = None
    table: _Table | None = None
    pending_split: list[tuple[float, str]] | None = None
    header_buf: list[Line] = []
    heading_buf: list[Line] = []

    def flush_para():
        nonlocal para, para_first, para_last, para_list
        if para is not None and para.items:
            raw = para.text
            prefix = ""
            m = BULLET.match(raw) or NUMBERED.match(raw)
            if m:
                prefix = "- " if BULLET.match(raw) else f"{m.group(1)}. "
                para.strip_prefix(m.end())
            elif para_list:
                prefix = "- "
            md = prefix + para.markdown()
            if para_kind == "sidebar":
                md = "> " + md
            blocks.append(md)
        para, para_first, para_last, para_list = None, None, None, False

    def flush_table():
        nonlocal table
        if table is not None:
            blocks.append(table.markdown())
        table = None

    def flush_heading():
        nonlocal heading_buf
        if heading_buf:
            text = ""
            for h in heading_buf:
                text = join_pair(text, h.text)
            blocks.append("#" * heading_level(heading_buf[0]) + " " + _escape(text))
        heading_buf = []

    kv: list[list[str]] = []
    kv_last: Line | None = None

    def flush_kv():
        nonlocal kv, kv_last
        for key, value in kv:
            colon = COLON.get(lang, ":")
            blocks.append(f"- **{_escape(key)}{colon}** {_escape(value)}" if value else f"- **{_escape(key)}**")
        kv, kv_last = [], None

    def flush_all():
        flush_para()
        flush_table()
        flush_heading()
        flush_kv()

    for line in lines:
        kind = line_kind(line)
        if pending_split and kind != "table_header" and not header_buf:
            blocks.append("**" + _escape(" ".join(t for _, t in pending_split)) + "**")
            pending_split = None
        if kind == "table_header" and _is_kv_line(line) and not header_buf:
            flush_para()
            flush_table()
            flush_heading()
            key = normalize_space("".join(sp.text for sp in line.spans if _is_header_span(sp)))
            value = normalize_space("".join(sp.text for sp in line.spans if not _is_header_span(sp)))
            if (
                kv
                and kv_last is not None
                and line.page == kv_last.page
                and line.column == kv_last.column
                and line.y - kv_last.y < ROW_GAP
            ):
                # libellé sur deux lignes dont chacune porte un bout de valeur (traduction FR)
                kv[-1][0] = join_pair(kv[-1][0], key)
                if value:
                    kv[-1][1] = join_pair(kv[-1][1], value)
            else:
                kv.append([key, value])
            kv_last = line
            continue
        if kv:
            if (
                kind in ("table_header", "table_cell")
                and kv_last is not None
                and line.page == kv_last.page
                and line.column == kv_last.column
                and line.y - kv_last.y < ROW_GAP
            ):
                i = 0 if kind == "table_header" else 1
                kv[-1][i] = join_pair(kv[-1][i], line.text)
                kv_last = line
                continue
            flush_kv()
        if kind != "table_header" and header_buf:
            if table is not None and " ".join(l.text for l in header_buf) == table.signature:
                table.starts = _column_starts(header_buf)
            else:
                flush_table()
                table = _Table(header_buf)
                table.split, pending_split = pending_split, None
            header_buf = []
        if kind == "heading":
            flush_para()
            flush_table()
            if heading_buf and (
                heading_buf[-1].size != line.size
                or heading_buf[-1].page != line.page
                or line.y - heading_buf[-1].y > line.size * 1.4
            ):
                flush_heading()
            heading_buf.append(line)
            continue
        flush_heading()
        if kind == "table_header":
            flush_para()
            header_buf.append(line)
            continue
        if kind == "table_cell" and table is not None:
            table.add(line)
            continue
        if table is not None:
            flush_table()
        if kind == "table_caption":
            flush_para()
            groups = caption_groups(line)
            if len(groups) > 1:
                pending_split = groups
            else:
                blocks.append("**" + _escape(line.text) + "**")
            continue
        if kind == "sidebar_title":
            flush_para()
            blocks.append("> **" + _escape(line.text) + "**")
            continue
        block_kind = "sidebar" if kind == "sidebar" else "body"
        text = line.text
        starts_new = (
            para is None
            or block_kind != para_kind
            or line.indented
            or bool(BULLET.match(text))
            or bool(NUMBERED.match(text))
            or kind == "table_cell"
            or (
                para_last is not None
                and para_last.page == line.page
                and para_last.column == line.column
                and (line.y - para_last.y > line.size * PARAGRAPH_GAP or para_last.x0 - line.x0 > OUTDENT)
            )
        )
        if starts_new:
            flush_para()
            para = Runs()
            para_kind = block_kind
            para_first = line
        elif (
            para_first is not None
            and para_last is para_first
            and para_first.page == line.page
            and para_first.column == line.column
            and line.x0 - para_first.x0 > OUTDENT
        ):
            para_list = True
        para.add_line(line)
        para_last = line
        if kind == "table_cell":
            flush_para()
    flush_all()
    if header_buf:
        blocks.append(_Table(header_buf).markdown())
    md = "\n\n".join(b for b in blocks if b.strip())
    return re.sub(r"(?m)^(> .*)\n\n(?=> )", r"\1\n>\n", md)


def lines_to_markdown(lines: list[Line], lang: str = "en") -> str:
    """Rendu Markdown ; les stat blocks sont rendus par statblock.render_markdown."""
    from .statblock import is_statblock_title, parse_statblock, render_markdown

    parts: list[str] = []
    buf: list[Line] = []
    i = 0
    while i < len(lines):
        if is_statblock_title(lines, i):
            if buf:
                parts.append(_plain_markdown(buf, lang))
                buf = []
            sb = parse_statblock(lines, i, len(lines), lang)
            parts.append(render_markdown(sb, lang, heading="###"))
            i = sb.end
            continue
        buf.append(lines[i])
        i += 1
    if buf:
        parts.append(_plain_markdown(buf, lang))
    return "\n\n".join(p for p in parts if p.strip())
