"""The models the pipeline depends on, chosen from env when a container starts.

Unset env means a deterministic stand-in, and every event it produces is
marked `simulated`. Real models plug in by env alone:

- eyes:    EYES_CLS = "<app>:<Cls>", e.g. "autoglance-eyes-spike:EyesSnap" (modal_app/eyes/app.py)
- crowd and rewrite: ANTHROPIC_API_KEY (the `autoglance-llm` Secret) for Claude
  (modal_app/claude.py); else CROWD_LLM_BASE_URL / REWRITE_LLM_BASE_URL for an
  OpenAI-compatible endpoint
"""

from __future__ import annotations

import base64
import functools
import io
import os
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

from PIL import Image

from modal_app.claude import ClaudeClient
from modal_app.crowd.llm import ClaudeCrowdLLM, CrowdLLM, FakeCrowdLLM, OpenAICompatCrowdLLM
from modal_app.crowd.sample import DESKTOP, MOBILE
from modal_app.crowd.visit import FixationsFor, Tile, VisitPage, stub_fixations
from modal_app.rewrite.llm import ClaudeRewriteLLM, FakeRewriteLLM, OpenAICompatRewriteLLM, RewriteLLM
from modal_app.schema import Device, Fixation, Persona

PATHS_PER_TILE = 8
"""Scanpaths sampled per tile; each visitor follows one, picked by their seed."""
MAX_STEPS = 12
"""The largest step budget sample.knobs gives anyone; no visitor sees a tile past it."""
WARM_EVERY_S = 4
WARM_CONTAINERS = 2
"""One per device: `look` calls desktop and mobile in parallel."""
MAX_PATH_LEN = 12
"""The longest scanpath_len sample.knobs gives anyone."""


@dataclass(frozen=True)
class Gaze:
    """What the eye model predicts for one tile, in page px."""

    scanpaths: list[list[Fixation]]
    """Ordered fixations, several samples."""
    density: list[Fixation]
    """Attention mass as weighted points; `duration_ms` carries the weight."""


class EyeModel(Protocol):
    simulated: bool

    def warm(self) -> Callable[[], None]:
        """Start getting ready for `look`; returns a stop function. Called at job
        start, so a cold model loads while the page is still being captured."""
        ...

    def look(self, tiles: Sequence[Tile], n: int) -> list[Gaze]:
        """One Gaze per tile, n scanpaths each. Batched: one call per page, not per visitor."""
        ...


class StubEyes:
    """An F-shaped, top-heavy scanpath per tile. Not a gaze model."""

    simulated = True

    def warm(self) -> Callable[[], None]:
        return lambda: None

    def look(self, tiles: Sequence[Tile], n: int) -> list[Gaze]:
        out = []
        for tile in tiles:
            paths = [stub_fixations(tile, k) for k in range(n)]
            out.append(Gaze(paths, [f for p in paths for f in p]))
        return out


class ModalEyes:
    """The UEyes stack on Modal (modal_app/eyes/app.py): UMSI++ density and
    DeepGaze scanpaths. One `page` call per device, both devices in parallel."""

    simulated = False

    def __init__(self, ref: str):
        import modal

        app_name, cls_name = ref.split(":")
        self._cls = modal.Cls.from_name(app_name, cls_name)
        self._busy = threading.Event()

    def warm(self) -> Callable[[], None]:
        """Keep one container per device up for the whole job. The eye app
        scales down after 10 s idle, and capture and render each take longer
        than that, so one wake-up call isn't enough: ping with an empty page
        every WARM_EVERY_S until stopped, pausing while a real `look` runs."""
        stop = threading.Event()
        eyes = self._cls()

        def ping() -> None:
            while not stop.is_set():
                if not self._busy.is_set():
                    try:
                        eyes.page.remote([], 1, 1)
                    except Exception as e:  # warming is best effort; `look` reports real failures
                        print(f"eyes warm-up failed: {type(e).__name__}: {e}")
                stop.wait(WARM_EVERY_S)

        for _ in range(WARM_CONTAINERS):
            threading.Thread(target=ping, daemon=True).start()
        return stop.set

    def look(self, tiles: Sequence[Tile], n: int) -> list[Gaze]:
        self._busy.set()
        try:
            return self._look(tiles, n)
        finally:
            self._busy.clear()

    def _look(self, tiles: Sequence[Tile], n: int) -> list[Gaze]:
        groups: dict[Device, list[int]] = {}
        for i, tile in enumerate(tiles):
            groups.setdefault(tile.device, []).append(i)
        eyes = self._cls()

        def call(indices: list[int]) -> list[dict]:
            return eyes.page.remote([full_viewport(tiles[i]) for i in indices], n, MAX_PATH_LEN)["tiles"]

        out: list[Gaze | None] = [None] * len(tiles)
        with ThreadPoolExecutor(len(groups) or 1) as pool:
            for indices, results in zip(groups.values(), pool.map(call, groups.values())):
                for i, result in zip(indices, results):
                    out[i] = gaze_from_eyes(result, tiles[i])
        return out  # type: ignore[return-value]


