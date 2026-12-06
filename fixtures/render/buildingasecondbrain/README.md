Before/after fold of the hand-written op set in `tests/rewrite/data/basb_ops.json`.

- `before_fold.jpg`: `python -m modal_app.render fixtures/capture/buildingasecondbrain --out … --network`
- `after_fold.jpg`: same, with `--ops tests/rewrite/data/basb_ops.json`
- `after_fold_offline.jpg`: `render_in_sandbox`, which has no network. The capture
  snapshot still loads images and webfonts from the origin, so they are missing here.
