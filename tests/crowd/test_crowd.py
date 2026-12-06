import json
from collections import Counter
from pathlib import Path

import httpx
import pytest
from pydantic import TypeAdapter

from modal_app.crowd.llm import FakeCrowdLLM, ModalCrowdLLM, audience_prompt, step_prompt
from modal_app.llm.client import ModalLLM
from modal_app.crowd.run import run_crowd
from modal_app.crowd.sample import LOW_PATIENCE_S, OLDER, allocate, context_table, knobs, sample_crowd
from modal_app.crowd.visit import VisitPage, stub_fixations, visit_one
from modal_app.schema import AudienceGuess, Behaviour, CrowdHero, CrowdVisit, VisitStep

ROOT = Path(__file__).parents[2]
CAPTURE = ROOT / "fixtures" / "capture" / "buildingasecondbrain"
DEMO = ROOT / "fixtures" / "crowd" / "demo"


@pytest.fixture(scope="module")
def page() -> VisitPage:
    return VisitPage.load(CAPTURE)


@pytest.fixture(scope="module")
def guess(page) -> AudienceGuess:
    return FakeCrowdLLM().infer_audience(page.tree)


@pytest.mark.parametrize("n", [10, 100])
def test_crowd_end_to_end(page, guess, n):
    _, personas, hero, results, events = run_crowd(page, FakeCrowdLLM(), stub_fixations, n=n, seed=7)
    assert len(personas) == len(results) == len(events) == n
    assert {p.segment for p in personas} == {s.name for s in guess.segments}
    assert sum(Counter(r.outcome for r in results).values()) == n
    for r in results:
        assert r.steps, r
        assert r.outcome != "bounced" or len(r.steps) == 1
    # Events round-trip through their schema.
    adapter = TypeAdapter(CrowdHero | CrowdVisit)
    for e in [hero, *events]:
        assert adapter.validate_json(e.model_dump_json()) == e
    assert [e.i for e in events] == list(range(n))


def test_deterministic(page):
    a = run_crowd(page, FakeCrowdLLM(), stub_fixations, n=30, seed=3)
    b = run_crowd(page, FakeCrowdLLM(), stub_fixations, n=30, seed=3)
    c = run_crowd(page, FakeCrowdLLM(), stub_fixations, n=30, seed=4)
    dump = lambda run: [x.model_dump_json() for part in run[1:] for x in (part if isinstance(part, list) else [part])]  # noqa: E731
    assert dump(a) == dump(b)
    assert dump(a) != dump(c)


def test_stratification(guess):
    personas = sample_crowd(guess, 100, seed=1)
    seg = Counter(p.segment for p in personas)
    for s in guess.segments:
        assert abs(seg[s.name] - 100 * s.weight) <= 1
    mobile = sum(p.context.device == "mobile" for p in personas) / 100
    assert abs(mobile - context_table(guess.country)["mobile"]) <= 0.02


@pytest.mark.parametrize("seed", range(20))
def test_edge_cases_always_present(guess, seed):
    personas = sample_crowd(guess, 10, seed=seed)
    assert {p.segment for p in personas} == {s.name for s in guess.segments}
    assert any(p.context.device == "mobile" for p in personas)
    assert any(p.behaviour.patience_s <= LOW_PATIENCE_S for p in personas)
    assert any(p.context.age_band in OLDER for p in personas)


def test_allocate_keeps_tiny_segments():
    class S:
        def __init__(self, w):
            self.weight = w

    assert allocate([S(0.98), S(0.01), S(0.01)], 10) == [8, 1, 1]
    assert sum(allocate([S(0.3), S(0.3), S(0.4)], 100)) == 100


def test_knob_mapping():
    b = Behaviour(intent_stage="comparing", patience_s=30, reading_style="reader", familiarity=0.2,
                  price_sensitivity=0.8, trust_threshold=0.9, propensity=0.2)
    k = knobs(b, "65+")
    assert (k.step_budget, k.scanpath_len) == (5, 9)
    assert (k.dwell_text, k.dwell_image) == (1.4, 0.8)
    assert k.prior_convert == pytest.approx(0.2)
    assert len(k.needs_to_see) == 4
    assert k.legibility_penalty == 0.5