VIEWPORT_H = {"desktop": DESKTOP.h, "mobile": MOBILE.h}


def full_viewport(tile: Tile) -> bytes:
    """The eye model takes whole viewports; the page's last tile is shorter, so
    pad it with white below. `gaze_from_eyes` drops what lands in the padding."""
    height = VIEWPORT_H[tile.device]
    if tile.box.h >= height:
        return tile.image
    img = Image.open(io.BytesIO(tile.image)).convert("RGB")
    canvas = Image.new("RGB", (img.width, int(height)), "white")
    canvas.paste(img, (0, 0))
    buf = io.BytesIO()
    canvas.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def gaze_from_eyes(result: dict, tile: Tile) -> Gaze:
    """One tile of `Eyes.page`'s answer → page px. Its grid is uint8 cells of
    `cell_px` tile px (modal_app/eyes/model.encode_grid); each cell becomes a
    point at its centre weighted by its share. Anything below the tile's real
    height looked at padding and is dropped."""
    g = result["grid"]
    cells = base64.b64decode(g["cells_b64"])
    cell, scale = g["cell_px"], g["max_share"] / 255
    b = tile.box
    density = []
    for r in range(g["rows"]):
        for c in range(g["cols"]):
            v = cells[r * g["cols"] + c]
            x, y = min((c + 0.5) * cell, b.w), (r + 0.5) * cell
            if v and y <= b.h:
                density.append(Fixation(x=b.x + x, y=b.y + y, duration_ms=v * scale))
    paths = [
        [Fixation(x=round(b.x + x, 1), y=round(b.y + y, 1), duration_ms=round(d)) for x, y, d in path if y <= b.h]
        for path in result["paths"]
    ]
    return Gaze(paths, density)


def tile_key(device: Device, index: int) -> str:
    return f"{device}:{index}"


@dataclass(frozen=True)
class Seen:
    """The eye model's pass over one page: every tile a visitor can reach."""

    gaze: dict[str, Gaze]
    """tile_key → Gaze."""

    def path(self, seed: int, device: Device) -> dict[str, list[Fixation]]:
        """One scanpath per tile of `device`, the same sample index on every tile."""
        return {
            key: g.scanpaths[seed % len(g.scanpaths)]
            for key, g in self.gaze.items()
            if key.startswith(f"{device}:") and g.scanpaths
        }

    def for_persona(self, persona: Persona) -> dict[str, list[Fixation]]:
        return self.path(persona.seed, persona.context.device)

    def density(self, device: Device) -> list[Fixation]:
        return [f for key, g in self.gaze.items() if key.startswith(f"{device}:") for f in g.density]


def look(page: VisitPage, eyes: EyeModel, n: int = PATHS_PER_TILE) -> Seen:
    tiles = [
        page.tile(device, i, vh)
        for device, vh in (("desktop", page.tree.viewport.h), ("mobile", MOBILE.h))
        for i in range(min(MAX_STEPS, page.tile_count(device, vh)))
    ]
    return Seen({tile_key(t.device, t.index): g for t, g in zip(tiles, eyes.look(tiles, n))})


def from_table(table: dict[str, list[Fixation]]) -> FixationsFor:
    return lambda tile: table[tile_key(tile.device, tile.index)]


def eye_model() -> EyeModel:
    ref = os.environ.get("EYES_CLS")
    return ModalEyes(ref) if ref else StubEyes()


@functools.cache
def claude() -> ClaudeClient | None:
    """One per process, so its concurrency cap covers the crowd and the rewrite."""
    return ClaudeClient.from_env()


def crowd_llm() -> CrowdLLM:
    if c := claude():
        return ClaudeCrowdLLM(c)
    return OpenAICompatCrowdLLM() if os.environ.get("CROWD_LLM_BASE_URL") else FakeCrowdLLM()


def rewrite_llm() -> RewriteLLM:
    if c := claude():
        return ClaudeRewriteLLM(c)
    return OpenAICompatRewriteLLM() if os.environ.get("REWRITE_LLM_BASE_URL") else FakeRewriteLLM()
