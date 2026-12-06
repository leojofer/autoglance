"""Where a job's public files live. Today: a modal.Volume served by a small
read-only web endpoint. R2 via CloudBucketMount replaces `VolumeArtifacts`
without touching the pipeline.
"""

from __future__ import annotations

import io
import re
from typing import Protocol

import modal
from fastapi import FastAPI, Response

from modal_app.app import app, artifacts_volume, web_image


class ArtifactStore(Protocol):
    def put_many(self, files: dict[str, bytes]) -> dict[str, str]:
        """Stores each file under its key (`{job_id}/{file}`) in one batch and
        returns each key's public URL."""
        ...


# Served files. Anything else in the volume (snapshot.html: hostile HTML;
# assets.tar: the page's own images and fonts) is stored but never served
# from here.
SERVED_TYPES = {".jpg": "image/jpeg", ".json": "application/json"}
KEY = re.compile(r"^(?P<job>[0-9a-f]{20})/(?P<file>[a-z]+(?P<ext>\.[a-z]+))$")


class VolumeArtifacts:
    def __init__(self, volume: modal.Volume, base_url: str):
        self._volume = volume
        self._base = base_url.rstrip("/")

    def put_many(self, files: dict[str, bytes]) -> dict[str, str]:
        """One batch: its files upload concurrently and commit together."""
        for key in files:
            if not KEY.match(key):
                raise ValueError(f"bad artifact key {key!r}")
        with self._volume.batch_upload(force=True) as batch:
            for key, data in files.items():
                batch.put_file(io.BytesIO(data), f"/{key}")
        return {key: f"{self._base}/artifacts/{key}" for key in files}


def artifacts_app() -> FastAPI:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.get("/artifacts/{job}/{file}")
    async def get(job: str, file: str) -> Response:
        match = KEY.match(f"{job}/{file}")
        content_type = match and SERVED_TYPES.get(match["ext"])
        if not content_type:
            return Response(status_code=404)
        try:
            data = b"".join([chunk async for chunk in artifacts_volume.read_file.aio(f"/{job}/{file}")])
        except FileNotFoundError:
            return Response(status_code=404, headers={"cache-control": "no-store"})
        return Response(
            data,
            media_type=content_type,
            headers={
                # Keys are unique per job and written once.
                "cache-control": "public, max-age=31536000, immutable",
                "access-control-allow-origin": "*",
                "x-content-type-options": "nosniff",
            },
        )

    return api


@app.function(image=web_image, min_containers=0)
@modal.concurrent(max_inputs=100)
@modal.asgi_app(label="autoglance-artifacts")
def serve_artifacts():
    return artifacts_app()
