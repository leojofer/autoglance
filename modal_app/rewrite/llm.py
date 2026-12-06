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
from modal_app.rewrite.prompt import Focus, RewritePrompt, build_prompt
from modal_app.rewrite.validate import validate
from modal_app.schema import Clone, Friction, Move, Node, Op, PageTree, ReplaceText, Restyle, RewriteOutput, StyleRefs


class RewriteLLM(Protocol):
    simulated: bool

    def propose(self, prompt: RewritePrompt) -> RewriteOutput: ...


def rewrite(tree: PageTree, friction: Sequence[Friction], llm: RewriteLLM, focus: Focus | None = None) -> list[Op]:
    """Propose ops, then re-prompt once with whatever the validator rejected.
    Returns only valid ops, each citing a catalogue source that backs it;
    the second attempt's rejects are dropped."""
    proposed = llm.propose(build_prompt(tree, friction, focus=focus)).ops
    valid, rejected = validate(proposed, tree, require_source=True)
    if rejected:
        valid, _ = validate(llm.propose(build_prompt(tree, friction, rejected, focus)).ops, tree, require_source=True)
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


MAX_FAKE_OPS = 4
MIN_FAKE_OPS = 2
FOCUSED_FAKE_OPS = 2
"""A focused version keeps only its first picks, so the versions differ."""
PREFER: dict[str, tuple[type, ...]] = {
    "promise": (ReplaceText, Restyle),
    "action": (Restyle, Move, Clone),
    "proof": (Clone, Move),
    "flow": (Move, ReplaceText, Clone),
}
"""Per focus, the op kinds a stand-in version tries first."""


class FakeRewriteLLM:
    """Deterministic stand-in: a small, valid op set read off the tree and friction.

    Candidates, in order; each is kept only if the set still validates:
    - the main CTA below the fold moves up under the fold's headline,
    - an over-long fold headline is cut at its first natural break,
    - the main CTA gets the page's accent colour and its next larger type,
    - the fold headline takes the page's largest heading type,
    - the main CTA is repeated after the social proof, and mid-page.
    The main CTA is the first primary CTA, else the first button, else the
    first short link above the fold.
    """

    simulated = True

    def propose(self, prompt: RewritePrompt) -> RewriteOutput:
        tree, friction = prompt.tree, prompt.friction
        idx = TreeIndex(tree)
        by_kind = {f.kind: f.id for f in friction}
        candidates = _candidates(tree, idx, by_kind)
        most = MAX_FAKE_OPS
        if prompt.focus:
            prefer = PREFER.get(prompt.focus.id, ())
            rank = lambda kind: prefer.index(kind) if kind in prefer else len(prefer)  # noqa: E731
            candidates = sorted(candidates, key=lambda c: (c[1], rank(type(c[0]("o1")))))
            most = FOCUSED_FAKE_OPS
        accepted: list[Op] = []
        for make, fallback in candidates:
            if fallback and len(accepted) >= MIN_FAKE_OPS:
                continue
            trial = [*accepted, make(f"o{len(accepted) + 1}")]
            if not validate(trial, tree, require_source=True)[1]:
                accepted = trial
            if len(accepted) == most:
                break
        return RewriteOutput(ops=accepted)


def _candidates(tree: PageTree, idx: TreeIndex, by_kind: dict[str, str]) -> list:
    """(op_id → Op, fallback), most useful first. Fallbacks only fill up to MIN_FAKE_OPS."""
    fold = tree.viewport.h
    out: list = []
    cta = _main_cta(tree, idx)
    headline = _fold_headline(tree, idx)

    # Only a CTA the capture marked primary is worth moving into the hero.
    if (cta and cta.id in tree.meta.primary_cta_ids and headline and cta.box.y + cta.box.h / 2 > fold
            and not _interactive_above(headline.id, idx)):
        out.append((lambda o: Move(op_id=o, id=cta.id, after_id=headline.id, friction_id=by_kind.get("cta_unseen"),
                                  source_id="nng-scrolling-attention",
                                  rationale="Bring the main call to action above the fold, right under the headline."), False))

    if headline and headline.text and len(headline.text) > LONG_HEADLINE and not headline.children:
        short = _tighten(headline.text)
        if short != headline.text:
            out.append((lambda o: ReplaceText(op_id=o, id=headline.id, text=short,
                                              friction_id=by_kind.get("depth_dropoff"), source_id="nng-how-users-read",
                                              rationale="Shorten the headline so the promise lands in one glance."),
                        False))

    if cta:
        refs = _louder(tree, cta)
        if refs:
            out.append((lambda o: Restyle(op_id=o, id=cta.id, token_refs=refs, friction_id=by_kind.get("cta_ignored"),
                                          source_id="nng-flat-ui",
                                          rationale="Make the main call to action stand out with the page's own "
                                                    "colours and type."), False))

    if headline:
        biggest = max((t for t in tree.tokens.typography if t.weight >= 600), key=lambda t: t.size, default=None)
        current = {t.id: t.size for t in tree.tokens.typography}.get(headline.style.typography or "", 0)
        if biggest and biggest.size > current:
            out.append((lambda o: Restyle(op_id=o, id=headline.id, token_refs=StyleRefs(typography=biggest.id),
                                          source_id="nng-layer-cake",
                                          rationale="Give the headline the page's largest type, so it reads first."),
                        False))

    # Something the visitor sees on arrival should change. If nothing above
    # does, colour the fold's headline with the page's accent.
    tightened = any(isinstance(make("o1"), ReplaceText) for make, _ in out)
    touches_fold = bool(cta and cta.box.y < fold) or tightened
    accent = _accent(tree)
    if headline and accent and not touches_fold and accent.id != headline.style.color:
        out.append((lambda o: Restyle(op_id=o, id=headline.id, token_refs=StyleRefs(color=accent.id),
                                      source_id="nng-layer-cake",
                                      rationale="Colour the headline with the brand's accent, so the promise is the "
                                                "first thing people see."), False))

    if cta:
        for k, (anchor, why, source) in enumerate(_clone_anchors(tree, idx, cta)):
            out.append((lambda o, a=anchor, w=why, src=source: Clone(op_id=o, id=cta.id, after_id=a,
                                                                     friction_id=by_kind.get("cta_ignored"),
                                                                     source_id=src, rationale=w), k > 0))
    return out


