"""Stage 5: one crowd's visits → merged attention grid, compact fixations, friction."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from modal_app.schema import Fixation, FixationGrid, Friction, PageTree
from modal_app.score.grid import fixation_grid
from modal_app.score.tree import node_by_id, sections_in_band, viewports_down
from modal_app.score.visits import Visit

COMPACT_MAX = 10
"""Fixations kept per visitor for the 10×10 grid: a few hundred bytes."""
TOP_FRICTION = 6
MIN_SHARE = 0.05
SEGMENT_GAP = 0.10
"""A segment must leave this much more often than the crowd to be called out."""

# How much each kind of friction tends to cost, relative to its share of visitors.
IMPACT = {
    "cta_unseen": 1.0,
    "depth_dropoff": 0.9,
    "cta_ignored": 0.8,
    "price_unseen": 0.7,
    "segment_dropoff": 0.6,
}


@dataclass(frozen=True)
class Aggregate:
    grid: FixationGrid
    compact: list[list[Fixation]]
    friction: list[Friction]


def aggregate(visits: list[Visit], tree: PageTree) -> Aggregate:
    grid = fixation_grid([f for v in visits for f in v.fixations], tree.page)
    return Aggregate(grid, [compact(v.fixations) for v in visits], friction(visits, tree))


def compact(fixations: list[Fixation]) -> list[Fixation]:
    """The longest fixations, in scanpath order, rounded to whole px and ms."""
    keep = sorted(range(len(fixations)), key=lambda i: -fixations[i].duration_ms)[:COMPACT_MAX]
    return [
        Fixation(x=round(f.x), y=round(f.y), duration_ms=round(f.duration_ms))
        for f in (fixations[i] for i in sorted(keep))
    ]


def friction(visits: list[Visit], tree: PageTree) -> list[Friction]:
    if not visits:
        return []
    found = [
        *_cta(visits, tree),
        *_depth(visits, tree),
        *_price(visits, tree),
        *_segments(visits, tree),
    ]
    found = [f for f in found if f.share_of_visitors >= MIN_SHARE]
    found.sort(key=lambda f: -f.share_of_visitors * IMPACT[f.kind])
    return [f.model_copy(update={"id": f"f{i + 1}"}) for i, f in enumerate(found[:TOP_FRICTION])]


def _item(kind, node_ids, share, summary) -> Friction:
    return Friction(id="f0", kind=kind, node_ids=node_ids, share_of_visitors=round(share, 4), summary=summary)


def _pct(share: float) -> str:
    return f"{round(share * 100)}%"


def _cta(visits: list[Visit], tree: PageTree) -> list[Friction]:
    by_id = node_by_id(tree)
    ctas = sorted((by_id[i] for i in tree.meta.primary_cta_ids if i in by_id), key=lambda n: n.box.y)
    if not ctas:
        return []
    vh, n = tree.viewport.h, len(visits)
    top = ctas[0]
    ids = {c.id for c in ctas}
    saw = [v for v in visits if v.reach_y(vh) >= top.box.y + top.box.h / 2]
    unseen = n - len(saw)
    ignored = [v for v in saw if not v.clicked(ids) and v.outcome != "converted"]
    out = [
        _item(
            "cta_unseen",
            [top.id],
            unseen / n,
            f"{_pct(unseen / n)} of visitors never saw {top.id} (CTA); "
            f"it sits {viewports_down(top.box.y, tree):.1f} viewports down.",
        )
    ]
    if saw:
        out.append(
            _item(
                "cta_ignored",
                [c.id for c in ctas],
                len(ignored) / n,
                f"{_pct(len(ignored) / len(saw))} of those who saw the CTA "
                f"({top.text or top.id}) didn't click it.",
            )
        )
    return out


def _depth(visits: list[Visit], tree: PageTree) -> list[Friction]:
    """The viewport where the most visitors gave up, pinned to its sections."""
    quits = Counter(v.deepest_viewport for v in visits if v.outcome != "converted")
    if not quits:
        return []
    depth, count = quits.most_common(1)[0]
    vh = tree.viewport.h
    sections = sections_in_band(tree, depth * vh, (depth + 1) * vh)[:3]
    reason = _top_reason([v for v in visits if v.deepest_viewport == depth])
    where = "the first viewport" if depth == 0 else f"viewport {depth + 1}"
    return [
        _item(
            "depth_dropoff",
            [s.id for s in sections],
            count / len(visits),
            f"{_pct(count / len(visits))} of visitors left at {where}" + reason,
        )
    ]


def _price(visits: list[Visit], tree: PageTree) -> list[Friction]:
    if not tree.meta.prices:
        return []
    by_id = node_by_id(tree)
    placed = [(by_id[p.node_id].box.y, p) for p in tree.meta.prices if p.node_id in by_id]
    if not placed:
        return []
    y, price = min(placed, key=lambda t: t[0])
    unseen = sum(v.reach_y(tree.viewport.h) < y for v in visits) / len(visits)
    return [
        _item(
            "price_unseen",
            [price.node_id],
            unseen,
            f"{_pct(unseen)} of visitors never saw a price; the first is "
            f"{viewports_down(y, tree):.1f} viewports down.",
        )
    ]


def _segments(visits: list[Visit], tree: PageTree) -> list[Friction]:
    n = len(visits)
    crowd_rate = sum(v.outcome != "converted" for v in visits) / n
    out = []
    for seg in sorted({v.segment for v in visits}):
        members = [v for v in visits if v.segment == seg]
        lost = [v for v in members if v.outcome != "converted"]
        rate = len(lost) / len(members)
        if rate - crowd_rate < SEGMENT_GAP:
            continue
        depth = Counter(v.deepest_viewport for v in lost).most_common(1)[0][0]
        vh = tree.viewport.h
        sections = sections_in_band(tree, depth * vh, (depth + 1) * vh)[:3]
        out.append(
            _item(
                "segment_dropoff",
                [s.id for s in sections],
                len(lost) / n,
                f"{_pct(rate)} of “{seg}” left without converting, vs {_pct(crowd_rate)} overall"
                + _top_reason(lost),
            )
        )
    return out


def _top_reason(visits: list[Visit]) -> str:
    reasons = Counter(r for v in visits if (r := v.leave_reason()))
    if not reasons:
        return "."
    return f"; most said: “{reasons.most_common(1)[0][0]}”."
