"""Render in a fresh Modal Sandbox: no secrets, no network at all.

    uv run modal run -m modal_app.render.modal::render_main \\
        --capture fixtures/capture/buildingasecondbrain --ops ops.json --out out/render
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import modal

from modal_app.app import app, capture_image
from modal_app.capture.assets import BUNDLE_NAME
from modal_app.render.driver import OUTPUT_FILES
from modal_app.schema import Op, RewriteOutput

RENDER_TIMEOUT_S = 60
RENDER_MEMORY_MB = 2048
RENDER_CPU = 2.0
SANDBOX_IN = "/tmp/render-in"
SANDBOX_OUT = "/tmp/render-out"


def render_in_sandbox(
    snapshot_html: bytes, tree_json: bytes, ops: Sequence[Op], assets_tar: bytes | None = None
) -> dict[str, bytes]:
    """Apply `ops` to a capture's snapshot and return OUTPUT_FILES by name.
    `assets_tar` is the capture's asset bundle, the only thing the page can load.
    Raises if the render fails, including on invalid ops."""
    sb = modal.Sandbox.create(
        "sleep", "infinity",
        app=app,
        image=capture_image,
        workdir="/root",
        secrets=[],
        timeout=RENDER_TIMEOUT_S,
        memory=RENDER_MEMORY_MB,
        cpu=RENDER_CPU,
        block_network=True,
    )
    try:
        sb.filesystem.make_directory(SANDBOX_IN)
        sb.filesystem.write_bytes(snapshot_html, f"{SANDBOX_IN}/snapshot.html")
        sb.filesystem.write_bytes(tree_json, f"{SANDBOX_IN}/tree.json")
        if assets_tar is not None:
            sb.filesystem.write_bytes(assets_tar, f"{SANDBOX_IN}/{BUNDLE_NAME}")
        sb.filesystem.write_bytes(RewriteOutput(ops=list(ops)).model_dump_json().encode(), f"{SANDBOX_IN}/ops.json")
        proc = sb.exec(
            "python", "-m", "modal_app.render", SANDBOX_IN, "--ops", f"{SANDBOX_IN}/ops.json", "--out", SANDBOX_OUT
        )
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"render failed ({proc.returncode}): {proc.stderr.read()[-2000:]}")
        return {name: sb.filesystem.read_bytes(f"{SANDBOX_OUT}/{name}") for name in OUTPUT_FILES}
    finally:
        sb.terminate()


@app.local_entrypoint()
def render_main(capture: str, out: str = "out/render", ops: str = "") -> None:
    src = Path(capture)
    op_list = RewriteOutput.model_validate_json(Path(ops).read_text()).ops if ops else []
    bundle = src / BUNDLE_NAME
    files = render_in_sandbox(
        (src / "snapshot.html").read_bytes(),
        (src / "tree.json").read_bytes(),
        op_list,
        bundle.read_bytes() if bundle.is_file() else None,
    )
    dest = Path(out)
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (dest / name).write_bytes(data)
    print(f"wrote {len(files)} files to {dest}: {', '.join(f'{n} {len(d)}B' for n, d in files.items())}")