MIN_CTA = (60, 24)
"""A call to action is at least this big (w, h) and has a label; a close × is not one."""


def _labelled(n: Node) -> bool:
    return bool((n.text or "").strip() or any(_labelled(c) for c in n.children))


def _main_cta(tree: PageTree, idx: TreeIndex) -> Node | None:
    """The first primary CTA; else the first labelled button, then short link,
    in the page's content (not its header, footer or navigation)."""
    chrome = {n.id for s in tree.sections if s.role in ("header", "footer") for n in idx.subtree(s.id)}

    def content(n: Node) -> bool:
        return n.id not in chrome and n.role != "nav" and not any(a.role == "nav" for a in idx.ancestors(n.id))

    nodes = [n for n in idx.nodes.values() if _labelled(n) and n.box.w >= MIN_CTA[0] and n.box.h >= MIN_CTA[1]]
    primary = sorted((n for n in nodes if n.id in tree.meta.primary_cta_ids), key=lambda n: n.box.y)
    buttons = sorted((n for n in nodes if n.role == "button" and content(n)), key=lambda n: n.box.y)
    links = sorted((n for n in nodes if n.role == "link" and n.text and len(n.text) <= 40 and content(n)
                    and n.box.y < tree.viewport.h and not n.children), key=lambda n: (n.box.y, n.box.x))
    return next(iter(primary or buttons or links), None)


def _louder(tree: PageTree, cta: Node) -> StyleRefs | None:
    """The page's most saturated colour as the CTA's background, readable text
    on it, and the next larger bold type. None if nothing would change."""
    colors = [c for c in tree.tokens.colors if len(c.value) >= 7]
    accent = _accent(tree)
    background = text = None
    if accent and accent.id != cta.style.background:
        background = accent.id
        light = _luminance(accent.value) > 0.5
        ink = sorted(colors, key=lambda c: _luminance(c.value))
        text = (ink[0] if light else ink[-1]).id if ink else None
    sizes = {t.id: t.size for t in tree.tokens.typography}
    current = sizes.get(cta.style.typography or "", 16.0)
    larger = sorted((t for t in tree.tokens.typography if t.size > current and t.weight >= 600 and t.size <= current * 1.6),
                    key=lambda t: t.size)
    typography = larger[0].id if larger else None
    if not (background or typography):
        return None
    return StyleRefs(background=background, color=text if background else None, typography=typography)


def _accent(tree: PageTree):
    """The page's most saturated colour, if it has a real one."""
    colors = [c for c in tree.tokens.colors if len(c.value) >= 7]
    best = max(colors, key=lambda c: _saturation(c.value), default=None)
    return best if best and _saturation(best.value) > 0.25 else None


def _clone_anchors(tree: PageTree, idx: TreeIndex, cta: Node) -> list[tuple[str, str, str]]:
    """Where a repeated CTA can go, why, and the source that backs it: after
    the social proof, then mid-page."""
    inside = {n.id for n in idx.subtree(cta.id)}

    def last_block(section) -> str | None:
        for block in reversed(section.children):
            if block.id not in inside and not any(a.role in INTERACTIVE for a in idx.ancestors(block.id)):
                return block.id
        return None

    out = []
    proof = [s for s in tree.sections if s.role == "social_proof" and s.children]
    middle = sorted((s for s in tree.sections if s.children and s.role not in ("header", "footer")
                     and s.box.y > tree.viewport.h), key=lambda s: abs(s.box.y - tree.page.h / 2))
    for section, why, source in [
        *((s, "Repeat the call to action right after the testimonials, where trust peaks.", "nng-social-proof")
          for s in proof[:1]),
        *((s, "Repeat the call to action mid-page, for visitors who scroll past the first one.", "fitts-1954")
          for s in middle[:2]),
    ]:
        anchor = last_block(section)
        if anchor and anchor not in {a for a, _, _ in out}:
            out.append((anchor, why, source))
    return out


def _rgb(value: str) -> tuple[float, float, float]:
    return tuple(int(value[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _saturation(value: str) -> float:
    r, g, b = _rgb(value)
    hi, lo = max(r, g, b), min(r, g, b)
    return 0.0 if hi == 0 else (hi - lo) / hi * hi


def _luminance(value: str) -> float:
    r, g, b = _rgb(value)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _fold_headline(tree: PageTree, idx: TreeIndex) -> Node | None:
    """The h1 above the fold, else the first heading there. Its text may sit
    in child spans; restyles reach them, only a text rewrite needs a leaf."""
    headings = [n for n in idx.nodes.values() if n.role == "heading" and _labelled(n) and n.box.y < tree.viewport.h]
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
