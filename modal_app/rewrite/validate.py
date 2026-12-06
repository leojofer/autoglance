"""Reject ops that would break the page or leave its brand.

Every rejection names a machine-readable reason, so the rewrite call can be
re-prompted once with exactly what went wrong."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from modal_app.rewrite.index import INTERACTIVE, TreeIndex
from modal_app.rewrite.sources import SOURCES
from modal_app.schema import (
    Clone,
    Insert,
    InsertBlock,
    Move,
    Op,
    PageTree,
    RejectReason,
    Rejection,
    Remove,
    ReplaceText,
    Restyle,
    StyleRefs,
)

SHORT_TEXT_ROLES = frozenset({"heading", "button", "link"})
"""Roles whose text may grow at most MAX_GROWTH times."""
MAX_GROWTH = 3
MIN_BASE_LEN = 10
"""So a two-letter label can still become a short word."""
NON_TEXT_ROLES = frozenset({"image", "video", "input", "form", "logo", "nav", "list", "group"})
TEXT_BLOCK_ROLES = frozenset({"heading", "paragraph", "list_item", "button", "link", "price"})
TOKEN_PREFIX = {"color": "c", "background": "c", "typography": "t", "radius": "r"}


class _Reject(Exception):
    def __init__(self, reason: RejectReason, detail: str):
        self.reason: RejectReason = reason
        self.detail = detail


def validate(
    ops: Sequence[Op], tree: PageTree, *, require_source: bool = False
) -> tuple[list[Op], list[Rejection]]:
    """Return the ops that may be applied, in their given order, and why the
    others may not. A subset of the valid ops is itself valid.

    A cited source must be in the catalogue and back the op's kind. With
    `require_source`, as the rewrite asks, an op that cites nothing is
    rejected too; rendering doesn't care where a change came from."""
    idx = TreeIndex(tree)
    rejected: dict[int, Rejection] = {}

    def reject(i: int, reason: RejectReason, detail: str) -> None:
        rejected.setdefault(i, Rejection(op_id=ops[i].op_id, reason=reason, detail=detail))

    seen: set[str] = set()
    for i, op in enumerate(ops):
        if op.op_id in seen:
            reject(i, "duplicate_op_id", f"{op.op_id} is used by an earlier op")
            continue
        seen.add(op.op_id)
        try:
            _check_source(op, require_source)
            _check(op, idx)
        except _Reject as r:
            reject(i, r.reason, r.detail)

    # Removals, in order. The last primary CTA can't go.
    removed: set[str] = set()
    ctas = set(tree.meta.primary_cta_ids)
    for i, op in enumerate(ops):
        if i in rejected or not isinstance(op, Remove):
            continue
        gone = {n.id for n in idx.subtree(op.id)} | {op.id}
        if ctas and ctas <= removed | gone:
            reject(i, "removes_primary_cta", f"removing {op.id} would leave the page without a primary CTA")
            continue
        removed |= gone

    # Nothing may touch what is removed, and one node gets one op of each kind.
    claimed: dict[tuple[str, str], str] = {}
    for i, op in enumerate(ops):
        if i in rejected:
            continue
        if not isinstance(op, Remove):
            hit = next((r for r in _refs(op) if r in removed), None)
            if hit:
                reject(i, "removed_id", f"{hit} is removed by another op")
                continue
        target = getattr(op, "id", None)
        if isinstance(op, (ReplaceText, Restyle, Move, Remove)) and target:
            key = (target, "remove" if isinstance(op, Remove) else op.op)
            if key in claimed:
                reject(i, "conflict", f"{claimed[key]} already does {op.op} on {target}")
                continue
            claimed[key] = op.op_id

    valid = [op for i, op in enumerate(ops) if i not in rejected]
    return valid, [rejected[i] for i in sorted(rejected)]


def _refs(op: Op) -> Iterator[str]:
    for field in ("id", "after_id"):
        if (v := getattr(op, field, None)) is not None:
            yield v
    if isinstance(op, Insert):
        yield from (b.like for b in _blocks(op.block) if b.like)


def _blocks(b: InsertBlock) -> Iterator[InsertBlock]:
    yield b
    for c in b.children:
        yield from _blocks(c)


# ---- single-op checks -----------------------------------------------------


def _check_source(op: Op, required: bool) -> None:
    if op.source_id is None:
        if required:
            raise _Reject("missing_source", "cite the source_id of the study that backs this change")
        return
    entry = SOURCES.get(op.source_id)
    if entry is None:
        raise _Reject("unknown_source", f"{op.source_id} is not one of the listed sources")
    if op.op not in entry.backs:
        raise _Reject("unfit_source", f"{op.source_id} backs {', '.join(sorted(entry.backs))}, not {op.op}")


