"""The eye-model contract: what any gaze model gives the rest of autoglance.

A tile is one viewport-sized screenshot (desktop 1440x900, mobile 390x844).
`fixations` returns a density grid over the tile: float32, shape (rows, cols),
non-negative, summing to 1. `scanpaths` returns n ordered fixation sequences in
tile pixel coordinates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np
from PIL import Image

DESKTOP = (1440, 900)
MOBILE = (390, 844)


@dataclass(frozen=True)
class Fixation:
    x: float
    y: float
    dur_ms: float


class EyeModel(Protocol):
    def fixations(self, tile: Image.Image) -> np.ndarray: ...

    def scanpaths(self, tile: Image.Image, n: int, max_len: int) -> list[list[Fixation]]: ...


def tile_page(page: Image.Image, viewport: tuple[int, int]) -> list[Image.Image]:
    """Cut a full-page screenshot (already at CSS px, DPR 1) into viewport tiles.

    The last tile is bottom-aligned so every tile is a full viewport, the way a
    visitor sees the page after scrolling to the end.
    """
    w, h = viewport
    page = page.convert("RGB")
    if page.width != w:
        page = page.resize((w, round(page.height * w / page.width)), Image.LANCZOS)
    if page.height <= h:
        canvas = Image.new("RGB", (w, h), "white")
        canvas.paste(page, (0, 0))
        return [canvas]
    tops = list(range(0, page.height - h, h)) + [page.height - h]
    return [page.crop((0, top, w, top + h)) for top in tops]


CELL_PX = 32  # about 1 degree of visual angle at desktop and phone viewing distances


def downsample_grid(density: np.ndarray, cell_px: int = CELL_PX) -> np.ndarray:
    """Sum-pool a density map to cells of `cell_px` CSS px (edge cells may be
    partial). Returns shares of attention that sum to 1."""
    h, w = density.shape
    cols, rows = -(-w // cell_px), -(-h // cell_px)
    small = np.asarray(
        Image.fromarray(density.astype(np.float32)).resize((cols, rows), Image.BOX),
        dtype=np.float32,
    )
    return small / small.sum()


def encode_grid(density: np.ndarray, cell_px: int = CELL_PX) -> dict:
    """Wire form of one tile's fixation grid for `attention.map`: uint8 cells,
    row-major, base64, scaled so the hottest cell is 255. `max_share` turns a
    cell back into a share of the tile's attention: share = v / 255 * max_share.
    """
    import base64

    grid = downsample_grid(density, cell_px)
    q = np.round(grid / grid.max() * 255).astype(np.uint8)
    return {
        "cell_px": cell_px,
        "cols": q.shape[1],
        "rows": q.shape[0],
        "max_share": round(float(grid.max()), 6),
        "cells_b64": base64.b64encode(q.tobytes()).decode(),
    }
