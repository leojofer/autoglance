"""Run the deployed eye models on real pages and draw overlays.

    uv run --with modal --with pillow --with numpy python spikes/eyes/run.py

Writes spikes/eyes/out/<page>-<viewport>.jpg (all tiles stacked) and
out/results.json (grids, scanpaths, per-tile timings).
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import modal
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from modal_app.eyes.model import DESKTOP, MOBILE, tile_page  # noqa: E402

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
OUT = HERE / "out"
PAGES = {
    ("demo", "desktop"): ROOT / "web/public/fixtures/demo/full.webp",
    ("secondbrain", "desktop"): HERE / "pages/secondbrain-desktop.png",
    ("secondbrain", "mobile"): HERE / "pages/secondbrain-mobile.png",
    ("basecamp", "desktop"): HERE / "pages/basecamp-desktop.png",
    ("basecamp", "mobile"): HERE / "pages/basecamp-mobile.png",
}
PATH_COLORS = [(230, 30, 60), (20, 110, 230)]


def heat_rgba(density: np.ndarray) -> Image.Image:
    """Transparent-to-red-to-yellow ramp; alpha follows density."""
    d = density / density.max()
    r = np.clip(d * 3, 0, 1)
    g = np.clip(d * 3 - 1.2, 0, 1)
    b = np.zeros_like(d)
    a = np.clip(d * 1.6, 0, 0.75)
    rgba = (np.stack([r, g, b, a], -1) * 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def overlay(tile: Image.Image, density: np.ndarray, paths: list) -> Image.Image:
    base = tile.convert("RGBA")
    dim = Image.new("RGBA", base.size, (0, 0, 0, 70))
    heat = heat_rgba(density).resize(base.size, Image.BILINEAR)  # density arrives at 1/4 res
    img = Image.alpha_composite(Image.alpha_composite(base, dim), heat)
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=13)
    for path, color in zip(paths, PATH_COLORS):
        pts = [(x, y) for x, y, _ in path]
        draw.line(pts, fill=color + (200,), width=2)
        for i, (x, y, dur) in enumerate(path, 1):
            r = 6 + dur / 60
            draw.ellipse((x - r, y - r, x + r, y + r), fill=color + (210,), outline=(255, 255, 255, 255))
            draw.text((x, y), str(i), fill="white", anchor="mm", font=font)
    return img.convert("RGB")


def node_shares(tree: dict, density: np.ndarray, paths: list, viewport: tuple[int, int]) -> list[dict]:
    """For each leaf node in the page tree on the first viewport: its share of
    the heat map, its share of the viewport's area, and how many sampled
    fixations (all paths) land in it. lift = heat share / area share."""
    scale = density.shape[1] / viewport[0]
    vw, vh = viewport
    fixes = [(x, y) for p in paths for x, y, _ in p]
    rows = []

    def walk(n):
        if n.get("children"):
            for c in n["children"]:
                walk(c)
            return
        b = n["box"]
        if b["y"] >= vh or b["w"] * b["h"] == 0:
            return
        x0, y0 = int(b["x"] * scale), int(b["y"] * scale)
        x1, y1 = max(x0 + 1, int((b["x"] + b["w"]) * scale)), max(y0 + 1, int(min(b["y"] + b["h"], vh) * scale))
        heat = float(density[y0:y1, x0:x1].sum())
        area = b["w"] * (min(b["y"] + b["h"], vh) - b["y"]) / (vw * vh)
        hits = sum(b["x"] <= x < b["x"] + b["w"] and b["y"] <= y < b["y"] + b["h"] for x, y in fixes)
        rows.append({"id": n["id"], "role": n["role"], "text": (n.get("text") or "")[:40],
                     "heat": round(heat, 3), "area": round(area, 3), "lift": round(heat / area, 1),
                     "fixations": hits})

    for sec in tree["sections"]:
        walk(sec)
    return sorted(rows, key=lambda r: -r["heat"])


def png(tile: Image.Image) -> bytes:
    buf = io.BytesIO()
    tile.save(buf, "PNG")
    return buf.getvalue()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    eyes = modal.Cls.from_name("autoglance-eyes-spike", "Eyes")()
    results = {}
    for (name, vp), src in PAGES.items():
        tiles = tile_page(Image.open(src), DESKTOP if vp == "desktop" else MOBILE)
        res = eyes.page.remote([png(t) for t in tiles], n=8, max_len=12)
        frames = []
        for i, (tile, r) in enumerate(zip(tiles, res["tiles"])):
            density = np.frombuffer(r["density"], np.float16).reshape(r["shape"]).astype(np.float32)
            frames.append(overlay(tile, density, r["paths"][:2]))
            if name == "demo" and i == 0:
                tree = json.loads((src.parent / "tree.json").read_text())
                shares = node_shares(tree, density, r["paths"], DESKTOP)
                (OUT / "demo-node-shares.json").write_text(json.dumps(shares, indent=1))
                for row in shares[:12]:
                    print("  ", row)
        sheet = Image.new("RGB", (frames[0].width, sum(f.height for f in frames) + 6 * (len(frames) - 1)), "white")
        y = 0
        for f in frames:
            sheet.paste(f, (0, y))
            y += f.height + 6
        sheet.save(OUT / f"{name}-{vp}.jpg", quality=82)
        results[f"{name}-{vp}"] = {
            "tiles": len(tiles),
            "devices": res["devices"],
            "fix_ms": [round(r["fix_ms"], 1) for r in res["tiles"]],
            "scan_ms": [round(r["scan_ms"], 1) for r in res["tiles"]],
            "grids": [r["grid"] for r in res["tiles"]],
            "paths": [r["paths"] for r in res["tiles"]],
        }
        print(name, vp, len(tiles), "tiles", results[f"{name}-{vp}"]["fix_ms"][:3], results[f"{name}-{vp}"]["scan_ms"][:3])
    (OUT / "results.json").write_text(json.dumps(results))


if __name__ == "__main__":
    main()
