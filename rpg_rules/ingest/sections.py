from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..core.slug import slugify
from .extract import Line, TocEntry, join_pair
from .markdown import is_sidebar_line, line_kind, lines_to_markdown

PAGE_WINDOW = 2


class SectionError(ValueError):
    pass


@dataclass
class SectionNode:
    id: str
    title: str
    toc_level: int
    depth: int
    order: int
    parent_id: str | None
    toc_page: int
    start: int = -1
    heading_end: int = -1
    sidebar: bool = False
    lines: list[int] = field(default_factory=list)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower().replace("’", "'"))


def _heading_text(lines: list[Line], i: int) -> tuple[str, int]:
    text = lines[i].text
    j = i + 1
    while (
        j < len(lines)
        and line_kind(lines[j]) == line_kind(lines[i])
        and lines[j].size == lines[i].size
        and lines[j].page == lines[i].page
        and 0 < lines[j].y - lines[j - 1].y <= lines[i].size * 1.4
    ):
        text = join_pair(text, lines[j].text)
        j += 1
    return text, j


def build_tree(toc: list[TocEntry]) -> list[SectionNode]:
    entries = toc[1:] if toc and toc[0].level == 1 else toc
    base = min(e.level for e in entries)
    nodes: list[SectionNode] = []
    stack: list[SectionNode] = []
    counters: dict[str | None, int] = {}
    used: set[str] = set()
    for e in entries:
        depth = e.level - base + 1
        while stack and stack[-1].depth >= depth:
            stack.pop()
        parent = stack[-1] if stack else None
        pid = parent.id if parent else None
        sid = (pid + "/" if pid else "") + slugify(e.title)
        n = 2
        base_id = sid
        while sid in used:
            sid = f"{base_id}-{n}"
            n += 1
        used.add(sid)
        order = counters.get(pid, 0)
        counters[pid] = order + 1
        node = SectionNode(
            id=sid, title=e.title, toc_level=e.level, depth=depth, order=order, parent_id=pid, toc_page=e.page
        )
        nodes.append(node)
        stack.append(node)
    return nodes


def locate(nodes: list[SectionNode], lines: list[Line]) -> None:
    cands = [i for i, l in enumerate(lines) if line_kind(l) in ("heading", "sidebar_title")]
    pos = 0
    for node in nodes:
        target = _norm(node.title)
        found = None
        for strict in (True, False):
            for i in cands:
                if i < pos or abs(lines[i].page - node.toc_page) > PAGE_WINDOW:
                    continue
                text, end = _heading_text(lines, i)
                t = _norm(text)
                if (t == target) if strict else (t and (target.startswith(t) or t.startswith(target))):
                    found = (i, end)
                    break
            if found:
                break
        if found is None:
            raise SectionError(f"titre du sommaire introuvable : {node.title!r} (p. {node.toc_page})")
        node.start, node.heading_end = found
        node.sidebar = line_kind(lines[found[0]]) == "sidebar_title"
        pos = found[1]


def assign_lines(nodes: list[SectionNode], lines: list[Line], claimed: set[int]) -> None:
    starts = {n.start: n for n in nodes}
    current: SectionNode | None = None
    sidebar: SectionNode | None = None
    skip_until = -1
    for i, l in enumerate(lines):
        if i in starts:
            node = starts[i]
            skip_until = node.heading_end
            if node.sidebar:
                sidebar = node
            else:
                current, sidebar = node, None
            continue
        if i < skip_until:
            continue
        if sidebar is not None:
            if is_sidebar_line(l):
                if i not in claimed:
                    sidebar.lines.append(i)
                continue
            sidebar = None
        if current is not None and i not in claimed:
            current.lines.append(i)


def section_records(nodes: list[SectionNode], lines: list[Line], edition_id: str, lang: str = "en") -> list[dict]:
    out = []
    for n in nodes:
        out.append(
            {
                "id": n.id,
                "edition_id": edition_id,
                "parent_id": n.parent_id,
                "order": n.order,
                "depth": n.depth,
                "title": {lang: n.title},
                "body_md": {lang: lines_to_markdown([lines[i] for i in n.lines], lang)},
                "page": {lang: lines[n.start].page},
            }
        )
    return out
