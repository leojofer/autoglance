"""Modal app: images, storage handles, and the capture Sandbox.

Deploy everything (gateway, pipeline, artifacts) with
    uv run modal deploy -m modal_app.deploy
Run one capture from this machine with
    uv run modal run -m modal_app.app --url https://example.com --out out/modal
"""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Callable
from pathlib import Path

import modal
from modal.exception import SandboxFilesystemNotFoundError

from modal_app.llm.presets import DEFAULT_CLS as DEFAULT_LLM_CLS
from modal_app.schema import Envelope

app = modal.App("autoglance")

capture_image = (
    modal.Image.debian_slim(python_version="3.13")
    .uv_pip_install("playwright==1.65.3", "pydantic==2.14.4", "pillow==13.0.0")
    .run_commands("playwright install --with-deps chromium")
    # collect.js, snapshot.js and declutter.js ship with the package.
    .add_local_python_source("modal_app", ignore=["**/__pycache__/**"])
)

web_image = (
    modal.Image.debian_slim(python_version="3.13")
    .uv_pip_install(
        "fastapi[standard]==0.165.2", "pydantic==2.14.4", "pillow==13.0.0", "numpy==2.5.5", "httpx==0.29.0",
    )
    .add_local_python_source("modal_app", ignore=["**/__pycache__/**"])
)
"""Gateway, pipeline and visit workers. The gateway imports the pipeline, so they share it."""

ARTIFACTS_MOUNT = "/artifacts"

model_env = modal.Secret.from_dict({
    "EYES_CLS": os.environ.get("AUTOGLANCE_EYES_CLS", "autoglance-eyes-spike:EyesSnap"),
    "LLM_CLS": os.environ.get("AUTOGLANCE_LLM_CLS", DEFAULT_LLM_CLS),
})
"""Which real models the pipeline uses; see modal_app/models.py. Both run on
Modal, found by name. Read at deploy time: deploy with AUTOGLANCE_EYES_CLS= or
AUTOGLANCE_LLM_CLS= to run on the stand-ins. Mounted only where models run:
`pipeline.run` and `pipeline.visit`. Never in capture sandboxes."""

events_dict = modal.Dict.from_name("autoglance-events", create_if_missing=True)
"""The event logs. Only `pipeline.run` writes a job's entries; see joblog.py."""
jobs_dict = modal.Dict.from_name("autoglance-jobs", create_if_missing=True)
"""job_id -> {url, call_id, created_at}. Only the gateway writes it, once per job."""
artifacts_volume = modal.Volume.from_name("autoglance-artifacts", create_if_missing=True)
gateway_secret = modal.Secret.from_name("autoglance-gateway", required_keys=["AUTOGLANCE_GATEWAY_SECRET"])

CAPTURE_TIMEOUT_S = 90
CAPTURE_MEMORY_MB = 2048
CAPTURE_CPU = 2.0
SANDBOX_OUT = "/tmp/capture"
OUTPUT_FILES = (
    "events.ndjson", "tree.json", "snapshot.html", "assets.tar", "fold.jpg", "full.jpg", "mobile.jpg", "thumb.jpg",
)

NON_PUBLIC_V4 = [
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
    "192.0.0.0/24", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24",
    "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
]


def public_ipv4_cidrs() -> list[str]:
    """0.0.0.0/0 minus every non-public range: the Sandbox's egress allowlist.
    The in-process EgressGuard checks the same thing per connection; this is
    the layer that holds even if Chromium or the guard is compromised."""
    nets = [ipaddress.ip_network("0.0.0.0/0")]
    for blocked in map(ipaddress.ip_network, NON_PUBLIC_V4):
        nets = [part for n in nets for part in (n.address_exclude(blocked) if blocked.subnet_of(n) else [n])]
    return sorted(str(n) for n in nets)


def capture_in_sandbox(url: str, emit: Callable[[Envelope], None]) -> dict[str, bytes]:
    """Run one capture in a fresh Sandbox: no secrets, public egress only,
    capped time and memory. Streams events to `emit`, returns the out files."""
    sb = modal.Sandbox.create(
        "sleep", "infinity",
        app=app,
        image=capture_image,
        workdir="/root",
        secrets=[],
        timeout=CAPTURE_TIMEOUT_S,
        memory=CAPTURE_MEMORY_MB,
        cpu=CAPTURE_CPU,
        outbound_cidr_allowlist=public_ipv4_cidrs(),
    )
    try:
        proc = sb.exec("python", "-m", "modal_app.capture", url, "--out", SANDBOX_OUT)
        # stdout arrives in chunks that can split a long line (page.layout).
        pending = ""
        for chunk in proc.stdout:
            *lines, pending = (pending + chunk).split("\n")
            for line in lines:
                if line.strip():
                    emit(Envelope.model_validate_json(line))
        proc.wait()
        files = {}
        for name in OUTPUT_FILES:
            try:
                files[name] = sb.filesystem.read_bytes(f"{SANDBOX_OUT}/{name}")
            except SandboxFilesystemNotFoundError:
                pass
        return files
    finally:
        sb.terminate()


@app.local_entrypoint()
def main(url: str, out: str = "out/modal") -> None:
    files = capture_in_sandbox(url, lambda env: print(env.model_dump_json()[:200]))
    dest = Path(out)
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (dest / name).write_bytes(data)
    print(f"wrote {len(files)} files to {dest}: {', '.join(f'{n} {len(d)}B' for n, d in files.items())}")
