"""Cluster computed styles into DesignTokens and map nodes onto them."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from modal_app.capture.raw import RawNode
from modal_app.schema import (
    ColorToken,
    DesignTokens,
    RadiusToken,
    StyleRefs,
    TypographyToken,
)

COLOR_MERGE_DISTANCE = 12.0
"""Euclidean RGB distance under which two colors count as the same token."""

_RGBA = re.compile(r"rgba\((\d+),(\d+),(\d+),([\d.]+)\)")

Rgba = tuple[int, int, int, int]
Typo = tuple[str, float, int, float]


def parse_rgba(s: str) -> Rgba:
    m = _RGBA.fullmatch(s.replace(" ", ""))
    if not m:
        raise ValueError(f"not an rgba() color: {s!r}")
    r, g, b, a = m.groups()
    return int(r), int(g), int(b), round(float(a) * 255)


def to_hex(c: Rgba) -> str:
    r, g, b, a = c
    return f"#{r:02x}{g:02x}{b:02x}" + ("" if a == 255 else f"{a:02x}")


def typography(n: RawNode) -> Typo:
    family = n.style.font_family.split(",")[0].strip().strip("\"'")
    size = round(n.style.font_size * 2) / 2
    lh = n.style.line_height
    line_height = round(size * 1.2, 1) if not lh.endswith("px") else round(float(lh[:-2]), 1)
    return family, size, n.style.font_weight, line_height


def radius(n: RawNode) -> int:
    r = n.style.radius.split(" ")[0]
    if r.endswith("%"):
        return round(min(n.box.w, n.box.h) * float(r[:-1]) / 100)
    return round(float(r[:-2])) if r.endswith("px") else 0


@dataclass(frozen=True)
class Palette:
    tokens: DesignTokens
    color_ids: dict[Rgba, str]
    typo_ids: dict[Typo, str]
    radius_ids: dict[int, str]

    def refs(self, n: RawNode) -> StyleRefs:
        texty = bool(n.text)
        r = radius(n)
        return StyleRefs(
            color=self.color_ids[parse_rgba(n.style.color)] if texty and n.style.color else None,
            background=self.color_ids[parse_rgba(n.style.background)] if n.style.background else None,
            typography=self.typo_ids[typography(n)] if texty else None,
            radius=self.radius_ids[r] if r > 0 else None,
        )


def _cluster_colors(uses: Counter[Rgba]) -> tuple[list[ColorToken], dict[Rgba, str]]:
    reps: list[tuple[Rgba, int]] = []  # representative color, total uses
    members: list[list[Rgba]] = []
    for color, count in uses.most_common():
        for i, (rep, total) in enumerate(reps):
            if rep[3] == color[3] and math.dist(rep[:3], color[:3]) <= COLOR_MERGE_DISTANCE:
                reps[i] = (rep, total + count)
                members[i].append(color)
                break
        else:
            reps.append((color, count))
            members.append([color])
    order = sorted(range(len(reps)), key=lambda i: -reps[i][1])
    tokens, ids = [], {}
    for k, i in enumerate(order):
        tid = f"c{k}"
        tokens.append(ColorToken(id=tid, value=to_hex(reps[i][0]), uses=reps[i][1]))
        ids.update({c: tid for c in members[i]})
    return tokens, ids


def build_palette(nodes: Iterable[RawNode], sibling_gaps: Iterable[float]) -> Palette:
    colors: Counter[Rgba] = Counter()
    typos: Counter[Typo] = Counter()
    radii: Counter[int] = Counter()
    for n in nodes:
        if n.text:
            if n.style.color:
                colors[parse_rgba(n.style.color)] += 1
            typos[typography(n)] += 1
        if n.style.background:
            colors[parse_rgba(n.style.background)] += 1
        if (r := radius(n)) > 0:
            radii[r] += 1

    color_tokens, color_ids = _cluster_colors(colors)
    typo_ids = {t: f"t{k}" for k, (t, _) in enumerate(typos.most_common())}
    radius_ids = {r: f"r{k}" for k, (r, _) in enumerate(radii.most_common())}
    spacing = sorted({4 * round(g / 4) for g in sibling_gaps if 4 <= g <= 400})
    return Palette(
        tokens=DesignTokens(
            colors=color_tokens,
            typography=[
                TypographyToken(id=typo_ids[t], family=t[0], size=t[1], weight=t[2], line_height=t[3], uses=c)
                for t, c in typos.most_common()
            ],
            radii=[RadiusToken(id=radius_ids[r], value=r, uses=c) for r, c in radii.most_common()],
            spacing=[float(s) for s in spacing],
        ),
        color_ids=color_ids,
        typo_ids=typo_ids,
        radius_ids=radius_ids,
    )
