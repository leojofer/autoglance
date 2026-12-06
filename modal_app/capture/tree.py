"""Pure: raw collector output in, PageTree out. No browser, no I/O."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

from modal_app.capture.raw import RawNode
from modal_app.capture.roles import SectionFacts, find_price, node_role, section_role
from modal_app.capture.tokens import Palette, build_palette
from modal_app.schema import Box, LayoutBlock, Node, NodeRole, PageMeta, PageTree, Price, Section, Size

LANDMARK_TAGS = {"header", "footer", "nav", "section", "aside", "article"}
LANDMARK_ARIA = {"banner", "contentinfo", "navigation", "region", "complementary"}
CONTAINER_TAGS = {"main", "body"}
KEEP_EMPTY: set[NodeRole] = {"image", "video", "input", "logo"}

ICON_MAX = 24.0
"""Unlabelled images this small are decoration and stay out of the tree."""
TALL_GROUP_VIEWPORTS = 2.0
"""A group taller than this many viewports is split into its children."""
SECTION_GAP = 120.0
"""A vertical gap this large between siblings starts a new section."""
TINY_SECTION = 48.0

CTA_SKIP = re.compile(
    r"^(log ?in|sign ?in|menu|close|cart|search|accept|reject|decline|ok|got it|skip|"
    r"[×✕x]|cookie|manage|back|next|prev|previous|learn more)\b",
    re.I,
)


@dataclass(eq=False)
class _W:
    raw: RawNode
    role: NodeRole
    children: list[_W] = field(default_factory=list)

    @property
    def tag(self) -> str:
        return self.raw.tag

    @property
    def box(self) -> Box:
        return self.raw.box

    @property
    def is_bare_group(self) -> bool:
        return self.role == "group" and not self.raw.text

    @property
    def is_landmark(self) -> bool:
        return self.tag in LANDMARK_TAGS or (self.raw.aria_role or "") in LANDMARK_ARIA

    def walk(self) -> Iterator[_W]:
        yield self
        for c in self.children:
            yield from c.walk()


# ---- tree shaping ---------------------------------------------------------


def _link(raw: list[RawNode]) -> list[_W]:
    by_id: dict[str, _W] = {}
    roots: list[_W] = []
    for r in raw:
        w = _W(r, node_role(r))
        by_id[r.id] = w
        parent = by_id.get(r.parent) if r.parent else None
        (parent.children if parent else roots).append(w)
    return roots


def _prune(w: _W) -> list[_W]:
    """Drop empty nodes and collapse wrappers. Returns w's replacement."""
    w.children = [k for c in w.children for k in _prune(c)]
    if not w.raw.text and not w.children:
        labelled = bool(w.raw.attrs.keys() & {"alt", "aria-label"})
        icon = w.role == "image" and not labelled and max(w.box.w, w.box.h) <= ICON_MAX
        keep = (w.role in KEEP_EMPTY and not icon) or (w.role in ("button", "link") and labelled)
        return [w] if keep else []
    while w.is_bare_group and len(w.children) == 1:
        only = w.children[0]
        if not only.is_bare_group:
            return [w] if w.is_landmark or w.raw.style.background else [only]
        # Two bare wrappers: keep the outer (landmark tag, full-width band)
        # unless only the inner one is painted.
        if only.raw.style.background and not w.raw.style.background:
            w = only
        else:
            w.children = only.children
    return [w]


# ---- sectioning -----------------------------------------------------------


def _opens_section(w: _W) -> bool:
    """True when the first text inside w is an h1 or h2."""
    first = next((n for n in w.walk() if n.raw.text), None)
    return first is not None and first.tag in ("h1", "h2")


def _side_by_side(a: Box, b: Box) -> bool:
    x_overlap = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    y_overlap = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    return x_overlap <= 8 and y_overlap > 0.5 * min(a.h, b.h)


def _stacked(nodes: list[_W]) -> bool:
    """Sections stack vertically; side-by-side children are one section's content."""
    return not any(_side_by_side(a.box, b.box) for a, b in zip(nodes, nodes[1:]))


