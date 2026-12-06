"""Where does a tile's time go? Not a benchmark: profiler overhead included.

    uv run --with modal --with pillow --with numpy modal run spikes/eyes/stage_times.py
"""

import io
from pathlib import Path

import modal

from modal_app.eyes.app import UMSI_WEIGHTS, image

app = modal.App("autoglance-eyes-profile", image=image)


@app.function(gpu="L4", timeout=900)
def profile(tile_png: bytes) -> str:
    import tensorflow as tf

    for gpu in tf.config.list_physical_devices("GPU"):
        tf.config.experimental.set_memory_growth(gpu, True)
    import time

    import numpy as np
    import torch
    from PIL import Image
    from torch.profiler import ProfilerActivity, profile as tprof

    from modal_app.eyes import deepgaze, umsi

    tile = Image.open(io.BytesIO(tile_png)).convert("RGB")
    lines = []

    model = umsi.build(UMSI_WEIGHTS)
    x, _ = umsi.letterbox(tile)
    fn = tf.function(lambda t: model(t, training=False)[0])
    for name, call in [("eager", lambda: model(x[None], training=False)[0].numpy()),
                       ("tf.function", lambda: fn(tf.constant(x[None])).numpy()),
                       ("predict_on_batch", lambda: model.predict_on_batch(x[None])[0])]:
        call(); call()
        ts = []
        for _ in range(10):
            t0 = time.perf_counter(); call(); ts.append((time.perf_counter() - t0) * 1e3)
        lines.append(f"umsi {name}: median {np.median(ts):.1f} ms, range {min(ts):.1f}-{max(ts):.1f}")

    s = deepgaze.DeepGazeSampler("cuda")
    s.scanpaths(tile, 8, 2, 0)
    with tprof(activities=[ProfilerActivity.CPU, ProfilerActivity.CUDA]) as p:
        s.scanpaths(tile, 8, 12, 0)
        torch.cuda.synchronize()
    lines.append(p.key_averages().table(sort_by="cuda_time_total", row_limit=18))
    lines.append(p.key_averages().table(sort_by="cpu_time_total", row_limit=12))
    return "\n".join(lines)


@app.local_entrypoint()
def main():
    from PIL import Image

    buf = io.BytesIO()
    Image.open(Path(__file__).parent / "pages/secondbrain-desktop.png").convert("RGB").crop((0, 0, 1440, 900)).save(buf, "PNG")
    print(profile.remote(buf.getvalue()))
