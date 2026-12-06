"""A job's event log: `(job_id, seq) -> Envelope JSON` plus `(job_id, "head")`,
the highest seq written. The pipeline is the only writer; it writes an entry
before advancing head, so a reader that sees head = n can read 0..n with no gaps.
"""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any, Protocol

from modal_app.schema import Envelope, JobEvent

TERMINAL = frozenset({"error", "done"})


class Store(Protocol):
    """The slice of `modal.Dict` the log uses. A plain dict satisfies it."""

    def get(self, key: Hashable, default: Any = None) -> Any: ...
    def __setitem__(self, key: Hashable, value: Any) -> None: ...


def head_key(job_id: str) -> tuple[str, str]:
    return (job_id, "head")


class EventLog:
    """The writer. Continues after the last written seq, so a restarted
    pipeline appends instead of overwriting."""

    def __init__(self, store: Store, job_id: str):
        self._store = store
        self._job = job_id
        self._head: int = store.get(head_key(job_id), -1)
        self.ended = False

    def append(self, event: JobEvent) -> Envelope:
        env = Envelope(seq=self._head + 1, event=event)
        self._store[(self._job, env.seq)] = env.model_dump_json()
        self._head = env.seq
        self._store[head_key(self._job)] = env.seq
        self.ended = is_terminal(env)
        return env


def read_after(store: Store, job_id: str, after: int) -> list[Envelope]:
    """Every envelope with seq > after that exists now, in order."""
    head: int = store.get(head_key(job_id), -1)
    return [
        Envelope.model_validate_json(store.get((job_id, seq)))
        for seq in range(max(after, -1) + 1, head + 1)
    ]


def is_terminal(env: Envelope) -> bool:
    return env.event.t in TERMINAL
