"""Claude through the Anthropic API: one client for the crowd and the rewrite.

Env (read by `ClaudeClient.from_env`, which returns None without a key):
- ANTHROPIC_API_KEY        the `autoglance-llm` Modal Secret
- CLAUDE_STEP_MODEL        visitor steps, default claude-haiku-5-5
- CLAUDE_MODEL             audience, bios and rewrite, default claude-sonnet-5-5
- LLM_MAX_CONCURRENCY      calls in flight per process, default 32

Output is constrained by structured outputs (the pydantic model's schema, as
the SDK transforms it). The SDK retries a 429, a 5xx or a dropped connection once with
backoff; an answer that still fails validation is re-asked once.

Every call logs one JSON line (`llm_call`) with tokens and dollars, tagged with
the job set by `for_job`; `job_usage` is a job's running total in this process.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from typing import Literal, TypeVar

import anthropic
from anthropic.lib._parse._transform import transform_schema
from pydantic import BaseModel, ValidationError

log = logging.getLogger("llm")

STEP_MODEL = "claude-haiku-5-5"
MODEL = "claude-sonnet-5-5"
MAX_CONCURRENCY = 32
MAX_RETRIES = 1

PRICES = {
    # $ per 1M tokens: input, output, cache read, cache write (5 min)
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
}

Effort = Literal["low", "medium", "high", "xhigh", "max"]
M = TypeVar("M", bound=BaseModel)


@dataclass
class Usage:
    calls: int = 0
    retries: int = 0
    input_tokens: int = 0
    """Uncached input."""
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def add(self, other: Usage) -> None:
        for k, v in asdict(other).items():
            setattr(self, k, getattr(self, k) + v)

    @classmethod
    def of(cls, model: str, u) -> Usage:
        inp, out, read, write = PRICES.get(model, (0, 0, 0, 0))
        usage = cls(
            calls=1,
            input_tokens=u.input_tokens or 0,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
            output_tokens=u.output_tokens or 0,
        )
        usage.cost_usd = (
            usage.input_tokens * inp + usage.output_tokens * out
            + usage.cache_read_tokens * read + usage.cache_write_tokens * write
        ) / 1e6
        return usage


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


@dataclass
class ClaudeClient:
    client: anthropic.Anthropic
    step_model: str = STEP_MODEL
    model: str = MODEL
    max_concurrency: int = MAX_CONCURRENCY
    usage: Usage = field(default_factory=Usage)
    """Everything this client has spent, all jobs."""

    def __post_init__(self) -> None:
        self._gate = threading.BoundedSemaphore(self.max_concurrency)
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> ClaudeClient | None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return None
        return cls(
            client=anthropic.Anthropic(max_retries=MAX_RETRIES),
            step_model=os.environ.get("CLAUDE_STEP_MODEL", STEP_MODEL),
            model=os.environ.get("CLAUDE_MODEL", MODEL),
            max_concurrency=int(os.environ.get("LLM_MAX_CONCURRENCY", MAX_CONCURRENCY)),
        )

    def parse(self, output: type[M], *, model: str, system: list[dict], messages: list[dict], role: str,
              max_tokens: int, effort: Effort, timeout_s: float) -> M:
        """One schema-constrained answer. Asked twice at most: a second time
        only when the first doesn't validate (cut off, refused, or a
        constraint structured outputs can't enforce, like maxLength)."""
        fmt = {"type": "json_schema", "schema": required_refs(unroll(transform_schema(output)))}
        for attempt in (0, 1):
            t0 = time.perf_counter()
            with self._gate:
                r = self.client.with_options(timeout=timeout_s).messages.create(
                    model=model, max_tokens=max_tokens, system=system, messages=messages,
                    output_config={"effort": effort, "format": fmt},
                )
            usage = Usage.of(model, r.usage)
            usage.retries = attempt
            self._count(role, model, usage, time.perf_counter() - t0, r.stop_reason)
            text = next((b.text for b in r.content if b.type == "text"), "")
            try:
                return output.model_validate(blank_refs_to_none(json.loads(text)))
            except (ValidationError, json.JSONDecodeError) as e:
                if attempt:
                    raise
                log.warning("llm %s answer rejected (stop_reason=%s), asking again: %s",
                            role, r.stop_reason, str(e)[:200])
        raise AssertionError("unreachable")

    def _count(self, role: str, model: str, usage: Usage, latency_s: float, stop: str | None) -> None:
        with self._lock:
            self.usage.add(usage)
        job = _job.get()
        if job:
            with _by_job_lock:
                _by_job.setdefault(job, Usage()).add(usage)
        # stdout, so it shows in Modal's logs without logging config.
        print(json.dumps({"event": "llm_call", "job": job, "role": role, "model": model, "stop": stop,
                          "latency_s": round(latency_s, 2), **asdict(usage)}), flush=True)