def _segment(nodes: list[_W], viewport_h: float) -> list[list[_W]]:
    out: list[list[_W]] = []
    run: list[_W] = []

    def flush() -> None:
        for n in run:
            starts = (
                not out
                or n is run[0]
                or _opens_section(n)
                or n.box.y - _bottom(out[-1]) >= SECTION_GAP
            )
            if starts:
                out.append([n])
            else:
                out[-1].append(n)
        run.clear()

    for n in nodes:
        splittable = (
            n.is_bare_group
            and len(n.children) >= 2
            and n.tag not in ("header", "footer", "nav")
            and _stacked(n.children)
        )
        contains_landmark = any(c.is_landmark for c in n.walk() if c is not n)
        if splittable and (
            n.tag in CONTAINER_TAGS
            or (contains_landmark and not n.is_landmark)
            or n.box.h > TALL_GROUP_VIEWPORTS * viewport_h
        ):
            flush()
            out.extend(_segment(n.children, viewport_h))
        elif n.is_landmark:
            flush()
            out.append([n])
        else:
            run.append(n)
    flush()
    return _merge_fragments(out)


def _bottom(seg: list[_W]) -> float:
    return max(n.box.y + n.box.h for n in seg)


def _top(seg: list[_W]) -> float:
    return min(n.box.y for n in seg)


def _merge_fragments(segs: list[list[_W]]) -> list[list[_W]]:
    """Fold slivers and layered pieces (a hero's background media under its
    copy) into the section before them. A leading top bar stays separate."""
    out: list[list[_W]] = []
    for seg in segs:
        tiny = _bottom(seg) - _top(seg) < TINY_SECTION
        layered = len(out) > 1 and _top(seg) < _bottom(out[-1]) - 8
        if out and (tiny or layered):
            out[-1].extend(seg)
        else:
            out.append(seg)
    if len(out) > 1 and _bottom(out[0]) - _top(out[0]) < TINY_SECTION:
        first = out.pop(0)
        out[0][:0] = first
    # A section that is only a heading introduces the one after it.
    merged: list[list[_W]] = []
    for seg in out:
        if merged and _heading_only(merged[-1]) and len(merged) > 1:
            merged[-1].extend(seg)
        else:
            merged.append(seg)
    return merged


def _heading_only(seg: list[_W]) -> bool:
    content = [n for w in seg for n in w.walk() if n.raw.text or n.role != "group"]
    return bool(content) and all(n.role == "heading" for n in content)


def _union(boxes: list[Box]) -> Box:
    x0 = min(b.x for b in boxes)
    y0 = min(b.y for b in boxes)
    x1 = max(b.x + b.w for b in boxes)
    y1 = max(b.y + b.h for b in boxes)
    return Box(x=x0, y=y0, w=x1 - x0, h=y1 - y0)


@dataclass
class _Seg:
    """One section before its role is known. `root` stands in for the DOM node
    whose id the section takes: the segment's only group, else its first node."""

    root: _W
    box: Box
    blocks: list[_W]


def _to_seg(nodes: list[_W]) -> _Seg:
    if len(nodes) == 1 and nodes[0].role == "group" and nodes[0].children:
        return _Seg(nodes[0], nodes[0].box, nodes[0].children)
    return _Seg(nodes[0], _union([n.box for n in nodes]), nodes)


def _facts(segs: list[_Seg]) -> list[SectionFacts]:
    def raw_facts(i: int, s: _Seg, hero_index: int) -> SectionFacts:
        all_nodes = [n for b in s.blocks for n in b.walk()]
        return SectionFacts(
            index=i,
            count=len(segs),
            root_tag=s.root.tag,
            root_aria=s.root.raw.aria_role or "",
            roles=dict(Counter(n.role for n in all_nodes)),
            tags=frozenset(n.tag for n in all_nodes) | {s.root.tag},
            heading_texts=tuple(n.raw.text for n in all_nodes if n.role == "heading" and n.raw.text),
            button_texts=tuple(n.raw.text for n in all_nodes if n.role == "button" and n.raw.text),
            texts=tuple(n.raw.text for n in all_nodes if n.raw.text),
            hero_index=hero_index,
            height=s.box.h,
        )

    facts = [raw_facts(i, s, -1) for i, s in enumerate(segs)]
    start = 1 if facts and section_role(facts[0]) == "header" else 0
    hero = next((f.index for f in facts[start:] if "h1" in f.tags), None)
    if hero is None:
        heads = [
            (n.raw.style.font_size, i)
            for i, s in enumerate(segs[start : start + 3], start)
            for b in s.blocks
            for n in b.walk()
            if n.role == "heading" or (n.raw.text and n.raw.style.font_size >= 28)
        ]
        hero = max(heads)[1] if heads else start
    return [raw_facts(i, s, hero) for i, s in enumerate(segs)]


# ---- meta -----------------------------------------------------------------


