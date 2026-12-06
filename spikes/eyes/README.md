# Eye-attention spike

Does the planned UEyes stack (UMSI++ heat maps, DeepGaze++ scanpaths) work for
autoglance on Modal? Short answer: it runs well on an L4 and the heat maps look
right, but **neither model is licensed for commercial use**, and DeepGaze++ has
no UI-trained weights at all.

## Files

| Path | What |
|---|---|
| `modal_app/eyes/model.py` | `EyeModel` protocol, `Fixation`, viewport tiling, `attention.map` grid encoding |
| `modal_app/eyes/umsi.py` | UMSI++ rebuilt in tf.keras 2.15; loads `umsi++.hdf5` by layer name and asserts every weighted layer matched |
| `modal_app/eyes/deepgaze.py` | DeepGaze III scanpath sampler: features once per tile, n paths batched per step |
| `modal_app/eyes/app.py` | `modal.App("autoglance-eyes-spike")`: `Eyes` and `EyesSnap` (memory + GPU snapshot) on an L4 |
| `spikes/eyes/shoot.py` | Playwright full-page screenshots at DPR 1 (desktop 1440x900, mobile 390x844) |
| `spikes/eyes/run.py` | Runs the models on every tile and writes `out/*.jpg`, `out/results.json` and `out/demo-node-shares.json` |
| `spikes/eyes/bench.py` | Warm, crowd (n=100) and cold-start runs, driven from inside Modal; rows in `out/bench.jsonl` |
| `spikes/eyes/check_sampler.py` | Shows that coarse-grid sampling matches the full-resolution DeepGaze density |
| `spikes/eyes/stage_times.py` | Profiler run that found the limiters (not a benchmark) |

## Licences

| Thing | Where | Licence | Commercial use |
|---|---|---|---|
| UEyes code | github.com/YueJiang-nj/UEyes-CHI2023 | none (no LICENSE file; GitHub reports `license: null`) | not granted |
| UMSI++ weights | `userinterfaces.aalto.fi/ueyeschi23/model_weights.zip` → `saliency_models/UMSI++/umsi++.hdf5` | none stated; trained with UMSI's code | not granted |
| UMSI code it derives from | github.com/diviz-mit/predimportance-public `LICENSE` | "for non-commercial research purposes only" | **no** |
| DeepGaze++ weights | none: `predict.py` loads upstream `deepgaze3.pth` (MIT1003, natural images) | — | — |
| DeepGaze code and `deepgaze3.pth` | github.com/matthias-k/DeepGaze | none; issue #15 asking for commercial terms is open and unanswered | not granted |
| UEyes dataset | zenodo.org/record/8010312 | CC-BY-4.0 | **yes**, with attribution |

## Numbers (measured on Modal L4, 2026-12-05)

- Warm, one container, 5 runs per page, driven from a Modal CPU function:
  - secondbrain desktop (10 tiles): 12.92–13.13 s wall per page.
    Per tile: fixations about 31 ms, scanpaths (8 paths × 12 fixations) about 1.10–1.12 s.
  - secondbrain mobile (14 tiles): 12.97–13.40 s per page.
    Per tile: fixations about 19–20 ms, scanpaths about 0.83 s.
- Crowd, 5 runs: 100 paths × 12 fixations on one desktop tile take 9.20–9.58 s, against 1.13–1.17 s for 8 paths.
- Cold start, measured as the time to the first 1-tile result, 7 alternating trials, every trial on a new task id:
  - `Eyes`: median 20.2 s (19.96–21.64 s), plus one 125 s outlier spent waiting for a GPU. Model load inside the container takes 14.6–16.2 s.
  - `EyesSnap`: trial 0 took 31.5 s while it created the snapshot. Later trials took 4.29–5.65 s on four restores and 17.7–20.9 s on two.
    The first UMSI++ call after a restore took 705 ms once; later calls took 53–63 ms, against 31–41 ms without a snapshot.
- Limiters: the DenseNet readout's LayerNorm runs at full readout resolution, and `FlexibleScanpathHistoryEncoding`'s boolean indexing syncs the GPU each step. At n=8 the sampler is bound by per-step launches and syncs; at n=100 by GPU compute.
- Changes made after profiling:
  - UMSI++ in eager mode took 127 ms; `tf.function` takes 14 ms.
  - Sampling on DeepGaze's own 4x-coarse grid matches the full-resolution density: total variation distance 1.8e-7 (`check_sampler.py`).
  - Feeding DeepGaze tiles with a 768 px long side cut scanpath time from 4.7 s to 1.1 s per desktop tile.

## Shaky

- The DeepGaze input scale (768 px long side) is a judgment call. It sits between MIT1003 at about 1024 px and DeepGaze++'s 1/2.5 downscale.
- Fixation durations are not modelled. They are drawn from a log-normal with a 230 ms median.
- DeepGaze++'s `predict.py` passes the x history as the y history (`y_hist_tensor = ...fixation_history_x...`). Its published scanpaths carry that bug.
- Memory and CPU per container were not measured. The cost figures assume 1 core and 6 GiB.
