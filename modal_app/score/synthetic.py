"""A seeded stand-in crowd, for tests and frontend fixtures until stage 4 exists.

Not a model of people: just enough structure (segments, patience, a CTA that
must be on screen to be clicked) for aggregation and scoring to have real work.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from modal_app.schema import Fixation, PageTree
from modal_app.score.tree import nodes
from modal_app.score.visits import Step, Visit


@dataclass(frozen=True)
class Segment:
    name: str
    weight: float
    propensity: float
    patience: float
    """Mean number of extra viewports scrolled."""
    avatars: tuple[str, ...]
    reasons: tuple[str, ...]


SEGMENTS = (
    Segment("ready-to-buy repeat customer", 0.15, 0.45, 4.0, ("🧑‍💼", "👩‍💻"),
            ("Already know this, just wanted the link",)),
    Segment("price comparer", 0.30, 0.18, 3.0, ("🧐", "🤓"),
            ("Couldn't find what it costs", "Want to compare first")),
    Segment("skeptical first-timer", 0.35, 0.10, 2.0, ("🤨", "😐"),
            ("Not sure this is for me", "Too much text, no proof")),
    Segment("browsing from an ad", 0.20, 0.05, 0.8, ("🙂", "😴"),
            ("Not what the ad promised", "Just browsing")),
)

SALIENCE = {"heading": 3.0, "button": 3.0, "price": 3.0, "image": 2.0, "video": 2.0,
            "logo": 1.5, "testimonial": 1.5, "paragraph": 1.0, "list_item": 1.0}


@dataclass(frozen=True)
class Persona:
    id: str
    segment: Segment
    avatar: str
    device: str
    seed: int


def personas(n: int = 100, seed: int = 0) -> list[Persona]:
    """Stratified: every segment gets its share, so small ones are always present."""
    rng = np.random.default_rng(seed)
    counts = [round(s.weight * n) for s in SEGMENTS]
    counts[-1] = n - sum(counts[:-1])
    out = []
    for seg, k in zip(SEGMENTS, counts):
        for _ in range(k):
            i = len(out)
            out.append(Persona(
                id=f"p{i:03d}",
                segment=seg,
                avatar=seg.avatars[i % len(seg.avatars)],
                device="mobile" if rng.random() < 0.4 else "desktop",
                seed=int(rng.integers(2**31)),
            ))
    return out


def visit(tree: PageTree, p: Persona, quality: float = 1.0) -> Visit:
    """One pass. Draws happen in a fixed order, so the same persona on a better
    page (quality > 1) makes the same choices wherever the page doesn't matter."""
    rng = np.random.default_rng(p.seed)
    u_depth, u_conv, u_bounce, u_reason = rng.random(4)
    vh = tree.viewport.h
    last = max(0, int(tree.page.h // vh))
    depth = min(last, int(-np.log(1 - u_depth) * p.segment.patience * quality))

    ctas = [n for n in nodes(tree) if n.id in set(tree.meta.primary_cta_ids)]
    reach = (depth + 1) * vh
    seen = [c for c in ctas if c.box.y + c.box.h / 2 <= reach]
    converted = bool(seen) and u_conv < min(0.95, p.segment.propensity * quality)
    bounced = not converted and depth == 0 and u_bounce < 0.6 / quality

    steps = [Step("scroll") for _ in range(depth)]
    if converted:
        steps.append(Step("click", node_id=seen[0].id))
    else:
        reasons = p.segment.reasons
        steps.append(Step("leave", reason=reasons[int(u_reason * len(reasons))]))

    return Visit(
        persona_id=p.id,
        segment=p.segment.name,
        device=p.device,
        fixations=_fixations(tree, depth, rng),
        steps=steps,
        deepest_viewport=depth,
        outcome="converted" if converted else "bounced" if bounced else "left",
    )


def _fixations(tree: PageTree, depth: int, rng: np.random.Generator) -> list[Fixation]:
    vh = tree.viewport.h
    all_nodes = [n for n in nodes(tree) if n.role in SALIENCE and n.box.w * n.box.h > 0]
    out: list[Fixation] = []
    for k in range(depth + 1):
        band = [n for n in all_nodes if k * vh <= n.box.y + n.box.h / 2 < (k + 1) * vh]
        if not band:
            continue
        w = np.array([SALIENCE[n.role] for n in band])
        # Attention decays down the page: the first viewport gets the most looks.
        count = max(2, int(rng.poisson(6 if k == 0 else 3)))
        for j in rng.choice(len(band), size=count, p=w / w.sum()):
            b = band[j].box
            # Left-biased within a block: people read from the start of a line.
            x = b.x + b.w * min(1.0, rng.beta(1.5, 3.0))
            y = b.y + b.h * rng.random()
            out.append(Fixation(x=x, y=y, duration_ms=float(rng.lognormal(5.4, 0.45))))
    return out
