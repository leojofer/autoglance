"""Apply valid ops to the page tree. Render applies the same ops to the DOM."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from modal_app.rewrite.index import TreeIndex
from modal_app.schema import (
    Clone,
    Insert,
    InsertBlock,
    Move,
    Op,
    PageTree,
    Remove,
    ReplaceText,
    Restyle,
    StyleRefs,
)

ROLE_TAG = {
    "heading": "h3",
    "paragraph": "p",
    "list": "ul",
    "list_item": "li",
    "button": "a",
    "link": "a",
    "price": "p",
    "testimonial": "blockquote",
    "group": "div",
}
"""The tag of a new block that borrows no existing node's look."""


ID_STRIDE = 1000
"""Each op numbers its new nodes in its own block of ids."""


def new_ids(tree: PageTree, ops: Sequence[Op]) -> dict[str, list[str]]:
    """The ids of the nodes each clone or insert creates, in preorder.

    Op o5 numbers from 5 * ID_STRIDE above the tree's ids, so a node keeps its
    id whichever other ops are kept, and the improved tree and the improved
    snapshot agree."""
    idx = TreeIndex(tree)
    base = (idx.max_id() // ID_STRIDE + 1) * ID_STRIDE
    out: dict[str, list[str]] = {}
    for op in ops:
        if isinstance(op, Clone):
            count = sum(1 for _ in idx.subtree(op.id))
        elif isinstance(op, Insert):
            count = _block_count(op.block)
        else:
            continue
        if count >= ID_STRIDE:
            raise ValueError(f"{op.op_id} creates {count} nodes; at most {ID_STRIDE - 1} fit")
        start = base + int(op.op_id[1:]) * ID_STRIDE
        out[op.op_id] = [f"n{i}" for i in range(start, start + count)]
    return out


def _block_count(b: InsertBlock) -> int:
    return 1 + sum(_block_count(c) for c in b.children)


def merge_style(style: dict[str, Any], refs: StyleRefs) -> dict[str, Any]:
    return {**style, **refs.model_dump(exclude_none=True)}


def apply_to_tree(tree: PageTree, ops: Sequence[Op]) -> PageTree:
    """The improved tree. `ops` must have passed `validate`. New nodes get the
    box of their anchor's bottom edge until render measures them."""
    idx = TreeIndex(tree)
    ids = new_ids(tree, ops)
    doc = tree.model_dump()
    sections: list[dict[str, Any]] = doc["sections"]
    nodes: dict[str, dict[str, Any]] = {}
    siblings: dict[str, list[dict[str, Any]]] = {}

    def index(lst: list[dict[str, Any]]) -> None:
        for n in lst:
            nodes[n["id"]] = n
            siblings[n["id"]] = lst
            index(n["children"])

    for s in sections:
        index(s["children"])

    def place(new: dict[str, Any], after_id: str) -> None:
        lst = siblings[after_id]
        lst.insert(next(i for i, n in enumerate(lst) if n["id"] == after_id) + 1, new)
        nodes[new["id"]] = new
        siblings[new["id"]] = lst
        index(new["children"])

    def detach(id: str) -> dict[str, Any]:
        lst = siblings.pop(id)
        lst.remove(node := nodes.pop(id))
        return node

    for op in ops:
        match op:
            case ReplaceText():
                nodes[op.id]["text"] = op.text
            case Restyle():
                nodes[op.id]["style"] = merge_style(nodes[op.id]["style"], op.token_refs)
            case Move() if idx.is_section_only(op.id):
                sec = next(s for s in sections if s["id"] == op.id)
                sections.remove(sec)
                at = next(i for i, s in enumerate(sections) if s["id"] == op.after_id)
                sections.insert(at + 1, sec)
            case Move():
                place(detach(op.id), op.after_id)
            case Clone():
                copy = _renumber(idx.nodes[op.id].model_dump(), iter(ids[op.op_id]))
                if op.overrides.text is not None:
                    copy["text"] = op.overrides.text
                copy["style"] = merge_style(copy["style"], op.overrides.style)
                place(copy, op.after_id)
            case Insert():
                a = nodes[op.after_id]["box"]
                box = {"x": a["x"], "y": a["y"] + a["h"], "w": a["w"], "h": 0.0}
                place(_block_node(op.block, iter(ids[op.op_id]), idx, box), op.after_id)
            case Remove() if idx.is_section_only(op.id):
                sections[:] = [s for s in sections if s["id"] != op.id]
            case Remove():
                detach(op.id)
    # A repeated primary CTA is a primary CTA too; a removed one is gone.
    primary = doc["meta"]["primary_cta_ids"]
    for op in ops:
        if isinstance(op, Clone) and op.id in primary:
            primary.append(ids[op.op_id][0])
    improved = PageTree.model_validate(doc)
    present = set(TreeIndex(improved).nodes)
    return improved.model_copy(
        update={"meta": improved.meta.model_copy(update={"primary_cta_ids": [i for i in primary if i in present]})}
    )


def _renumber(node: dict[str, Any], ids: Any) -> dict[str, Any]:
    node["id"] = next(ids)
    node["children"] = [_renumber(c, ids) for c in node["children"]]
    return node


def _block_node(b: InsertBlock, ids: Any, idx: TreeIndex, box: dict[str, float]) -> dict[str, Any]:
    return {
        "id": next(ids),
        "role": b.role,
        "tag": idx.nodes[b.like].tag if b.like else ROLE_TAG[b.role],
        "text": b.text,
        "attrs": {"href": b.href} if b.href else {},
        "box": box,
        "style": b.style.model_dump(),
        "children": [_block_node(c, ids, idx, box) for c in b.children],
    }