NESTING = 1
"""How deep a self-referencing type may nest in an answer. Structured outputs
reject recursive schemas, and at 2 the rewrite's op grammar is already over the
API's size limit ("compiled grammar is too large"), so inserted blocks have no
children."""


def unroll(schema: dict, depth: int = NESTING) -> dict:
    """Each definition that references itself becomes `depth` copies, each
    pointing at the next; the last drops the properties that recursed."""
    defs = schema.get("$defs", {})
    recursive = [name for name, d in defs.items() if _refs(d, name)]
    if not recursive:
        return schema
    rest = {k: v for k, v in schema.items() if k != "$defs"} | {
        "$defs": {k: v for k, v in defs.items() if k not in recursive}
    }
    copies = {}
    for name in recursive:
        for level in range(depth):
            body = copy.deepcopy(defs[name])
            if level == depth - 1:
                props = body.get("properties", {})
                for key in [k for k, v in props.items() if _refs(v, name)]:
                    del props[key]
                    if key in body.get("required", []):
                        body["required"].remove(key)
            copies[f"{name}_{level}"] = _retarget(body, name, f"{name}_{level + 1}")
    for name in recursive:
        rest = _retarget(rest, name, f"{name}_0")
        copies = {k: v if k.startswith(f"{name}_") else _retarget(v, name, f"{name}_0") for k, v in copies.items()}
    rest["$defs"] |= copies
    return rest


REQUIRED_REFS = ("friction_id", "source_id")
"""Optional per-op references the answer must always fill, with "" for none.
Each optional field multiplies the compiled grammar; on six op types these two
alone push the rewrite over the API's grammar size limit."""


def required_refs(schema: dict) -> dict:
    """Turns each optional nullable REQUIRED_REFS field into a required string."""
    schema = copy.deepcopy(schema)
    for body in [schema, *schema.get("$defs", {}).values()]:
        props = body.get("properties", {})
        for key in REQUIRED_REFS:
            alts = props.get(key, {}).get("anyOf") if isinstance(props.get(key), dict) else None
            if alts and {"type": "null"} in alts:
                props[key] = next(a for a in alts if a != {"type": "null"})
                body["required"] = [*body.get("required", []), key] if key not in body.get("required", []) else body["required"]
    return schema


def blank_refs_to_none(node):
    """Reads back the "" that required_refs makes the model write for none."""
    if isinstance(node, dict):
        return {k: None if k in REQUIRED_REFS and v == "" else blank_refs_to_none(v) for k, v in node.items()}
    if isinstance(node, list):
        return [blank_refs_to_none(v) for v in node]
    return node


def _refs(node, name: str) -> bool:
    return f'"#/$defs/{name}"' in json.dumps(node)


def _retarget(node, name: str, to: str):
    if isinstance(node, dict):
        return {k: f"#/$defs/{to}" if k == "$ref" and v == f"#/$defs/{name}" else _retarget(v, name, to)
                for k, v in node.items()}
    if isinstance(node, list):
        return [_retarget(v, name, to) for v in node]
    return node


def cached(text: str) -> dict:
    return {"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}


def from_openai(messages: list[dict]) -> tuple[list[dict], list[dict]]:
    """The prompt builders' OpenAI-style messages → Claude's (system, messages).

    The system prompt is cached. In a multi-block user turn, every block but
    the last is the part many calls share (the viewport image and its nodes),
    so the cache breakpoint goes on the second to last.
    """
    system: list[dict] = []
    out: list[dict] = []
    for m in messages:
        if m["role"] == "system":
            system.append(cached(m["content"]))
            continue
        content = m["content"]
        if isinstance(content, str):
            out.append({"role": m["role"], "content": content})
            continue
        blocks = [_block(b) for b in content]
        if len(blocks) > 1:
            blocks[-2]["cache_control"] = {"type": "ephemeral"}
        out.append({"role": m["role"], "content": blocks})
    return system, out


def _block(b: dict) -> dict:
    if b["type"] == "text":
        return {"type": "text", "text": b["text"]}
    header, data = b["image_url"]["url"].split(",", 1)  # always a data URL here
    media_type = header.removeprefix("data:").removesuffix(";base64")
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}
