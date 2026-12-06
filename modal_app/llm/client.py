"""DeepSeek V4.1 Flash on Modal (modal_app/llm/serve.py): one client for the crowd and the rewrite.

The server is vLLM's OpenAI-compatible API behind `@modal.web_server`. The
client finds it by name, so no URL or key is configured anywhere.

Env (read by `ModalLLM.from_env`, which returns None when neither is set):
- LLM_CLS                 "<app>:<Cls>" of the deployed server, e.g. autoglance-llm-spike:Server;
                          its `serve` URL is looked up when the first call is made
- LLM_BASE_URL            an explicit OpenAI-compatible …/v1 instead, e.g. for a local vLLM
- LLM_MAX_CONCURRENCY     calls in flight per process, default 32
- LLM_READY_TIMEOUT_S     how long the first call waits for the server's /health, default 540

Output is constrained by vLLM's structured outputs (`response_format`
json_schema). A 429, a 5xx or a dropped connection is retried once; an answer
that still fails validation is asked again once.

Every call logs one JSON line (`llm_call`) with its tokens, tagged with the job
set by `for_job`; `job_usage` is a job's running total in this process. Calls
cost GPU time, not tokens, so there are no dollars per call.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from typing import Literal, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from modal_app.llm.presets import EFFORT, SERVED_NAME

MAX_CONCURRENCY = 32
READY_TIMEOUT_S = 540
"""Under the pipeline's 600 s. A cold server takes 11 minutes or more, so a job
only succeeds on a warm one (serve.py's AUTOGLANCE_LLM_MIN_CONTAINERS)."""
WARM_EVERY_S = 60
"""Under the server's 5 min scale-down window."""
RETRY_STATUS = {429, 500, 502, 503, 504}

Preset = Literal["crowd", "crowd_think", "rewrite"]
M = TypeVar("M", bound=BaseModel)


class LLMNotReady(RuntimeError):
    pass


@dataclass
class Usage:
    calls: int = 0
    retries: int = 0
    input_tokens: int = 0
    """All prompt tokens, cached ones included."""
    cached_tokens: int = 0
    output_tokens: int = 0
    """Completion tokens, thinking included."""

    def add(self, other: Usage) -> None:
        for k, v in asdict(other).items():
            setattr(self, k, getattr(self, k) + v)

    @classmethod
    def of(cls, u: dict | None) -> Usage:
        u = u or {}
        return cls(
            calls=1,
            input_tokens=u.get("prompt_tokens") or 0,
            cached_tokens=(u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
            output_tokens=u.get("completion_tokens") or 0,
        )


_job: ContextVar[str | None] = ContextVar("llm_job", default=None)
_by_job: dict[str, Usage] = {}
_by_job_lock = threading.Lock()


@contextmanager
def for_job(job_id: str) -> Iterator[Usage]:
    """Tag calls made in this context with `job_id`; yields the job's running total."""
    token = _job.set(job_id)
    try:
        yield job_usage(job_id)
    finally:
        _job.reset(token)


def job_usage(job_id: str) -> Usage:
    with _by_job_lock:
        return _by_job.setdefault(job_id, Usage())


def lookup_url(ref: str) -> str:
    """The deployed server's `serve` web URL, by `<app>:<Cls>`."""
    import modal

    app_name, cls_name = ref.split(":")
    url = modal.Cls.from_name(app_name, cls_name)().serve.get_web_url()
    if not url:
        raise LLMNotReady(f"{ref} has no web URL; deploy modal_app/llm/serve.py")
    return url.rstrip("/") + "/v1"


@dataclass
class ModalLLM:
    base_url: str | None = None
    """…/v1. None means look it up from `cls_ref` on first use."""
    cls_ref: str | None = None
    client: httpx.Client = field(default_factory=lambda: httpx.Client(timeout=120))
    max_concurrency: int = MAX_CONCURRENCY
    ready_timeout_s: float = READY_TIMEOUT_S
    usage: Usage = field(default_factory=Usage)
    """Everything this client has used, all jobs."""

    def __post_init__(self) -> None:
        if not (self.base_url or self.cls_ref):
            raise ValueError("ModalLLM needs a base_url or a cls_ref")
        self._gate = threading.BoundedSemaphore(self.max_concurrency)
        self._lock = threading.Lock()
        self._ready = False

    @classmethod
    def from_env(cls) -> ModalLLM | None:
        base_url, ref = os.environ.get("LLM_BASE_URL"), os.environ.get("LLM_CLS")
        if not (base_url or ref):
            return None
        return cls(
            base_url=base_url or None,
            cls_ref=ref,
            max_concurrency=int(os.environ.get("LLM_MAX_CONCURRENCY", MAX_CONCURRENCY)),
            ready_timeout_s=float(os.environ.get("LLM_READY_TIMEOUT_S", READY_TIMEOUT_S)),
        )

    def url(self) -> str:
        with self._lock:
            if not self.base_url:
                self.base_url = lookup_url(self.cls_ref)  # type: ignore[arg-type]
            return self.base_url.rstrip("/")

    def _health(self, timeout: float) -> bool:
        try:
            return self.client.get(self.url().removesuffix("/v1") + "/health", timeout=timeout).status_code == 200
        except httpx.HTTPError:
            return False

    def ready(self) -> None:
        """Wait, once per process, until the server answers /health. Modal holds
        requests to a cold container until it is up, so each probe may block."""
        if self._ready:
            return
        deadline = time.monotonic() + self.ready_timeout_s
        while not self._health(timeout=max(1.0, min(60.0, deadline - time.monotonic()))):
            if time.monotonic() >= deadline:
                raise LLMNotReady(
                    f"the LLM on Modal did not answer /health within {self.ready_timeout_s:.0f}s. A cold start "
                    "takes 11 minutes or more: deploy modal_app/llm/serve.py with AUTOGLANCE_LLM_MIN_CONTAINERS=1"
                )
            time.sleep(2)
        self._ready = True

    def warm(self) -> Callable[[], None]:
        """Ping /health every WARM_EVERY_S until stopped, so a server that is up
        stays up for the whole job and a cold one starts booting at job start."""
        stop = threading.Event()

        def ping() -> None:
            while not stop.is_set():
                try:
                    self._health(timeout=WARM_EVERY_S)
                except Exception as e:  # warming is best effort; calls report real failures
                    print(f"llm warm-up failed: {type(e).__name__}: {e}")
                stop.wait(WARM_EVERY_S)

        threading.Thread(target=ping, daemon=True).start()
        return stop.set

    def parse(self, output: type[M], *, messages: list[dict], role: str, preset: Preset, max_tokens: int,
              temperature: float, timeout_s: float, schema: dict | None = None) -> M:
        """One schema-constrained answer. Asked twice at most: a second time
        only when the first doesn't validate (cut off, or a constraint the
        grammar can't enforce, like maxLength)."""
        self.ready()
        body = {
            "model": SERVED_NAME,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": role, "schema": schema or output.model_json_schema()},
            },
            "chat_template_kwargs": EFFORT[preset],
        }
        for attempt in (0, 1):
            t0 = time.perf_counter()
            with self._gate:
                data = self._post(body, timeout_s)
            choice = data["choices"][0]
            usage = Usage.of(data.get("usage"))
            usage.retries = attempt
            self._count(role, preset, usage, time.perf_counter() - t0, choice.get("finish_reason"))
            try:
                return output.model_validate_json(choice["message"].get("content") or "")
            except ValidationError as e:
                if attempt:
                    raise
                print(f"llm {role} answer rejected (finish_reason={choice.get('finish_reason')}), asking again: "
                      f"{str(e)[:200]}", flush=True)
        raise AssertionError("unreachable")

    def _post(self, body: dict, timeout_s: float) -> dict:
        url = self.url() + "/chat/completions"
        for attempt in (0, 1):
            try:
                r = self.client.post(url, json=body, timeout=timeout_s)
            except httpx.TransportError:
                if attempt:
                    raise
                time.sleep(1)
                continue
            if r.status_code in RETRY_STATUS and not attempt:
                time.sleep(1)
                continue
            r.raise_for_status()
            return r.json()
        raise AssertionError("unreachable")

    def _count(self, role: str, preset: str, usage: Usage, latency_s: float, finish: str | None) -> None:
        with self._lock:
            self.usage.add(usage)
        job = _job.get()
        if job:
            with _by_job_lock:
                _by_job.setdefault(job, Usage()).add(usage)
        # stdout, so it shows in Modal's logs without logging config.
        print(json.dumps({"event": "llm_call", "job": job, "role": role, "model": SERVED_NAME, "preset": preset,
                          "finish": finish, "latency_s": round(latency_s, 2), **asdict(usage)}), flush=True)
