"""Check that sampling on DeepGaze's coarse grid matches the full-resolution
density it replaces, for one step of one history on a real tile.

    uv run --with modal --with pillow --with numpy modal run spikes/eyes/check_sampler.py
"""

import io
from pathlib import Path

import modal

from modal_app.eyes.app import image

app = modal.App("autoglance-eyes-check", image=image)


@app.function(gpu="L4", timeout=600)
def check(tile_png: bytes) -> dict:
    import math

    import torch
    import torch.nn.functional as F
    from PIL import Image

    from modal_app.eyes.deepgaze import DeepGazeSampler, cells, log_centerbias

    s = DeepGazeSampler("cuda")
    m = s.model
    tile = Image.open(io.BytesIO(tile_png)).convert("RGB")
    w, h = tile.size
    import numpy as np

    x = torch.tensor(np.asarray(tile).transpose(2, 0, 1)[None], dtype=torch.float32, device="cuda")
    cb = torch.tensor(log_centerbias(s.template, h, w), device="cuda")[None]
    hx = torch.tensor([[700.0, 300.0, float("nan"), float("nan")]], device="cuda")
    hy = torch.tensor([[400.0, 200.0, float("nan"), float("nan")]], device="cuda")
    with torch.inference_mode():
        full = m(x, cb, hx, hy)[0, 0]  # upstream forward, full resolution
        sh, sw = math.ceil(h / 4), math.ceil(w / 4)
        cbs = F.interpolate(cb[None], scale_factor=0.25, recompute_scale_factor=False)[:, 0]
        sh, sw = cbs.shape[-2:]
        rows, _ = cells(h, sh, "cuda")
        cols, _ = cells(w, sw, "cuda")
        owner_r = torch.floor(torch.arange(h, device="cuda") * (sh / h)).long()
        owner_c = torch.floor(torch.arange(w, device="cuda") * (sw / w)).long()
        p_full = torch.zeros(sh, sw, device="cuda", dtype=torch.float64)
        p_full.index_put_((owner_r[:, None].expand(h, w), owner_c[None, :].expand(h, w)), full.exp().double(), accumulate=True)

        # The coarse path, as in DeepGazeSampler.scanpaths.
        feats = m.features(F.interpolate(x, scale_factor=0.5, recompute_scale_factor=False))
        rh, rw = math.ceil(h / 8), math.ceil(w / 8)
        feats = torch.cat([F.interpolate(f, [rh, rw]) for f in feats], 1)
        gx = torch.floor(torch.arange(rw, device="cuda") * (w / rw))
        gy = torch.floor(torch.arange(rh, device="cuda") * (h / rh))
        GY, GX = torch.meshgrid(gy, gx, indexing="ij")
        dx = GX[None, None] - hx[:, :, None, None]
        dy = GY[None, None] - hy[:, :, None, None]
        enc = torch.cat((dx, dy, torch.sqrt(dx**2 + dy**2)), 1)
        log_area = (rows[:, None] * cols[None, :]).log()
        comps = []
        for sal, scan, sel, fin in zip(m.saliency_networks, m.scanpath_networks, m.fixation_selection_networks, m.finalizers):
            out = F.interpolate(sel((sal(feats), scan(enc))), size=[sh, sw])
            out = fin.gauss(out)[:, 0] + fin.center_bias_weight * cbs + log_area
            comps.append(out - out.logsumexp(dim=(1, 2), keepdim=True))
        p_coarse = (torch.stack(comps, 1).logsumexp(1)[0] - math.log(len(comps))).exp().double()
    return {
        "full_sum": float(p_full.sum()),
        "coarse_sum": float(p_coarse.sum()),
        "max_abs_diff": float((p_full - p_coarse).abs().max()),
        "total_variation": float((p_full - p_coarse).abs().sum() / 2),
        "max_p": float(p_full.max()),
    }


@app.local_entrypoint()
def main():
    from PIL import Image

    page = Path(__file__).parent / "pages/secondbrain-desktop.png"
    buf = io.BytesIO()
    Image.open(page).convert("RGB").crop((0, 0, 1440, 900)).save(buf, "PNG")
    print(check.remote(buf.getvalue()))
