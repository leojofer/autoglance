"""The models the pipeline depends on, chosen from env when a container starts.

Unset env means a deterministic stand-in, and every event it produces is
marked `simulated`. Real models plug in by env alone:

- eyes:    EYES_URL  (TODO(modal_app/eyes/app.py): wire its Cls; see `eye_model`)
- crowd:   CROWD_LLM_BASE_URL + CROWD_LLM_MODEL    (TODO(modal_app/llm/serve.py))
- rewrite: REWRITE_LLM_BASE_URL + REWRITE_LLM_MODEL (TODO(modal_app/llm/serve.py))
"""

from __future__ import annotations

import os
from typing import Protocol

from modal_app.crowd.llm import CrowdLLM, FakeCrowdLLM, OpenAICompatCrowdLLM
from modal_app.crowd.visit import Tile, stub_fixations
from modal_app.rewrite.llm import FakeRewriteLLM, OpenAICompatRewriteLLM, RewriteLLM
from modal_app.schema import Fixation


class EyeModel(Protocol):
    simulated: bool

    def fixations_for(self, tile: Tile) -> list[Fixation]:
        """One sampled scanpath over the tile, in the tile's page px, in viewing order.
        attention.map is the duration-weighted density of these over the desktop tiles."""
        ...


class StubEyes:
    """An F-shaped, top-heavy scanpath per tile. Not a gaze model."""

    simulated = True

    def fixations_for(self, tile: Tile) -> list[Fixation]:
        return stub_fixations(tile)


def eye_model() -> EyeModel:
    if os.environ.get("EYES_URL"):
        # TODO(modal_app/eyes/app.py): call the UEyes Cls (DeepGaze++ scanpaths,
        # UMSI++ density) once its interface lands, e.g. via modal.Cls.from_name.
        raise NotImplementedError("EYES_URL is set but the eye model client is not wired yet")
    return StubEyes()


def crowd_llm() -> CrowdLLM:
    return OpenAICompatCrowdLLM() if os.environ.get("CROWD_LLM_BASE_URL") else FakeCrowdLLM()


def rewrite_llm() -> RewriteLLM:
    return OpenAICompatRewriteLLM() if os.environ.get("REWRITE_LLM_BASE_URL") else FakeRewriteLLM()
