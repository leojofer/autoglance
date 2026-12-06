"""What the embed script runs on a live page, and the site config that says where.

A Patch pins one op set of one finished analysis: the render plan compiled from
those ops (render/plan.py, the same steps render/apply.js runs on the snapshot)
plus an anchor for every captured node the plan touches. It never changes after
it's built; publishing another op set builds another patch."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import Field

from modal_app.render.plan import compile_plan
from modal_app.rewrite.validate import validate
from modal_app.schema import Model, NodeId, Op, OpId, PageTree

SiteId = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{2,39}$")]
PagePath = Annotated[str, Field(pattern=r"^/[^\s?#]{0,511}$")]
"""A URL path. `*` matches any run of characters, so `/blog/*` covers every post."""
Host = Annotated[str, Field(pattern=r"^[a-z0-9.-]{1,253}$")]

TAG = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
UNSAFE_TAGS = frozenset({
    "script", "style", "link", "meta", "base", "iframe", "frame", "frameset", "object", "embed", "form", "input",
    "textarea", "select", "template", "svg", "math",
})
"""Tags a patch may never create on a live page. Inserts only build text blocks."""
SAFE_HREF = re.compile(r"^(https?://|mailto:|tel:|/|#)", re.IGNORECASE)
MAX_STEPS = 200


class Anchor(Model):
    id: NodeId
    tag: str
    path: list[tuple[str, int]]
    """(tag, index among the parent's same-tag children) from <body> down; see anchors.py."""
    dom_id: str | None = None
    text_hash: str
    """FNV-1a of the node's whitespace-collapsed text; see anchors.py."""


class Patch(Model):
    job_id: str
    op_ids: list[OpId]
    """The ops this patch applies, in order. Each plan step carries its op id."""
    url: str
    """The page the analysis captured."""
    plan: dict[str, Any]
    """render/plan.py's steps, without `keep`: the embed script fills that in."""
    anchors: list[Anchor]


class PageRule(Model):
    path: PagePath
    patch: Patch


class Site(Model):
    site_id: SiteId
    hosts: list[Host]
    """The script applies patches only on these host names (and their www. twins)."""
    pages: list[PageRule] = []


class PatchError(ValueError):
    pass


def select_ops(ops: Sequence[Op], op_ids: Sequence[str] | None) -> list[Op]:
    """The kept ops in the analysis's order. None keeps them all."""
    if op_ids is None:
        return list(ops)
    known = {op.op_id for op in ops}
    unknown = [i for i in op_ids if i not in known]
    if unknown:
        raise PatchError(f"unknown op ids: {', '.join(unknown)}")
    keep = set(op_ids)
    return [op for op in ops if op.op_id in keep]


def build_patch(job_id: str, snapshot_html: str, tree: PageTree, ops: Sequence[Op]) -> Patch:
    """Compile `ops` for the live page. Raises PatchError if the ops don't
    validate together (a kept op may need one that was dropped) or the plan
    would put something unsafe on the page."""
    from modal_app.publish.anchors import anchors  # anchors.py imports Anchor from here

    if not ops:
        raise PatchError("no ops to publish")
    _, rejected = validate(ops, tree)
    if rejected:
        raise PatchError("; ".join(f"{r.op_id}: {r.reason} ({r.detail})" for r in rejected))
    plan = compile_plan(tree, ops)
    plan.pop("keep")
    steps = plan["steps"]
    if len(steps) != len(ops) or len(steps) > MAX_STEPS:
        raise PatchError(f"expected one step per op, got {len(steps)} for {len(ops)}")
    for step, op in zip(steps, ops, strict=True):
        step["op"] = op.op_id
        if step["k"] == "insert":
            _check_block(step["block"])

    created = {i for s in steps for i in _created(s)}
    needed = {i for s in steps for i in _refs(s)} - created
    found = anchors(snapshot_html, needed)
    missing = sorted(needed - found.keys())
    if missing:
        raise PatchError(f"nodes not in the snapshot: {', '.join(missing)}")
    return Patch(
        job_id=job_id,
        op_ids=[op.op_id for op in ops],
        url=tree.meta.final_url,
        plan=plan,
        anchors=[found[i] for i in sorted(found, key=lambda i: int(i[1:]))],
    )


def default_hosts(url: str) -> list[str]:
    host = (urlsplit(url).hostname or "").lower()
    return [host] if host else []


def _refs(step: dict[str, Any]) -> list[str]:
    """Node ids a step needs on the page. Mirrors `refs` in embed.js."""
    match step["k"]:
        case "move" | "clone":
            return [step["id"], step["after"]]
        case "insert":
            return [step["after"], *_likes(step["block"])]
        case _:
            return [step["id"]]


def _created(step: dict[str, Any]) -> list[str]:
    match step["k"]:
        case "clone":
            return list(step["ids"].values())
        case "insert":
            return _block_ids(step["block"])
        case _:
            return []


def _likes(block: dict[str, Any]) -> list[str]:
    return ([block["like"]] if block["like"] else []) + [i for c in block["children"] for i in _likes(c)]


def _block_ids(block: dict[str, Any]) -> list[str]:
    return [block["id"], *(i for c in block["children"] for i in _block_ids(c))]


def _check_block(block: dict[str, Any]) -> None:
    tag = block["tag"]
    if not TAG.match(tag) or tag in UNSAFE_TAGS:
        raise PatchError(f"an insert would create <{tag}>")
    href = block["href"]
    if href is not None and not SAFE_HREF.match(href):
        raise PatchError(f"an insert links to {href[:80]!r}")
    for c in block["children"]:
        _check_block(c)
