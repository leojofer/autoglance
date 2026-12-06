"""The Modal side of the web app: create a job, stream its event log as SSE.

Every request is signed by the web Worker:
    X-Autoglance-Timestamp: <unix seconds>
    X-Autoglance-Signature: hex(HMAC-SHA256(secret, "<ts>\\n<METHOD>\\n<path?query>\\n<body>"))
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import time
from collections.abc import AsyncIterator, Callable
from urllib.parse import urlsplit

import modal
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from modal_app.app import app, events_dict, gateway_secret, jobs_dict, web_image
from modal_app.joblog import Store, is_terminal, read_after
from modal_app.pipeline import run
from modal_app.schema import Envelope, JobError

MAX_SKEW_S = 60
POLL_S = 0.25
KEEPALIVE_S = 15
FINISHED_CHECK_S = 5
STREAM_MAX_S = 120
"""Modal ends web requests at 150 s. Close first; the Worker reopens with `after`."""
JOB_ID = re.compile(r"^[0-9a-f]{20}$")


# ---- signing ---------------------------------------------------------------


def sign(secret: str, timestamp: str, method: str, path: str, body: bytes) -> str:
    message = f"{timestamp}\n{method.upper()}\n{path}\n".encode() + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify(secret: str, now: float, timestamp: str | None, signature: str | None, method: str, path: str, body: bytes) -> bool:
    if not timestamp or not signature or not timestamp.isdigit():
        return False
    if abs(now - int(timestamp)) > MAX_SKEW_S:
        return False
    return hmac.compare_digest(sign(secret, timestamp, method, path, body), signature)


# ---- target URLs ------------------------------------------------------------

LOCAL_SUFFIX = re.compile(r"(^|\.)(localhost|local|internal|localdomain|home\.arpa)$")


def parse_target_url(raw: object) -> str | None:
    """The URL if it names a public http(s) page, else None. Mirrors
    web/lib/target-url.ts; the capture Sandbox re-checks every address it dials."""
    if not isinstance(raw, str) or len(raw) > 2048:
        return None
    try:
        parts = urlsplit(raw.strip())
        host = (parts.hostname or "").rstrip(".")
        parts.port  # raises on a bad port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        return None
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return raw.strip() if "." in host and not LOCAL_SUFFIX.search(host) else None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return raw.strip() if addr.is_global and not addr.is_multicast else None


# ---- app ----------------------------------------------------------------------


def create_app(
    *,
    events: Store,
    jobs: Store,
    spawn: Callable[[str, str], str],
    finished: Callable[[str], bool],
    secret: str,
    clock: Callable[[], float] = time.time,
) -> FastAPI:
    """`spawn(job_id, url)` starts the pipeline and returns its call id;
    `finished(call_id)` says whether that call has stopped running."""
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @api.middleware("http")
    async def require_signature(request: Request, call_next):
        path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        body = await request.body()
        ok = verify(
            secret,
            clock(),
            request.headers.get("x-autoglance-timestamp"),
            request.headers.get("x-autoglance-signature"),
            request.method,
            path,
            body,
        )
        if not ok:
            return Response("Unauthorized", status_code=401)
        return await call_next(request)

    @api.post("/jobs")
    async def create_job(request: Request) -> Response:
        try:
            payload = json.loads(await request.body())
        except ValueError:
            payload = None
        url = parse_target_url(payload.get("url") if isinstance(payload, dict) else None)
        if not url:
            return JSONResponse({"error": "url must be a public http(s) address"}, status_code=400)
        job_id = secrets.token_hex(10)
        call_id = await asyncio.to_thread(spawn, job_id, url)
        await asyncio.to_thread(jobs.__setitem__, job_id, {"url": url, "call_id": call_id, "created_at": clock()})
        return JSONResponse({"id": job_id}, status_code=201)

    @api.get("/jobs/{job_id}/events")
    async def job_events(job_id: str, request: Request, after: int = -1) -> Response:
        job = JOB_ID.match(job_id) and await asyncio.to_thread(jobs.get, job_id)
        if not job:
            return Response("Unknown job", status_code=404)
        last_event_id = request.headers.get("last-event-id", "")
        if re.fullmatch(r"-?\d+", last_event_id):
            after = int(last_event_id)
        return StreamingResponse(
            sse(follow(job_id, job["call_id"], after)),
            media_type="text/event-stream",
            headers={"cache-control": "no-cache, no-transform", "x-accel-buffering": "no"},
        )

    async def follow(job_id: str, call_id: str, after: int) -> AsyncIterator[Envelope | None]:
        """The log after `after`, then each append as it lands, until a
        terminal event. Yields None as a keepalive tick. Ends early at
        STREAM_MAX_S; the caller resumes with the last seq."""
        start = last_activity = last_check = clock()
        while clock() - start < STREAM_MAX_S:
            new = await asyncio.to_thread(read_after, events, job_id, after)
            for env in new:
                yield env
                if is_terminal(env):
                    return
                after = env.seq
            now = clock()
            if new:
                last_activity = now
            elif now - last_check >= FINISHED_CHECK_S:
                last_check = now
                if await asyncio.to_thread(finished, call_id):
                    # The pipeline died without a terminal event (killed or
                    # timed out). Say so instead of waiting forever. Derived,
                    # not stored: the log stays the pipeline's alone.
                    if not await asyncio.to_thread(read_after, events, job_id, after):
                        yield Envelope(seq=after + 1, event=JobError(code="internal", message="the analysis stopped"))
                        return
            if now - last_activity >= KEEPALIVE_S:
                last_activity = now
                yield None
            await asyncio.sleep(POLL_S)

    async def sse(envelopes: AsyncIterator[Envelope | None]) -> AsyncIterator[bytes]:
        yield b"retry: 2000\n\n"
        async for env in envelopes:
            if env is None:
                yield b": keepalive\n\n"
            else:
                yield f"id: {env.seq}\ndata: {env.model_dump_json()}\n\n".encode()

    return api


def call_finished(call_id: str) -> bool:
    try:
        modal.FunctionCall.from_id(call_id).get(timeout=0)
    except TimeoutError:
        return False
    except Exception:
        return True
    return True


@app.function(image=web_image, secrets=[gateway_secret])
@modal.concurrent(max_inputs=200)
@modal.asgi_app(label="autoglance-gateway")
def gateway():
    return create_app(
        events=events_dict,
        jobs=jobs_dict,
        spawn=lambda job_id, url: run.spawn(job_id, url).object_id,
        finished=call_finished,
        secret=os.environ["AUTOGLANCE_GATEWAY_SECRET"],
    )
