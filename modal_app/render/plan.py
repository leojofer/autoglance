"""Compile ops into the concrete steps apply.js runs on the snapshot.

Token ids become CSS values here, so the browser side stays a dumb executor."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from modal_app.rewrite.apply import ROLE_TAG, new_ids
from modal_app.rewrite.index import TreeIndex
from modal_app.schema import (
    Clone,
    Insert,
    InsertBlock,
    Move,
    Node,
    Op,
    PageTree,
    Remove,
    ReplaceText,
    Restyle,
    StyleRefs,
)

Css = dict[str, str]


def compile_plan(tree: PageTree, ops: Sequence[Op]) -> dict[str, Any]:
    idx = TreeIndex(tree)
    ids = new_ids(tree, ops)
    gap = _spacing(tree, 0.25)

    def css(refs: StyleRefs) -> tuple[Css, Css]:
        """(box, text): box styles go on the element, text styles also on everything inside it."""
        t = tree.tokens
        colors = {c.id: c.value for c in t.colors}
        box: Css = {}
        text: Css = {}
        if refs.background:
            box |= {"background-color": colors[refs.background], "background-image": "none"}
        if refs.radius:
            box["border-radius"] = f"{next(r.value for r in t.radii if r.id == refs.radius):g}px"
        if refs.color:
            text["color"] = colors[refs.color]
        if refs.typography:
            ty = next(x for x in t.typography if x.id == refs.typography)
            text |= {
                "font-family": f'"{ty.family}", sans-serif',
                "font-size": f"{ty.size:g}px",
                "font-weight": str(ty.weight),
                "line-height": f"{ty.line_height:g}px",
            }
        return box, text

    def block(b: InsertBlock, new: Any) -> dict[str, Any]:
        box, text = css(b.style)
        return {
            "id": next(new),
            "tag": idx.nodes[b.like].tag if b.like else ROLE_TAG[b.role],
            "like": b.like,
            "text": b.text,
            "href": b.href,
            "box": box if b.like else _default_layout(b.role, gap) | box,
            "textCss": text,
            "children": [block(c, new) for c in b.children],
        }

    steps: list[dict[str, Any]] = []
    for op in ops:
        match op:
            case ReplaceText():
                steps.append({"k": "text", "id": op.id, "text": op.text})
            case Restyle():
                box, text = css(op.token_refs)
                steps.append({"k": "style", "id": op.id, "box": box, "textCss": text})
            case Move():
                steps.append({"k": "move", "id": op.id, "after": op.after_id})
            case Clone():
                box, text = css(op.overrides.style)
                old = [n.id for n in _preorder(idx.nodes[op.id])]
                steps.append({
                    "k": "clone", "op": op.op_id, "id": op.id, "after": op.after_id,
                    "ids": dict(zip(old, ids[op.op_id], strict=True)),
                    "text": op.overrides.text, "box": box, "textCss": text,
                })
            case Insert():
                root = block(op.block, iter(ids[op.op_id]))
                root["box"] = {"margin": f"{gap / 2:g}px 0 {gap:g}px"} | root["box"]
                steps.append({"k": "insert", "after": op.after_id, "block": root})
            case Remove():
                steps.append({"k": "remove", "id": op.id})
    return {"keep": [*idx.sections, *idx.nodes], "steps": steps}


def _preorder(n: Node) -> list[Node]:
    return [n, *(d for c in n.children for d in _preorder(c))]


def _spacing(tree: PageTree, q: float) -> float:
    s = tree.tokens.spacing or [16.0]
    return s[int(q * (len(s) - 1))]


def _default_layout(role: str, gap: float) -> Css:
    if role == "group":
        return {"display": "flex", "flex-wrap": "wrap", "align-items": "center", "gap": f"{gap:g}px",
                "margin": f"{gap:g}px 0"}
    if role == "button":
        return {"display": "inline-block", "padding": f"{gap * 0.75:g}px {gap * 1.5:g}px", "text-decoration": "none"}
    return {"margin": f"0 0 {gap:g}px"}
