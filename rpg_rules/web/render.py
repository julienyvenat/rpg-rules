from __future__ import annotations

import html
import re
from urllib.parse import quote

from markdown_it import MarkdownIt
from markdown_it.token import Token
from markupsafe import Markup


def rule_url(edition, entity_id, lang):
    typ, slug = entity_id.split("/", 1)
    return f"/{quote(edition, safe='')}/{quote(typ, safe='')}/{quote(slug, safe='')}?lang={lang}"


def render_markdown(source, references=(), edition="", lang="en"):
    markdown = MarkdownIt("commonmark", {"html": False}).enable("table")
    names = {e["name"]: e["id"] for e in references if e.get("name")}
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?!\w)", re.I) if names else None
    by_key = {name.casefold(): ident for name, ident in names.items()}
    tokens = markdown.parse(source or "")
    if pattern:
        for token in tokens:
            if not token.children:
                continue
            children, link_depth = [], 0
            for child in token.children:
                if child.type == "link_open":
                    link_depth += 1
                if child.type == "text" and not link_depth:
                    rendered, start = [], 0
                    for match in pattern.finditer(child.content):
                        rendered.append(html.escape(child.content[start:match.start()]))
                        target = rule_url(edition, by_key[match.group().casefold()], lang)
                        rendered.append(f'<a href="{html.escape(target, quote=True)}">{html.escape(match.group())}</a>')
                        start = match.end()
                    rendered.append(html.escape(child.content[start:]))
                    replacement = Token("html_inline", "", 0)
                    replacement.content = "".join(rendered)
                    children.append(replacement)
                else:
                    children.append(child)
                if child.type == "link_close":
                    link_depth -= 1
            token.children = children
    return Markup(markdown.renderer.render(tokens, markdown.options, {}))
