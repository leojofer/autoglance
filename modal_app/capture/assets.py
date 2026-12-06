"""The asset bundle: every image, font and stylesheet the page loaded during
capture, so render can show the snapshot with no network.

`assets.tar` holds `manifest.json` ({url: {file, type}}) and the bodies under
`files/<sha256>`, one file per distinct body. Render serves a URL from it
byte for byte and refuses every other request."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

from modal_app.capture import BUNDLE_NAME
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Response, Route

KEPT_TYPES = frozenset({"image", "font", "stylesheet"})  # never "media": videos are big and never shown
MAX_TOTAL_BYTES = 40_000_000
MAX_FILE_BYTES = 8_000_000
MAX_COUNT = 800


@dataclass
class Asset:
    digest: str  # sha256 of the body, which is stored at files/<digest>
    type: str


@dataclass
class Bundle:
    assets: dict[str, Asset] = field(default_factory=dict)
    bodies: dict[str, bytes] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return sum(map(len, self.bodies.values()))

    def add(self, urls: list[str], body: bytes, content_type: str) -> bool:
        """Map each of `urls` to `body`. False when a cap refuses it."""
        if len(body) > MAX_FILE_BYTES:
            return False
        digest = hashlib.sha256(body).hexdigest()
        if digest not in self.bodies:
            if len(self.bodies) >= MAX_COUNT or self.size + len(body) > MAX_TOTAL_BYTES:
                return False
            self.bodies[digest] = body
        for url in urls:
            self.assets.setdefault(url, Asset(digest=digest, type=content_type))
        return True

    def to_tar(self) -> bytes:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            manifest = {url: {"file": f"files/{a.digest}", "type": a.type} for url, a in sorted(self.assets.items())}
            _put(tar, "manifest.json", json.dumps(manifest, indent=0).encode())
            for digest, body in sorted(self.bodies.items()):
                _put(tar, f"files/{digest}", body)
        return buf.getvalue()

    @classmethod
    def from_tar(cls, data: bytes) -> Bundle:
        """Reads members by name into memory; nothing touches the disk."""
        bundle = cls()
        with tarfile.open(fileobj=io.BytesIO(data), mode="r") as tar:
            manifest = json.loads(_get(tar, "manifest.json"))
            for url, a in manifest.items():
                digest = a["file"].removeprefix("files/")
                if digest not in bundle.bodies:
                    bundle.bodies[digest] = _get(tar, a["file"])
                bundle.assets[url] = Asset(digest=digest, type=a["type"])
        return bundle

    @classmethod
    def load(cls, capture_dir: Path) -> Bundle:
        path = capture_dir / BUNDLE_NAME
        return cls.from_tar(path.read_bytes()) if path.is_file() else cls()

    def body(self, url: str) -> tuple[bytes, str] | None:
        a = self.assets.get(url)
        return (self.bodies[a.digest], a.type) if a else None

    async def serve(self, route: Route) -> None:
        """A page.route handler: the recorded bytes, or abort."""
        hit = self.body(route.request.url)
        if hit is None:
            await route.abort("blockedbyclient")
            return
        body, content_type = hit
        # Fonts are CORS requests, and the snapshot runs at about:blank.
        await route.fulfill(
            status=200, body=body, headers={"content-type": content_type, "access-control-allow-origin": "*"}
        )


class Recorder:
    """Collects page responses into a Bundle. Attach with
    `context.on("response", recorder.on_response)`, then `await recorder.done()`."""

    def __init__(self) -> None:
        self.bundle = Bundle()
        self._tasks: set[asyncio.Task[None]] = set()

    def on_response(self, response: Response) -> None:
        req = response.request
        if req.resource_type not in KEPT_TYPES or not response.ok:
            return
        # Subframes (embedded players, widgets) aren't part of the snapshot.
        try:
            if req.frame.parent_frame is not None:
                return
        except PlaywrightError:
            return
        task = asyncio.ensure_future(self._keep(response))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _keep(self, response: Response) -> None:
        length = response.headers.get("content-length", "")
        if length.isdigit() and int(length) > MAX_FILE_BYTES:
            return
        try:
            body = await response.body()
        except PlaywrightError:
            return
        # The snapshot names the URL the page asked for, which may have redirected.
        urls, req = [], response.request
        while req is not None:
            urls.append(req.url)
            req = req.redirected_from
        content_type = response.headers.get("content-type", "application/octet-stream")
        self.bundle.add(urls, body, content_type)

    async def done(self) -> Bundle:
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        return self.bundle


def _put(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def _get(tar: tarfile.TarFile, name: str) -> bytes:
    member = tar.getmember(name)
    if not member.isfile():
        raise ValueError(f"{name} is not a file")
    f = tar.extractfile(member)
    assert f is not None
    return f.read()
