"""Stage 8: metrics, paired before/after deltas with bootstrap intervals, calibration."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from modal_app.schema import Deltas, Interval, Intervals, Metrics, PageTree, Results
from modal_app.score.visits import Visit

RESAMPLES = 2000

# Industry priors for a landing page's conversion rate. Rough medians, quoted
# from memory of the public reports below; check the current editions before
# leaning on them, and replace them with fits from real outcomes (D1 `outcomes`).
PRIORS = {
    # Unbounce Conversion Benchmark Report (2024): ~6.6% median across industries.
    "default": 0.066,
    # Sitewide store sessions convert far below ecommerce landing pages; ~2.5–3%
    # is the commonly quoted figure (Shopify and Littledata store benchmarks).
    "ecommerce": 0.028,
    # Unbounce 2024, SaaS: ~3–4% median.
    "saas": 0.038,
    # Unbounce 2024, education: ~5–6% median.
    "education": 0.056,
    # Free lead magnets (guides, checklists) convert above the all-industry median.
    "lead_gen": 0.08,
}


@dataclass(frozen=True)
class Calibration:
    """logit(calibrated) = w·logit(raw) + (1 − w)·logit(prior).

    w is how far we trust the simulation over the prior; refit it (and the
    priors) from real outcomes later.
    """

    sim_weight: float = 0.5
    priors: dict[str, float] = field(default_factory=lambda: dict(PRIORS))
    eps: float = 1e-3


CALIBRATION = Calibration()


def calibrate(raw_rate, prior: float, cal: Calibration = CALIBRATION):
    """Shrink a simulated rate toward the category prior on the logit scale.

    Works on floats and numpy arrays alike, and is monotone in raw_rate, so it
    never flips the sign of a before/after difference.
    """
    raw = np.clip(raw_rate, cal.eps, 1 - cal.eps)
    z = cal.sim_weight * _logit(raw) + (1 - cal.sim_weight) * _logit(prior)
    out = 1 / (1 + np.exp(-z))
    return float(out) if np.ndim(out) == 0 else out


def prior_for(category: str | None, cal: Calibration = CALIBRATION) -> float:
    return cal.priors.get(category or "default", cal.priors["default"])


def page_price(tree: PageTree, price: float | None = None) -> float | None:
    """A provided price wins; otherwise the page's lowest listed price."""
    if price is not None:
        return price
    return min((p.amount for p in tree.meta.prices), default=None)


@dataclass(frozen=True)
class Outcomes:
    """One crowd's outcomes as 0/1 arrays, ordered by persona id."""

    converted: np.ndarray
    bounced: np.ndarray

    @staticmethod
    def of(visits: list[Visit]) -> Outcomes:
        vs = sorted(visits, key=lambda v: v.persona_id)
        return Outcomes(
            np.array([v.outcome == "converted" for v in vs], dtype=float),
            np.array([v.outcome == "bounced" for v in vs], dtype=float),
        )


def metrics(visits: list[Visit], price: float | None, prior: float) -> Metrics:
    o = Outcomes.of(visits)
    conv = calibrate(o.converted.mean(), prior)
    return Metrics(
        conversion_rate=round(conv, 4),
        revenue_per_visitor=None if price is None else round(conv * price, 2),
        bounce_rate=round(float(o.bounced.mean()), 4),
    )


def score(
    before: list[Visit],
    after: list[Visit],
    *,
    op_ids: list[str],
    price_before: float | None,
    price_after: float | None,
    category: str | None = None,
    seed: int = 0,
) -> Results:
    """Paired comparison: the same personas and seeds visited both pages."""
    if sorted(v.persona_id for v in before) != sorted(v.persona_id for v in after):
        raise ValueError("before and after must be the same crowd")
    prior = prior_for(category)
    b, a = Outcomes.of(before), Outcomes.of(after)

    # Resample personas, keeping each persona's before and after together.
    idx = np.random.default_rng(seed).integers(0, len(b.converted), (RESAMPLES, len(b.converted)))
    conv_b = calibrate(b.converted[idx].mean(axis=1), prior)
    conv_a = calibrate(a.converted[idx].mean(axis=1), prior)
    d_conv = conv_a - conv_b
    d_bounce = a.bounced[idx].mean(axis=1) - b.bounced[idx].mean(axis=1)

    m_b = metrics(before, price_before, prior)
    m_a = metrics(after, price_after, prior)
    has_rev = price_before is not None and price_after is not None
    d_rev = conv_a * price_after - conv_b * price_before if has_rev else None

    return Results(
        op_ids=op_ids,
        before=m_b,
        after=m_a,
        delta=Deltas(
            conversion_rate=round(m_a.conversion_rate - m_b.conversion_rate, 4),
            revenue_per_visitor=(
                round(m_a.revenue_per_visitor - m_b.revenue_per_visitor, 2) if has_rev else None
            ),
            bounce_rate=round(m_a.bounce_rate - m_b.bounce_rate, 4),
        ),
        ci=Intervals(
            conversion_rate=_ci(d_conv, 4),
            revenue_per_visitor=_ci(d_rev, 2) if has_rev else None,
            bounce_rate=_ci(d_bounce, 4),
        ),
    )


def _ci(samples: np.ndarray, digits: int) -> Interval:
    lo, hi = np.percentile(samples, [2.5, 97.5])
    return Interval(lo=round(float(lo), digits), hi=round(float(hi), digits))


def _logit(p):
    return np.log(p) - np.log1p(-p)


