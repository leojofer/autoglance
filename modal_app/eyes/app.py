"""Modal spike: UMSI++ fixation maps and DeepGaze III scanpaths on one L4.

    modal deploy -m modal_app.eyes.app
    uv run --with modal --with pillow --with numpy python spikes/eyes/run.py

`Eyes` loads both models on container start. `EyesSnap` is the same class with
CPU+GPU memory snapshots on, so cold starts can be compared.
"""

from __future__ import annotations

import io
import os
import time

import modal

from modal_app.eyes.model import Fixation

# Last commit before deepgaze_pytorch/__init__ started importing CLIP and DINOv2.
DEEPGAZE_SHA = "874f12e1ee519860f49860638cf7f6375956d45a"
UMSI_WEIGHTS = "/weights/model_weights/saliency_models/UMSI++/umsi++.hdf5"


def _cache_deepgaze() -> None:
    from deepgaze_pytorch import DeepGazeIII

    DeepGazeIII(pretrained=True)


image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "wget", "unzip")
    .pip_install("torch==2.2.2", "torchvision==0.17.2", "numpy<2", "scipy", "pillow", "h5py", "boltons")
    .pip_install("tensorflow[and-cuda]==2.15.1")
    .pip_install(f"git+https://github.com/matthias-k/DeepGaze.git@{DEEPGAZE_SHA}")
    .run_commands(
        "mkdir -p /weights && cd /weights"
        " && wget -q https://userinterfaces.aalto.fi/ueyeschi23/model_weights.zip"
        " && unzip -q model_weights.zip 'model_weights/saliency_models/*' && rm model_weights.zip"
        " && wget -q https://github.com/matthias-k/DeepGaze/releases/download/v1.0.0/centerbias_mit1003.npy",
    )
    .run_function(_cache_deepgaze)
    .env({"TF_CPP_MIN_LOG_LEVEL": "2"})
    .add_local_python_source("modal_app")
)

app = modal.App("autoglance-eyes-spike", image=image)


def _png(tile: bytes):
    from PIL import Image

    return Image.open(io.BytesIO(tile)).convert("RGB")


def _quarter(density):
    from PIL import Image
    import numpy as np

    h, w = density.shape
    small = np.asarray(Image.fromarray(density).resize((w // 4, h // 4), Image.BOX), dtype=np.float32)
    return small / small.sum()


class _Eyes:
    """Implements EyeModel (structurally) on one GPU."""

    def _load(self) -> None:
        t0 = time.perf_counter()
        import tensorflow as tf

        for gpu in tf.config.list_physical_devices("GPU"):
            tf.config.experimental.set_memory_growth(gpu, True)
        import torch

        from modal_app.eyes import deepgaze, umsi

        model = umsi.build(UMSI_WEIGHTS)
        # A traced graph runs in 14 ms on an L4; eager calls take 127 ms.
        self.umsi = tf.function(lambda x: model(x, training=False)[0])
        self.deepgaze = deepgaze.DeepGazeSampler("cuda")
        self.devices = {
            "tf_gpus": len(tf.config.list_physical_devices("GPU")),
            "torch_cuda": torch.cuda.is_available(),
        }
        # One throwaway pass each, so graph tracing and cuDNN autotune are
        # paid here and not on the first request.
        from PIL import Image

        blank = Image.new("RGB", (1440, 900), "white")
        self.fixations(blank)
        self.scanpaths(blank, 2, 2)
        self.load_s = time.perf_counter() - t0

    def fixations(self, tile):
        import numpy as np

        from modal_app.eyes import umsi

        x, box = umsi.letterbox(tile)
        heat = self.umsi(x[None])
        return umsi.unletterbox(np.asarray(heat)[0, :, :, 0], box, tile.size)

    def scanpaths(self, tile, n, max_len, seed=0):
        return self.deepgaze.scanpaths(tile, n, max_len, seed)

    def _page(self, tiles: list[bytes], n: int, max_len: int) -> dict:
        """Run both models on every tile. Times are per tile, in ms, measured
        with a CUDA sync so they include the GPU work."""
        import torch

        from modal_app.eyes.model import encode_grid

        req_at = time.time()
        out = []
        for i, raw in enumerate(tiles):
            tile = _png(raw)
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            density = self.fixations(tile)
            t1 = time.perf_counter()
            paths = self.scanpaths(tile, n, max_len, seed=i)
            torch.cuda.synchronize()
            t2 = time.perf_counter()
            out.append(
                {
                    # Quarter resolution is plenty for overlays and keeps a
                    # desktop tile's payload at 160 kB instead of 2.6 MB.
                    "density": _quarter(density).astype("float16").tobytes(),
                    "shape": _quarter(density).shape,
                    "grid": encode_grid(density),
                    "paths": [[(f.x, f.y, f.dur_ms) for f in p] for p in paths],
                    "fix_ms": (t1 - t0) * 1e3,
                    "scan_ms": (t2 - t1) * 1e3,
                }
            )
        return {
            "tiles": out,
            "load_s": self.load_s,
            "devices": self.devices,
            "task": os.environ.get("MODAL_TASK_ID"),
            "ready_at": self.ready_at,
            "req_at": req_at,
        }


@app.cls(gpu="L4", scaledown_window=10, timeout=600)
class Eyes(_Eyes):
    @modal.enter()
    def load(self):
        self._load()
        self.ready_at = time.time()

    @modal.method()
    def page(self, tiles: list[bytes], n: int = 8, max_len: int = 12) -> dict:
        return self._page(tiles, n, max_len)


@app.cls(
    gpu="L4",
    scaledown_window=10,
    timeout=600,
    enable_memory_snapshot=True,
    experimental_options={"enable_gpu_snapshot": True},
)
class EyesSnap(_Eyes):
    @modal.enter(snap=True)
    def load(self):
        self._load()

    @modal.enter(snap=False)
    def ready(self):
        self.ready_at = time.time()

    @modal.method()
    def page(self, tiles: list[bytes], n: int = 8, max_len: int = 12) -> dict:
        return self._page(tiles, n, max_len)


__all__ = ["Eyes", "EyesSnap", "Fixation"]
