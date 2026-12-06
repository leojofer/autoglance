"""Anchors: how the embed script finds a captured node on the live page.

Ops target nodes by `data-ag-id`, an attribute that exists only in the capture's
DOM snapshot. The live page has no such ids, so each node an op touches gets an
anchor read from the snapshot: its tag, its path from <body>, its DOM id if it
has one, and a hash of its text. embed.js resolves the same anchor on the live
DOM with the same rules (locate in embed.js) and skips any op whose nodes it
can't find exactly, so a page that changed since the capture is left alone.

The snapshot is the browser's own serialization of the live DOM after scripts
ran (capture/snapshot.js), so a plain HTML parser reads back its structure.
Both sides must agree on three things, kept in step with embed.js:
  - SKIP: tags that never count in a path (the snapshot drops or rewrites them),
  - NO_TEXT: tags whose text never counts,
  - text_hash: whitespace collapsed as JS `\\s`, then 32-bit FNV-1a over UTF-16 units.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser

from modal_app.publish.patch import Anchor

SKIP = frozenset({
    "script", "style", "link", "noscript", "template", "meta", "base", "object", "embed", "source", "title",
})
"""Never counted in a path: the snapshot removes or rewrites these, and pages add them at will."""
NO_TEXT = frozenset({"script", "style", "noscript", "template"})
VOID = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "keygen", "link", "meta", "param", "source",
    "track", "wbr",
})
WS = re.compile("[\t\n\v\f\r    -     　﻿]+")
"""Exactly the characters JS `\\s` matches, so both sides collapse the same text."""
ID_ATTR = "data-ag-id"


@dataclass(eq=False)
class El:
    tag: str
    attrs: dict[str, str]
    parent: El | None = None
    children: list[El | str] = field(default_factory=list)

    def elements(self) -> Iterable[El]:
        return (c for c in self.children if isinstance(c, El))


class _Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = El("#document", {})
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        el = El(tag, {k: v or "" for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(el)
        if tag not in VOID:
            self.stack.append(el)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.stack[-1].children.append(El(tag, {k: v or "" for k, v in attrs}, self.stack[-1]))

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def parse(html: str) -> El:
    b = _Builder()
    b.feed(html)
    b.close()
    return b.root


def text_of(el: El) -> str:
    parts: list[str] = []

    def walk(e: El) -> None:
        for c in e.children:
            if isinstance(c, str):
                parts.append(c)
            elif c.tag not in NO_TEXT:
                walk(c)

    walk(el)
    return WS.sub(" ", "".join(parts)).strip()


def text_hash(text: str) -> str:
    """32-bit FNV-1a over UTF-16 code units, as embed.js computes it."""
    data = text.encode("utf-16-le")
    h = 0x811C9DC5
    for (unit,) in struct.iter_unpack("<H", data):
        h ^= unit
        h = (h * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def path_of(el: El, body: El) -> list[tuple[str, int]]:
    """(tag, index among the parent's counted children of that tag), from <body> down."""
    steps: list[tuple[str, int]] = []
    while el is not body:
        parent = el.parent
        if parent is None:
            raise ValueError("element is not inside <body>")
        same = [c for c in parent.elements() if c.tag == el.tag and c.tag not in SKIP]
        steps.append((el.tag, same.index(el)))
        el = parent
    return steps[::-1]


def _walk(el: El) -> Iterable[El]:
    for c in el.elements():
        yield c
        yield from _walk(c)


def anchors(snapshot_html: str, ids: Iterable[str]) -> dict[str, Anchor]:
    """An anchor for each of `ids` the snapshot holds. Missing ids are left out."""
    root = parse(snapshot_html)
    body = next((e for e in _walk(root) if e.tag == "body"), None)
    if body is None:
        raise ValueError("the snapshot has no <body>")
    wanted = set(ids)
    out: dict[str, Anchor] = {}
    for el in [body, *_walk(body)]:
        id = el.attrs.get(ID_ATTR)
        if id not in wanted or id in out or el.tag in SKIP:
            continue
        out[id] = Anchor(
            id=id,
            tag=el.tag,
            path=[list(s) for s in path_of(el, body)],
            dom_id=el.attrs.get("id") or None,
            text_hash=text_hash(text_of(el)),
        )
    return out