def _check(op: Op, idx: TreeIndex) -> None:
    for ref in _refs(op):
        if not idx.known(ref):
            raise _Reject("unknown_id", f"{ref} is not on the page")
    match op:
        case ReplaceText():
            _node(op.id, idx)
            _check_text(op.id, op.text, idx)
        case Restyle():
            _node(op.id, idx)
            if op.token_refs == StyleRefs():
                raise _Reject("empty_restyle", "restyle sets no token")
            _check_tokens(op.token_refs, idx)
        case Move():
            if idx.is_section_only(op.id) or idx.is_section_only(op.after_id):
                if not (idx.is_section_only(op.id) and op.after_id in idx.sections):
                    raise _Reject("unknown_id", "a section moves only after another section; target a block otherwise")
                if op.id == op.after_id:
                    raise _Reject("inside_itself", f"{op.id} can't go after itself")
                return
            _check_placement(op.id, op.after_id, idx)
        case Clone():
            _node(op.id, idx)
            _node(op.after_id, idx)
            _check_placement(op.id, op.after_id, idx)
            if op.overrides.text is not None:
                _check_text(op.id, op.overrides.text, idx)
            _check_tokens(op.overrides.style, idx)
        case Insert():
            _node(op.after_id, idx)
            _check_block(op.block, idx)
            if _interactive_above(op.after_id, idx) and any(b.role in INTERACTIVE for b in _blocks(op.block)):
                raise _Reject("interactive_nesting", f"{op.after_id} sits inside a button or link")
        case Remove():
            pass


def _node(id: str, idx: TreeIndex) -> None:
    if id not in idx.nodes:
        raise _Reject("unknown_id", f"{id} is a section; target one of its blocks")


def _check_text(id: str, text: str, idx: TreeIndex) -> None:
    node = idx.nodes[id]
    if node.children or node.role in NON_TEXT_ROLES:
        raise _Reject("not_text_leaf", f"{id} ({node.role}) has no text of its own to replace")
    if not text.strip():
        raise _Reject("empty_text", f"new text for {id} is empty")
    base = max(len(node.text or ""), MIN_BASE_LEN)
    if node.role in SHORT_TEXT_ROLES and len(text) > MAX_GROWTH * base:
        raise _Reject("text_too_long", f"{id} ({node.role}) may grow to {MAX_GROWTH * base} characters, got {len(text)}")


def _check_tokens(refs: StyleRefs, idx: TreeIndex) -> None:
    t = idx.tree.tokens
    palette = {x.id for x in [*t.colors, *t.typography, *t.radii]}
    for field, token in refs.model_dump().items():
        if token is not None and (token not in palette or not token.startswith(TOKEN_PREFIX[field])):
            raise _Reject("off_palette", f"{field}={token} is not one of the page's {field} tokens")


def _interactive_above(id: str, idx: TreeIndex) -> bool:
    return any(a.role in INTERACTIVE for a in idx.ancestors(id))


def _check_placement(id: str, after_id: str, idx: TreeIndex) -> None:
    if after_id in {n.id for n in idx.subtree(id)}:
        raise _Reject("inside_itself", f"{after_id} is inside {id}")
    if _interactive_above(after_id, idx) and any(n.role in INTERACTIVE for n in idx.subtree(id)):
        raise _Reject("interactive_nesting", f"{after_id} sits inside a button or link")


def _check_block(b: InsertBlock, idx: TreeIndex) -> None:
    if b.role not in idx.roles():
        raise _Reject("unknown_role", f"the page has no {b.role}; build only from roles it uses")
    if b.like is not None and b.like not in idx.nodes:
        raise _Reject("unknown_id", f"{b.like} is a section; borrow the look of a block")
    if b.like is not None and idx.nodes[b.like].role != b.role:
        raise _Reject("unknown_role", f"{b.like} is a {idx.nodes[b.like].role}, not a {b.role}")
    if b.href is not None and b.href not in idx.hrefs():
        raise _Reject("unknown_href", f"{b.href} is not a link on the page")
    if b.role in TEXT_BLOCK_ROLES:
        if b.children:
            # Also what keeps a link from nesting inside a new button.
            raise _Reject("not_text_leaf", f"a new {b.role} holds text, not blocks")
        if not (b.text or "").strip():
            raise _Reject("empty_text", f"a new {b.role} needs text")
    elif not b.children and not (b.text or "").strip():
        raise _Reject("empty_text", f"a new {b.role} needs text or children")
    _check_tokens(b.style, idx)
    for c in b.children:
        _check_block(c, idx)
