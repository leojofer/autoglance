"""Cold start and warm latency for the deployed eye models, driven from a CPU
function inside Modal so the laptop's uplink is not in the numbers (capture
also runs inside Modal in production).

    uv run --with modal --with pillow --with numpy modal run spikes/eyes/bench.py --mode warm
    uv run --with modal --with pillow --with numpy modal run spikes/eyes/bench.py --mode cold

warm: one container, 5 alternating runs of a desktop page and a mobile page.
crowd: one desktop tile, n=8 vs n=100 paths, 5 alternating runs each.
cold: alternates Eyes and EyesSnap, sleeping past the 10 s scaledown window
before each call so each one boots a new container (task ids show it).
Rows append to spikes/eyes/out/bench.jsonl.
"""

from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path

import modal

app = modal.App("autoglance-eyes-bench", image=modal.Image.debian_slim(python_version="3.11"))
HERE = Path(__file__).parent
SPIKE = "autoglance-eyes-spike"


def _summary(r: dict, t_send: float, wall: float) -> dict:
    return {
        "task": r["task"],
        "wall_s": round(wall, 3),
        "send_to_ready_s": round(r["ready_at"] - t_send, 3),
        "ready_to_req_s": round(r["req_at"] - r["ready_at"], 3),
        "load_s": round(r["load_s"], 2),
        "devices": r["devices"],
        "fix_ms": [round(t["fix_ms"], 1) for t in r["tiles"]],
        "scan_ms": [round(t["scan_ms"], 1) for t in r["tiles"]],
        "paths_ok": all(len(p) == 12 for t in r["tiles"] for p in t["paths"]),
    }


def _call(eyes, tiles: list[bytes], n: int = 8) -> dict:
    t_send = time.time()
    t0 = time.perf_counter()
    r = eyes.page.remote(tiles, n=n, max_len=12)
    return _summary(r, t_send, time.perf_counter() - t0)


@app.function(timeout=600)
def warm(pages: dict[str, list[bytes]]) -> list[dict]:
    eyes = modal.Cls.from_name(SPIKE, "Eyes")()
    eyes.page.remote(pages["desktop"][:1])  # boot; not reported
    rows = []
    for run in range(5):
        for vp, tiles in pages.items():
            rows.append({"kind": "warm", "vp": vp, "run": run, "tiles": len(tiles), **_call(eyes, tiles)})
    return rows


@app.function(timeout=600)
def crowd(tile: bytes) -> list[dict]:
    """One path per persona: n=100 on one desktop tile, against n=8."""
    eyes = modal.Cls.from_name(SPIKE, "Eyes")()
    eyes.page.remote([tile])  # boot; not reported
    return [{"kind": "crowd", "n": n, "run": run, **_call(eyes, [tile], n)} for run in range(5) for n in (8, 100)]


@app.function(timeout=3600)
def cold(tile: bytes, trials: int) -> list[dict]:
    clss = {name: modal.Cls.from_name(SPIKE, name)() for name in ("Eyes", "EyesSnap")}
    rows = []
    for trial in range(trials):
        for name, eyes in clss.items():
            time.sleep(45)
            row = {"kind": "cold", "cls": name, "trial": trial, **_call(eyes, [tile])}
            print(json.dumps(row), flush=True)
            rows.append(row)
    return rows


@app.local_entrypoint()
def main(mode: str = "warm", trials: int = 7):
    from PIL import Image

    sys.path.insert(0, str(HERE.resolve().parents[1]))
    from modal_app.eyes.model import DESKTOP, MOBILE, tile_page

    def png(t) -> bytes:
        buf = io.BytesIO()
        t.save(buf, "PNG")
        return buf.getvalue()

    def tiles(vp: str) -> list[bytes]:
        page = Image.open(HERE / f"pages/secondbrain-{vp}.png")
        return [png(t) for t in tile_page(page, DESKTOP if vp == "desktop" else MOBILE)]

    if mode == "warm":
        rows = warm.remote({vp: tiles(vp) for vp in ("desktop", "mobile")})
    elif mode == "crowd":
        rows = crowd.remote(tiles("desktop")[0])
    else:
        rows = cold.remote(tiles("desktop")[0], trials)
    with (HERE / "out/bench.jsonl").open("a") as f:
        for row in rows:
            print(json.dumps(row))
            f.write(json.dumps(row) + "\n")
