"""Lookups over a PageTree that every rewrite step needs."""

from __future__ import annotations

from collections.abc import Iterator

from modal_app.schema import Node, PageTree, Section

INTERACTIVE = frozenset({"button", "link", "form", "input"})


class TreeIndex:
    """Nodes by id, each node's parent, and the sections.

    A section's id is usually the DOM wrapper of its blocks, which is not a
    Node. When a section's id is also its first block's id, the id means the
    node."""

    def __init__(self, tree: PageTree):
        self.tree = tree
        self.nodes: dict[str, Node] = {}
        self.parent: dict[str, str | None] = {}
        self.sections: dict[str, Section] = {s.id: s for s in tree.sections}
        for s in tree.sections:
            for block in s.children:
                self._add(block, None)

    def _add(self, node: Node, parent: str | None) -> None:
        self.nodes[node.id] = node
        self.parent[node.id] = parent
        for c in node.children:
            self._add(c, node.id)

    def is_section_only(self, id: str) -> bool:
        return id in self.sections and id not in self.nodes

    def known(self, id: str) -> bool:
        return id in self.nodes or id in self.sections

    def ancestors(self, id: str) -> Iterator[Node]:
        p = self.parent.get(id)
        while p is not None:
            yield self.nodes[p]
            p = self.parent[p]

    def subtree(self, id: str) -> Iterator[Node]:
        """`id` and everything under it. A section-only id yields its blocks' subtrees."""
        roots = [self.nodes[id]] if id in self.nodes else list(self.sections[id].children)
        stack = roots
        while stack:
            n = stack.pop()
            yield n
            stack.extend(n.children)

    def roles(self) -> set[str]:
        return {n.role for n in self.nodes.values()}

    def hrefs(self) -> set[str]:
        return {n.attrs["href"] for n in self.nodes.values() if "href" in n.attrs}

    def max_id(self) -> int:
        return max(int(i[1:]) for i in [*self.nodes, *self.sections])