def _prices(nodes: list[_W]) -> list[Price]:
    out = []
    for n in nodes:
        if n.role == "price" and (p := find_price(n.raw.text)):
            out.append(Price(amount=p[0], currency=p[1], node_id=n.raw.id))
    return out


def _label(n: _W) -> str:
    return re.sub(r"\s+", " ", (n.raw.text or n.raw.attrs.get("aria-label", "") or _child_text(n))).strip().lower()


def _child_text(n: _W) -> str:
    return " ".join(c.raw.text for c in n.walk() if c.raw.text)


def _primary_ctas(nodes: list[_W], viewport: Size) -> list[str]:
    by_label: dict[str, list[_W]] = {}
    for n in nodes:
        if n.role != "button":
            continue
        label = _label(n)
        if 0 < len(label) <= 40 and not CTA_SKIP.match(label):
            by_label.setdefault(label, []).append(n)

    def score(n: _W) -> float:
        b = n.box
        return (
            3.0 * (b.y + b.h <= viewport.h)
            + 2.0 * (n.raw.style.background is not None)
            + 1.0 * (b.w * b.h >= 120 * 36)
            - 1.0 * (b.y < 100)
        )

    if not by_label:
        return []
    best = max(by_label.values(), key=lambda ns: max(map(score, ns)) + 1.5 * (len(ns) - 1))
    return [n.raw.id for n in best[:6]]


# ---- entry point ----------------------------------------------------------


def build_tree(raw: list[RawNode], meta: PageMeta, viewport: Size, page: Size) -> PageTree:
    roots = [k for r in _link(raw) for k in _prune(r)]
    segs = [_to_seg(s) for s in _segment(roots, viewport.h)] if roots else []
    kept = [n for s in segs for b in s.blocks for n in b.walk()]

    gaps = [
        b.box.y - (a.box.y + a.box.h)
        for parent in [s.blocks for s in segs] + [n.children for n in kept]
        for a, b in zip(parent, parent[1:])
    ]
    palette = build_palette((n.raw for n in kept), gaps)

    sections = [
        Section(
            id=s.root.raw.id,
            role=section_role(f),
            box=_round(s.box),
            children=[_node(b, palette) for b in s.blocks],
        )
        for s, f in zip(segs, _facts(segs), strict=True)
    ]
    return PageTree(
        meta=meta.model_copy(update={"prices": _prices(kept), "primary_cta_ids": _primary_ctas(kept, viewport)}),
        viewport=viewport,
        page=page,
        tokens=palette.tokens,
        sections=sections,
    )


def _round(b: Box) -> Box:
    return Box(x=round(b.x), y=round(b.y), w=round(b.w), h=round(b.h))


def _node(w: _W, palette: Palette) -> Node:
    return Node(
        id=w.raw.id,
        role=w.role,
        tag=w.tag,
        text=w.raw.text or None,
        attrs=w.raw.attrs,
        box=_round(w.box),
        style=palette.refs(w.raw),
        children=[_node(c, palette) for c in w.children],
    )


CONTAINER_ROLES = frozenset({"group", "nav"})


def layout_blocks(tree: PageTree) -> list[LayoutBlock]:
    """The skeleton's shapes: the outermost non-group node on every path.

    Groups and navs are containers, so the skeleton looks through them to the
    headings, images, buttons and links they hold. Empty groups draw nothing.
    """
    out: list[LayoutBlock] = []

    def visit(node: Node) -> None:
        if node.role not in CONTAINER_ROLES or (node.role == "nav" and not node.children):
            out.append(LayoutBlock(role=node.role, box=node.box))
            return
        for child in node.children:
            visit(child)

    for section in tree.sections:
        for block in section.children:
            visit(block)
    return out


LOGIN_WALL_MAX_OUTSIDE_TEXT = 600
"""A page with a password field and less text than this outside its form is a login wall."""


def is_login_wall(raw: list[RawNode]) -> bool:
    password = next((n for n in raw if n.tag == "input" and n.attrs.get("type", "").lower() == "password"), None)
    if password is None:
        return False
    parent = {n.id: n.parent for n in raw}
    tag = {n.id: n.tag for n in raw}
    chain, cur = [], password.id
    while cur is not None:
        chain.append(cur)
        cur = parent[cur]
    form = next((i for i in chain if tag[i] == "form"), chain[min(3, len(chain) - 1)])

    def inside(i: str | None) -> bool:
        while i is not None:
            if i == form:
                return True
            i = parent[i]
        return False

    return sum(len(n.text) for n in raw if not inside(n.id)) < LOGIN_WALL_MAX_OUTSIDE_TEXT
