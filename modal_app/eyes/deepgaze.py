"""Scanpath sampling with DeepGaze III, the model behind UEyes' "DeepGaze++".

UEyes' DeepGaze++ (scanpath_models/DeepGaze++/predict.py) loads the upstream
DeepGaze III checkpoint trained on MIT1003 natural images; it ships no
UI-trained weights. Its "++" is inference-time: a centre start, a masked image
for inhibition of return, and argmax picks, which yield one deterministic path
per image. We need n different paths per tile, so this samples from the
model's own conditional density instead, the way DeepGaze III is meant to be
used.

The DenseNet-201 features do not depend on the fixation history, so they run
once per tile; each step re-runs only the small per-component readout heads for
all n paths as one batch. DeepGaze's Finalizer builds each density on a grid
4x coarser than the image and upsamples it with nearest-neighbour, so we sample
a cell of that grid (weighted by how many pixels it covers) and then a pixel
inside it: the same distribution, at 1/16 of the cost.

Evaluation only: the DeepGaze repo has no licence, so no commercial grant.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image

from modal_app.eyes.model import Fixation

CENTERBIAS = "/weights/centerbias_mit1003.npy"
HISTORY = 4  # DeepGaze III conditions on the last four fixations
# Tiles are shrunk so their long side is at most this many pixels before the
# model sees them. DeepGaze III was trained on MIT1003 (about 1024 px wide) and
# DeepGaze++ fed UEyes screenshots at 1/2.5 (about 400 px wide); 768 sits
# between the two and cuts a desktop tile's cost by 3.5x.
LONG_SIDE = 768


def log_centerbias(template: np.ndarray, h: int, w: int) -> np.ndarray:
    from scipy.ndimage import zoom
    from scipy.special import logsumexp

    cb = zoom(template, (h / template.shape[0], w / template.shape[1]), order=0, mode="nearest")
    return (cb - logsumexp(cb)).astype(np.float32)


class DeepGazeSampler:
    def __init__(self, device: str):
        from deepgaze_pytorch import DeepGazeIII

        self.device = device
        self.model = DeepGazeIII(pretrained=True).to(device).eval()
        self.template = np.load(CENTERBIAS)

    def scanpaths(self, tile: Image.Image, n: int, max_len: int, seed: int) -> list[list[Fixation]]:
        import torch
        import torch.nn.functional as F

        m = self.model
        dev = self.device
        g = torch.Generator(device=dev).manual_seed(seed)
        rng = np.random.default_rng(seed)

        scale = min(1.0, LONG_SIDE / max(tile.size))
        small = tile.convert("RGB").resize((round(tile.width * scale), round(tile.height * scale)), Image.BILINEAR)
        img = np.asarray(small)
        h, w = img.shape[:2]
        with torch.inference_mode():
            x = torch.tensor(img.transpose(2, 0, 1)[None], dtype=torch.float32, device=dev)
            cb = torch.tensor(log_centerbias(self.template, h, w), device=dev)[None, None]
            cb = F.interpolate(cb, scale_factor=1 / m.finalizers[0].saliency_map_factor, recompute_scale_factor=False)[:, 0]
            sh, sw = cb.shape[-2:]
            rows, row0 = cells(h, sh, dev)
            cols, col0 = cells(w, sw, dev)
            log_area = (rows[:, None] * cols[None, :]).log()

            feats = m.features(F.interpolate(x, scale_factor=1 / m.downsample, recompute_scale_factor=False))
            rh, rw = math.ceil(h / m.downsample / m.readout_factor), math.ceil(w / m.downsample / m.readout_factor)
            feats = torch.cat([F.interpolate(f, [rh, rw]) for f in feats], dim=1)
            saliency = [net(feats).expand(n, -1, -1, -1) for net in m.saliency_networks]

            # Pixel coordinates that F.interpolate(mode="nearest") would pick when
            # shrinking a full-resolution history encoding to the readout grid.
            gx = torch.floor(torch.arange(rw, device=dev) * (w / rw))
            gy = torch.floor(torch.arange(rh, device=dev) * (h / rh))
            GY, GX = torch.meshgrid(gy, gx, indexing="ij")

            # Every path starts from a centre fixation, as in DeepGaze III's and
            # UEyes' protocols; it is history, not a returned fixation.
            xs = torch.full((n, 1), w / 2, device=dev)
            ys = torch.full((n, 1), h / 2, device=dev)
            for _ in range(max_len):
                hx = torch.full((n, HISTORY), float("nan"), device=dev)
                hy = hx.clone()
                k = min(HISTORY, xs.shape[1])
                hx[:, :k] = xs[:, -k:].flip(1)  # index 0 is the latest fixation
                hy[:, :k] = ys[:, -k:].flip(1)

                dx = GX[None, None] - hx[:, :, None, None]
                dy = GY[None, None] - hy[:, :, None, None]
                enc = torch.cat((dx, dy, torch.sqrt(dx**2 + dy**2)), dim=1)

                comps = []
                for sal, scan, select, fin in zip(
                    saliency, m.scanpath_networks, m.fixation_selection_networks, m.finalizers
                ):
                    out = F.interpolate(select((sal, scan(enc))), size=[sh, sw])
                    out = fin.gauss(out)[:, 0] + fin.center_bias_weight * cb + log_area
                    comps.append(out - out.logsumexp(dim=(1, 2), keepdim=True))
                logd = torch.stack(comps, 1).logsumexp(1) - math.log(len(comps))

                idx = torch.multinomial(torch.softmax(logd.reshape(n, -1), dim=1), 1, generator=g)[:, 0]
                cy, cx = idx // sw, idx % sw
                u = torch.rand((2, n), generator=g, device=dev)
                nx = col0[cx] + torch.floor(u[0] * cols[cx]) + 0.5
                ny = row0[cy] + torch.floor(u[1] * rows[cy]) + 0.5
                xs = torch.cat((xs, nx[:, None]), 1)
                ys = torch.cat((ys, ny[:, None]), 1)

        xs, ys = xs[:, 1:].cpu().numpy() / scale, ys[:, 1:].cpu().numpy() / scale
        durs = sample_durations(rng, xs.shape)
        return [
            [Fixation(float(px), float(py), float(d)) for px, py, d in zip(xs[i], ys[i], durs[i])]
            for i in range(n)
        ]


def cells(full: int, small: int, device: str):
    """Nearest-neighbour upsampling from `small` to `full` maps pixel i to cell
    floor(i * small / full). Returns each cell's pixel count and first pixel."""
    import torch

    owner = torch.floor(torch.arange(full, device=device) * (small / full)).long()
    count = torch.bincount(owner, minlength=small).float()
    first = torch.cumsum(count, 0) - count
    return count, first


def sample_durations(rng: np.random.Generator, shape: tuple[int, ...]) -> np.ndarray:
    """DeepGaze III predicts where, not how long. Durations are drawn from a
    log-normal with a 230 ms median, the typical fixation on web pages, clipped
    to 80..1200 ms. This is a placeholder, not a model output."""
    return np.clip(rng.lognormal(math.log(230), 0.45, size=shape), 80, 1200).round()
