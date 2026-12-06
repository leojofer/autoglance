"""What score needs from one visitor's pass over one page."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from modal_app.schema import Fixation

Outcome = Literal["converted", "left", "bounced"]


@dataclass(frozen=True)
class Step:
    action: Literal["click", "scroll", "leave"]
    node_id: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Visit:
    persona_id: str
    segment: str
    device: Literal["desktop", "mobile"]
    fixations: list[Fixation]
    steps: list[Step]
    deepest_viewport: int
    """0 = never scrolled past the first viewport."""
    outcome: Outcome

    def reach_y(self, viewport_h: float) -> float:
        """The lowest page y this visitor ever had on screen."""
        return (self.deepest_viewport + 1) * viewport_h

    def clicked(self, ids: set[str]) -> bool:
        return any(s.action == "click" and s.node_id in ids for s in self.steps)

    def leave_reason(self) -> str | None:
        return next((s.reason for s in reversed(self.steps) if s.action == "leave"), None)
