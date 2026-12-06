Before/after fold of the hand-written op set in `tests/rewrite/data/basb_ops.json`.

- `before_fold.jpg`: `python -m modal_app.render fixtures/capture/buildingasecondbrain --out … --network`
- `after_fold.jpg`: same, with `--ops tests/rewrite/data/basb_ops.json`
- `after_fold_offline.jpg`: `modal run -m modal_app.render.modal::render_main --capture fixtures/capture/buildingasecondbrain --ops tests/rewrite/data/basb_ops.json`,
  a Sandbox with no network. The page loads its images, fonts and the video
  poster from the capture's `assets.tar` (2.6 MB, 47 URLs), so it matches the
  networked render apart from font rasterization on Linux.
