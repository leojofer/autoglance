"""Small lookups over a PageTree."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from modal_app.schema import Node, PageTree, Section


def nodes(tree: PageTree) -> Iterator[Node]:
    def walk(ns: Iterable[Node]) -> Iterator[Node]:
        for n in ns:
            yield n
            yield from walk(n.children)

    for s in tree.sections:
        yield from walk(s.children)


def node_by_id(tree: PageTree) -> dict[str, Node]:
    return {n.id: n for n in nodes(tree)}


def sections_in_band(tree: PageTree, top: float, bottom: float) -> list[Section]:
    return [s for s in tree.sections if s.box.y < bottom and s.box.y + s.box.h > top]


def viewports_down(y: float, tree: PageTree) -> float:
    return y / tree.viewport.h