def test_visit_respects_budget_and_device(page, guess):
    llm = FakeCrowdLLM()
    for p in sample_crowd(guess, 40, seed=2):
        r = visit_one(p, page, llm, stub_fixations)
        assert len(r.steps) <= p.knobs.step_budget
        assert len(r.fixations) <= p.knobs.scanpath_len * len(r.steps)
        width = page.mobile.width if p.context.device == "mobile" else page.desktop.width
        assert all(0 <= f.x <= width for f in r.fixations)


def test_tree_slice_covers_the_fold(page):
    tile = page.tile("desktop", 0, 900)
    ids = {n.id for n in page.tree_slice(tile)}
    assert "n39" in ids  # the hero CTA
    assert all(n.box.y < 900 for n in page.tree_slice(tile))


def test_page_text_only_inside_data_field(page, guess):
    messages, schema = audience_prompt(page.tree)
    assert "page_data" in messages[0]["content"]
    assert page.tree.meta.title not in messages[0]["content"]
    assert schema["properties"]["segments"]["maxItems"] == 6
    persona = sample_crowd(guess, 10)[0]
    tile = page.tile("desktop", 0, 900)
    nodes = page.tree_slice(tile)
    messages, _ = step_prompt(persona, tile.image, [], nodes, [])
    text = messages[1]["content"][1]["text"]
    before, data = text.split("<page_data>")
    for n in nodes:
        if n.text:
            assert json.dumps(n.text[:200], ensure_ascii=False)[1:-1] in data
            assert n.text[:40] not in before


def test_modal_client(page, guess):
    persona = sample_crowd(guess, 10)[0]
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/health":
            return httpx.Response(200)
        body = json.loads(req.content)
        seen.append(body)
        assert req.url.path == "/v1/chat/completions"
        assert body["response_format"]["type"] == "json_schema"
        content = json.dumps({"action": "click", "node_id": "n39", "monologue": "Fine.", "p_convert": 0.4})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    llm = ModalCrowdLLM(ModalLLM("http://llm/v1", client=httpx.Client(transport=httpx.MockTransport(handler))))
    tile = page.tile("desktop", 0, 900)
    step = llm.step(persona, tile.image, [], page.tree_slice(tile), [])
    assert step == VisitStep(viewport=0, action={"kind": "click", "node_id": "n39"}, monologue="Fine.", p_convert=0.4)
    assert seen[0]["model"] == "deepseek-v4.1-flash"
    assert seen[0]["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_demo_fixture_validates():
    crowd = json.loads((DEMO / "crowd.json").read_text())
    AudienceGuess.model_validate(crowd["audience"])
    lines = (DEMO / "events.ndjson").read_text().splitlines()
    hero = CrowdHero.model_validate_json(lines[0])
    assert hero.persona.id == crowd["hero_id"]
    visits = [CrowdVisit.model_validate_json(line) for line in lines[1:]]
    assert len(visits) == len(crowd["personas"])
    assert list((DEMO / "transcripts").glob("*.json"))


def test_a_mobile_visit_is_scored_in_desktop_px_and_desktop_viewports(page):
    from modal_app.crowd.visit import score_visit
    from modal_app.schema import Fixation, ScrollAction, VisitResult, VisitStep

    p = page
    persona = next(x for x in sample_crowd(FakeCrowdLLM().infer_audience(p.tree), 100, 0) if x.context.device == "mobile")
    mid_y = p.mobile.height / 2
    steps = [VisitStep(viewport=i, action=ScrollAction(), monologue="", p_convert=0.1) for i in range(3)]
    result = VisitResult(persona_id=persona.id, steps=steps, outcome="left",
                         fixations=[Fixation(x=390, y=mid_y, duration_ms=200)])
    v = score_visit(persona, result, p)
    assert v.fixations[0].x == p.tree.page.w
    assert abs(v.fixations[0].y - p.tree.page.h / 2) < 1
    # Three 844 px mobile viewports cover the same share of the desktop page.
    reach = 3 * 844 / p.mobile.height * p.tree.page.h
    assert v.reach_y(p.tree.viewport.h) >= reach > v.deepest_viewport * p.tree.viewport.h
