"""A job's event log: chunks `(job_id, "chunk", k) -> [Envelope JSON, ...]`
holding seqs k·CHUNK … k·CHUNK + CHUNK − 1, plus `(job_id, "head")`, the
highest seq written. The pipeline is the only writer; it writes a chunk before
advancing head, so a reader that sees head = n can read 0..n with no gaps.

Chunks keep a replay of a whole job (~110 events) to a handful of reads.
"""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any, Protocol

from modal_app.schema import Envelope, JobEvent

TERMINAL = frozenset({"error", "done"})
CHUNK = 32


class Store(Protocol):
    """The slice of `modal.Dict` the log uses. A plain dict satisfies it."""

    def get(self, key: Hashable, default: Any = None) -> Any: ...
    def __setitem__(self, key: Hashable, value: Any) -> None: ...


def head_key(job_id: str) -> tuple[str, str]:
    return (job_id, "head")


def chunk_key(job_id: str, k: int) -> tuple[str, str, int]:
    return (job_id, "chunk", k)


class EventLog:
    """The writer. Continues after the last written seq, so a restarted
    pipeline appends instead of overwriting."""

    def __init__(self, store: Store, job_id: str):
        self._store = store
        self._job = job_id
        self._head: int = store.get(head_key(job_id), -1)
        k = (self._head + 1) // CHUNK
        self._chunk: list[str] = list(store.get(chunk_key(job_id, k), []))[: (self._head + 1) % CHUNK]
        self.ended = False

    def append(self, event: JobEvent) -> Envelope:
        return self.extend([event])[0]

    def extend(self, events: list[JobEvent]) -> list[Envelope]:
        """Appends several events with one write per touched chunk and one head write."""
        envs = []
        for event in events:
            env = Envelope(seq=self._head + 1 + len(envs), event=event)
            if env.seq % CHUNK == 0:
                if envs:  # this batch filled the previous chunk; it was written whole otherwise
                    self._store[chunk_key(self._job, env.seq // CHUNK - 1)] = list(self._chunk)
                self._chunk = []
            self._chunk.append(env.model_dump_json())
            envs.append(env)
        self._store[chunk_key(self._job, envs[-1].seq // CHUNK)] = list(self._chunk)
        self._head = envs[-1].seq
        self._store[head_key(self._job)] = self._head
        self.ended = is_terminal(envs[-1])
        return envs


def read_after(store: Store, job_id: str, after: int) -> list[Envelope]:
    """Every envelope with seq > after that exists now, in order."""
    head: int = store.get(head_key(job_id), -1)
    first = max(after, -1) + 1
    out = []
    for k in range(first // CHUNK, head // CHUNK + 1):
        for j, line in enumerate(store.get(chunk_key(job_id, k), [])):
            if first <= k * CHUNK + j <= head:
                out.append(Envelope.model_validate_json(line))
    return out


def is_terminal(env: Envelope) -> bool:
    return env.event.t in TERMINAL
