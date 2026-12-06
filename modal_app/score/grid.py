"""Fixations → a coarse attention grid over the whole page."""

from __future__ import annotations

import math

import numpy as np

from modal_app.schema import Fixation, FixationGrid, Size

COLS = 12
MAX_ROWS = 96
SIGMA_PX = 45.0
"""About 1.5° of visual angle at desktop viewing distance."""


def fixation_grid(fixations: list[Fixation], page: Size) -> FixationGrid:
    """Gaussian splat of each fixation, weighted by its duration, normalised to 1."""
    cell = page.w / COLS
    rows = max(1, min(MAX_ROWS, math.ceil(page.h / cell)))
    cw, ch = page.w / COLS, page.h / rows
    cx = (np.arange(COLS) + 0.5) * cw
    cy = (np.arange(rows) + 0.5) * ch
    w = np.zeros((rows, COLS))
    if fixations:
        xs = np.array([f.x for f in fixations])
        ys = np.array([f.y for f in fixations])
        ds = np.array([f.duration_ms for f in fixations])
        # A sigma below half a cell would alias, so never splat narrower than that.
        kx = _kernel(cx, xs, max(SIGMA_PX, cw / 2))
        ky = _kernel(cy, ys, max(SIGMA_PX, ch / 2))
        w = (ky * ds[:, None]).T @ kx
    total = w.sum()
    w = w / total if total > 0 else np.full_like(w, 1 / w.size)
    return FixationGrid(cols=COLS, rows=rows, page=page, weights=_round(w.ravel()))


def _kernel(centres: np.ndarray, points: np.ndarray, sigma: float) -> np.ndarray:
    """One row per point; each row sums to 1 so edge fixations keep full weight."""
    k = np.exp(-0.5 * ((centres[None, :] - points[:, None]) / sigma) ** 2)
    s = k.sum(axis=1, keepdims=True)
    return np.where(s > 0, k / np.where(s > 0, s, 1), 1 / len(centres))


def _round(w: np.ndarray) -> list[float]:
    """Five decimals keeps the JSON a few KB; tiny cells become exact zeros."""
    return [0 if v < 5e-6 else round(float(v), 5) for v in w]
