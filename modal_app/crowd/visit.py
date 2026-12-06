"""The visit loop. Visitors never run browsers: they step through viewport
tiles cut from the full-page screenshot, one LLM call per tile.

`visit_one` is a pure per-persona function, so on Modal it becomes
`visit.map(personas)` with the page and models bound.
"""

from __future__ import annotations

import io
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from modal_app.crowd.llm import CrowdLLM
from modal_app.schema import (
    Box,
    ClickAction,
    CrowdHero,
    CrowdVisit,
    Device,
    Fixation,
    LeaveAction,
    Node,
    PageTree,
    Persona,
    ScrollAction,
    VisitResult,
    VisitStep,
)

SKIP_ROLES = {"group", "nav", "list"}
"""Containers: their children carry the content."""


@dataclass(frozen=True)
class Tile:
    device: Device
    index: int
    box: Box
    """In that device's page px."""
    image: bytes
    """JPEG of exactly what is on screen."""


FixationsFor = Callable[[Tile], list[Fixation]]


@dataclass
class VisitPage:
    """The captured page as visitors see it. Tiles are cut lazily and cached."""

    tree: PageTree
    desktop: Image.Image
    mobile: Image.Image
    _tiles: dict[tuple[Device, int], Tile] = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, capture_dir: Path) -> VisitPage:
        tree = PageTree.model_validate_json((capture_dir / "tree.json").read_text())
        return cls(tree, Image.open(capture_dir / "full.jpg"), Image.open(capture_dir / "mobile.jpg"))

    def _image(self, device: Device) -> Image.Image:
        return self.mobile if device == "mobile" else self.desktop

    def tile_count(self, device: Device, viewport_h: float) -> int:
        return max(1, -(-self._image(device).height // int(viewport_h)))

    def tile(self, device: Device, index: int, viewport_h: float) -> Tile:
        key = (device, index)
        if key not in self._tiles:
            img = self._image(device)
            top = index * int(viewport_h)
            bottom = min(img.height, top + int(viewport_h))
            buf = io.BytesIO()
            img.crop((0, top, img.width, bottom)).convert("RGB").save(buf, "JPEG", quality=80)
            box = Box(x=0, y=top, w=img.width, h=bottom - top)
            self._tiles[key] = Tile(device, index, box, buf.getvalue())
        return self._tiles[key]

    def to_tree(self, device: Device, x: float, y: float) -> tuple[float, float]:
        """Page px of a device's screenshot → the tree's (desktop) page px."""
        if device == "desktop":
            return x, y
        return x * self.tree.page.w / self.mobile.width, y * self.tree.page.h / self.mobile.height

    def tree_slice(self, tile: Tile) -> list[Node]:
        """Content nodes intersecting the tile, in document order.

        The tree has desktop boxes only, so a mobile tile is mapped onto the
        desktop page by relative height. Good enough until capture records
        mobile boxes.
        """
        _, top = self.to_tree(tile.device, 0, tile.box.y)
        _, bottom = self.to_tree(tile.device, 0, tile.box.y + tile.box.h)
        out: list[Node] = []
        stack = [n for s in reversed(self.tree.sections) for n in reversed(s.children)]
        while stack:
            n = stack.pop()
            if n.box.y < bottom and n.box.y + n.box.h > top and n.role not in SKIP_ROLES:
                out.append(n)
            stack.extend(reversed(n.children))
        return out

    def ctas(self) -> set[str]:
        """Clicking one of these counts as converting."""
        if self.tree.meta.primary_cta_ids:
            return set(self.tree.meta.primary_cta_ids)
        stack = [n for s in self.tree.sections for n in s.children]
        ids = set()
        while stack:
            n = stack.pop()
            if n.role == "button":
                ids.add(n.id)
            stack.extend(n.children)
        return ids


def personalize(fixations: list[Fixation], persona: Persona, nodes: list[Node], page: VisitPage) -> list[Fixation]:
    """Cut the scanpath to this person's length; scale dwell by text vs image."""
    k = persona.knobs
    images = [n.box for n in nodes if n.role in ("image", "video", "logo")]

    def on_image(f: Fixation) -> bool:
        x, y = page.to_tree(persona.context.device, f.x, f.y)
        return any(b.x <= x <= b.x + b.w and b.y <= y <= b.y + b.h for b in images)

    return [
        f.model_copy(update={"duration_ms": round(f.duration_ms * (k.dwell_image if on_image(f) else k.dwell_text))})
        for f in fixations[: k.scanpath_len]
    ]


def visit_one(persona: Persona, page: VisitPage, llm: CrowdLLM, fixations_for: FixationsFor) -> VisitResult:
    device = persona.context.device
    vh = persona.context.viewport.h
    last = min(page.tile_count(device, vh), persona.knobs.step_budget)
    ctas = page.ctas()
    steps: list[VisitStep] = []
    fixations: list[Fixation] = []
    outcome = "left"
    for i in range(last):
        tile = page.tile(device, i, vh)
        nodes = page.tree_slice(tile)
        scanpath = personalize(fixations_for(tile), persona, nodes, page)
        fixations.extend(scanpath)
        step = llm.step(persona, tile.image, scanpath, nodes, steps).model_copy(update={"viewport": i})
        if isinstance(step.action, ClickAction) and step.action.node_id not in {n.id for n in nodes}:
            step = step.model_copy(update={"action": ScrollAction()})  # an id it made up
        steps.append(step)
        if isinstance(step.action, LeaveAction):
            outcome = "bounced" if i == 0 else "left"
            break
        if isinstance(step.action, ClickAction) and step.action.node_id in ctas:
            outcome = "converted"
            break
    return VisitResult(persona_id=persona.id, steps=steps, outcome=outcome, fixations=fixations)


def stub_fixations(tile: Tile) -> list[Fixation]:
    """Stand-in for the eye model: an F-shaped, top-heavy scanpath, seeded by tile."""
    rng = random.Random(f"{tile.device}:{tile.index}")
    b = tile.box
    out = []
    for j in range(12):
        row = min(0.95, 0.08 + j * 0.08 + rng.uniform(0, 0.05))
        reach = max(0.15, 0.9 - row) if j % 3 else 0.9
        out.append(
            Fixation(
                x=round(b.x + b.w * rng.uniform(0.05, reach), 1),
                y=round(b.y + b.h * row, 1),
                duration_ms=round(rng.uniform(150, 450)),
            )
        )
    return out


def hero_event(hero: Persona, page: VisitPage, fixations_for: FixationsFor) -> CrowdHero:
    tile = page.tile(hero.context.device, 0, hero.context.viewport.h)
    return CrowdHero(persona=hero, scanpath=personalize(fixations_for(tile), hero, page.tree_slice(tile), page))


def visit_event(i: int, persona: Persona, result: VisitResult) -> CrowdVisit:
    return CrowdVisit(i=i, avatar=persona.avatar, segment=persona.segment, fixations=result.fixations,
                      outcome=result.outcome)
