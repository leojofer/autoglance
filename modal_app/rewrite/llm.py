"""The rewrite call's language model, behind an interface, and the one-retry loop.

TODO(modal_app/llm/serve.py): the DeepSeek deployment there serves the
OpenAI-compatible endpoint `OpenAICompatRewriteLLM` talks to. Point
REWRITE_LLM_BASE_URL at it once it is deployed.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from typing import Protocol

import httpx

from modal_app.claude import ClaudeClient, cached
from modal_app.rewrite.index import INTERACTIVE, TreeIndex
from modal_app.rewrite.prompt import RewritePrompt, build_prompt
from modal_app.rewrite.validate import validate
from modal_app.schema import Clone, Friction, Move, Node, Op, PageTree, ReplaceText, RewriteOutput


class RewriteLLM(Protocol):
    simulated: bool

    def propose(self, prompt: RewritePrompt) -> RewriteOutput: ...


def rewrite(tree: PageTree, friction: Sequence[Friction], llm: RewriteLLM) -> list[Op]:
    """Propose ops, then re-prompt once with whatever the validator rejected.
    Returns only valid ops; the second attempt's rejects are dropped."""
    proposed = llm.propose(build_prompt(tree, friction)).ops
    valid, rejected = validate(proposed, tree)
    if rejected:
        valid, _ = validate(llm.propose(build_prompt(tree, friction, rejected)).ops, tree)
    return valid


class OpenAICompatRewriteLLM:
    """Any OpenAI-compatible chat endpoint with JSON-schema constrained output.

    Env: REWRITE_LLM_BASE_URL (…/v1), REWRITE_LLM_MODEL, optional REWRITE_LLM_API_KEY.
    """

    simulated = False

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ["REWRITE_LLM_BASE_URL"]).rstrip("/")
        self.model = model or os.environ["REWRITE_LLM_MODEL"]
        key = api_key or os.environ.get("REWRITE_LLM_API_KEY")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.client = client or httpx.Client(timeout=180, headers=headers)

    def propose(self, prompt: RewritePrompt) -> RewriteOutput:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": prompt.system}, {"role": "user", "content": prompt.user}],
            "max_tokens": 4000,
            "temperature": 0.3,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "rewrite", "schema": prompt.output_schema},
            },
        }
        r = self.client.post(f"{self.base_url}/chat/completions", json=body)
        r.raise_for_status()
        return RewriteOutput.model_validate_json(r.json()["choices"][0]["message"]["content"])


class ClaudeRewriteLLM:
    """The rewrite on Claude's main model (modal_app/claude.py) at high effort."""

    simulated = False

    def __init__(self, claude: ClaudeClient) -> None:
        self.claude = claude

    def propose(self, prompt: RewritePrompt) -> RewriteOutput:
        return self.claude.parse(
            RewriteOutput, model=self.claude.model, system=[cached(prompt.system)],
            messages=[{"role": "user", "content": prompt.user}],
            role="rewrite", max_tokens=16000, effort="high", timeout_s=600,
        )


LONG_HEADLINE = 60
CUTS = (": ", " — ", " – ", ". ", ", ", " and ", " to unlock ", " with ")
MIN_CUT = 24


class FakeRewriteLLM:
    """Deterministic stand-in: a small, valid op set read off the tree and friction.

    - the first primary CTA below the fold moves up under the fold's headline,
    - an over-long fold headline is cut at its first natural break,
    - the first primary CTA is repeated after the social proof (else mid-page).
    """

    simulated = True

    def propose(self, prompt: RewritePrompt) -> RewriteOutput:
        tree, friction = prompt.tree, prompt.friction
        idx = TreeIndex(tree)
        fold = tree.viewport.h
        by_kind = {f.kind: f.id for f in friction}
        ops: list[Op] = []

        def op_id() -> str:
            return f"o{len(ops) + 1}"

        ctas = sorted((idx.nodes[i] for i in tree.meta.primary_cta_ids if i in idx.nodes), key=lambda n: n.box.y)
        headline = _fold_headline(tree, idx)
        cta = ctas[0] if ctas else None

        if cta and headline and cta.box.y + cta.box.h / 2 > fold and not _interactive_above(headline.id, idx):
            ops.append(Move(op_id=op_id(), id=cta.id, after_id=headline.id, friction_id=by_kind.get("cta_unseen"),
                            rationale="Bring the main call to action above the fold, right under the headline."))

        if headline and headline.text and len(headline.text) > LONG_HEADLINE and not headline.children:
            short = _tighten(headline.text)
            if short != headline.text:
                ops.append(ReplaceText(op_id=op_id(), id=headline.id, text=short,
                                       friction_id=by_kind.get("depth_dropoff"),
                                       rationale="Shorten the headline so the promise lands in one glance."))

        proof = next((s for s in tree.sections if s.role == "social_proof" and s.children), None) or next(
            (s for s in tree.sections if s.children and s.box.y >= tree.page.h / 2), None
        )
        if cta and proof:
            after = proof.children[-1]
            if after.id != cta.id and cta.id not in {n.id for n in idx.subtree(after.id)} \
                    and not any(a.role in INTERACTIVE for a in idx.ancestors(after.id)):
                ops.append(Clone(op_id=op_id(), id=cta.id, after_id=after.id,
                                 friction_id=by_kind.get("cta_ignored"),
                                 rationale="Repeat the call to action right after the testimonials, where trust peaks."
                                 if proof.role == "social_proof" else
                                 "Repeat the call to action mid-page, for visitors who scroll past the first one."))
        return RewriteOutput(ops=ops)


def _fold_headline(tree: PageTree, idx: TreeIndex) -> Node | None:
    """The h1 above the fold, else the first heading there."""
    headings = [n for n in idx.nodes.values() if n.role == "heading" and n.text and n.box.y < tree.viewport.h]
    headings.sort(key=lambda n: (n.tag != "h1", n.box.y))
    return headings[0] if headings else None


def _interactive_above(id: str, idx: TreeIndex) -> bool:
    return idx.nodes[id].role in INTERACTIVE or any(a.role in INTERACTIVE for a in idx.ancestors(id))


def _tighten(text: str) -> str:
    for cut in CUTS:
        at = text.find(cut)
        if at >= MIN_CUT:
            return text[:at].rstrip(" ,;:—–")
    words = re.split(r"\s+", text.strip())
    return " ".join(words[:8]) if len(words) > 8 else text
