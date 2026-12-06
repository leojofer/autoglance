"""The publish/embed web endpoint on Modal. Reads finished jobs from the
artifacts volume; keeps site configs in one modal.Dict."""

from __future__ import annotations

import os
from pathlib import Path

import modal

from modal_app.app import ARTIFACTS_MOUNT, app, artifacts_volume, gateway_secret, web_image
from modal_app.publish.server import JobFiles, create_app
from modal_app.schema import PageTree, Report

sites_dict = modal.Dict.from_name("autoglance-sites", create_if_missing=True)
"""site_id -> Site JSON. Only the publish endpoint writes it."""

NEEDED = ("report.json", "snapshot.html", "tree.json")


def load_job(job_id: str) -> JobFiles | None:
    root = Path(ARTIFACTS_MOUNT) / job_id
    if not all((root / n).exists() for n in NEEDED):
        # This container may have mounted the volume before the job committed.
        artifacts_volume.reload()
        if not all((root / n).exists() for n in NEEDED):
            return None
    return JobFiles(
        report=Report.model_validate_json((root / "report.json").read_text()),
        snapshot_html=(root / "snapshot.html").read_text(),
        tree=PageTree.model_validate_json((root / "tree.json").read_text()),
    )


@app.function(image=web_image, volumes={ARTIFACTS_MOUNT: artifacts_volume}, secrets=[gateway_secret])
@modal.concurrent(max_inputs=100)
@modal.asgi_app(label="autoglance-embed")
def serve_embed():
    return create_app(sites=sites_dict, load_job=load_job, secret=os.environ["AUTOGLANCE_GATEWAY_SECRET"])
