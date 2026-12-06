import json

import anthropic
import httpx2
import pytest
from pydantic import ValidationError

from modal_app import models
from modal_app.claude import ClaudeClient, for_job
from modal_app.crowd.llm import ClaudeCrowdLLM, FakeCrowdLLM
from modal_app.crowd.sample import sample_crowd
from modal_app.crowd.visit import VisitPage
from modal_app.rewrite.llm import ClaudeRewriteLLM, FakeRewriteLLM
from modal_app.rewrite.prompt import build_prompt
from modal_app.schema import RewriteOutput, VisitStep
from tests.crowd.test_crowd import CAPTURE
from tests.rewrite.test_llm import GOOD
from tests.rewrite.test_prompt import FRICTION, tree

STEP = {"action": "click", "node_id": "n39", "monologue": "Fine.", "p_convert": 0.4}


def reply(payload, usage=None, status=200):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    body = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "m", "stop_reason": "end_turn",
        "stop_sequence": None, "content": [{"type": "text", "text": text}],
        "usage": usage or {"input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 1000,
                           "cache_creation_input_tokens": 0},
    }
    return httpx2.Response(status, json=body)


def claude_with(*responses):
    """A ClaudeClient whose API answers with `responses` in order; records the requests."""
    queue, seen = list(responses), []

    def handler(req: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(req.content))
        return queue.pop(0)

    client = anthropic.Anthropic(api_key="test", max_retries=1,
                                 http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    return ClaudeClient(client), seen


@pytest.fixture(scope="module")
def page() -> VisitPage:
    return VisitPage.load(CAPTURE)


def visitor_step(llm, page):
    persona = sample_crowd(FakeCrowdLLM().infer_audience(page.tree), 10)[0]
    tile = page.tile("desktop", 0, 900)
    return llm.step(persona, tile.image, [], page.tree_slice(tile), [])


def test_a_step_sends_the_viewport_as_a_cached_prefix_and_parses_the_answer(page):
    claude, seen = claude_with(reply(STEP))
    step = visitor_step(ClaudeCrowdLLM(claude), page)
    assert step == VisitStep(viewport=0, action={"kind": "click", "node_id": "n39"}, monologue="Fine.", p_convert=0.4)
    body = seen[0]
    assert body["model"] == "claude-haiku-5-5"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    image, nodes, visitor = body["messages"][0]["content"]
    assert image["type"] == "image" and image["source"]["media_type"] == "image/jpeg"
    assert "<page_data>" in nodes["text"] and nodes["cache_control"] == {"type": "ephemeral"}
    assert "Visitor:" in visitor["text"] and "cache_control" not in visitor
    assert "temperature" not in body


def test_an_invalid_answer_is_asked_once_more_and_both_calls_are_billed(page):
    claude, seen = claude_with(reply("{not json"), reply({**STEP, "p_convert": 7}), reply(STEP))
    with pytest.raises(ValidationError):
        visitor_step(ClaudeCrowdLLM(claude), page)
    assert len(seen) == 2
    assert claude.usage.calls == 2 and claude.usage.retries == 1
    # Haiku: 100 in at $0.10, 50 out at $0.50, 1000 cache reads at $0.01 per 1M.
    assert claude.usage.cost_usd == pytest.approx(2 * (100 * 0.10 + 50 * 0.50 + 1000 * 0.01) / 1e6)


def test_a_server_error_is_retried_once_by_the_sdk(page):
    claude, seen = claude_with(httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error",
                                                                                      "message": "busy"}}),
                               reply(STEP))
    assert visitor_step(ClaudeCrowdLLM(claude), page).p_convert == 0.4
    assert len(seen) == 2 and claude.usage.calls == 1


def test_a_job_sums_its_own_calls(page):
    claude, _ = claude_with(reply(STEP), reply(STEP), reply(STEP))
    llm = ClaudeCrowdLLM(claude)
    with for_job("job-a") as usage:
        visitor_step(llm, page)
        visitor_step(llm, page)
    visitor_step(llm, page)
    assert usage.calls == 2 and claude.usage.calls == 3
    assert usage.output_tokens == 100


def test_the_rewrite_runs_on_the_main_model_at_high_effort():
    claude, seen = claude_with(reply(RewriteOutput(ops=[GOOD]).model_dump(mode="json")))
    assert ClaudeRewriteLLM(claude).propose(build_prompt(tree(), FRICTION)).ops == [GOOD]
    body = seen[0]
    assert body["model"] == "claude-sonnet-5-5"
    assert body["output_config"]["effort"] == "high"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_the_api_key_switches_both_models_on(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("CROWD_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("REWRITE_LLM_BASE_URL", raising=False)
    models.claude.cache_clear()
    assert isinstance(models.crowd_llm(), FakeCrowdLLM) and isinstance(models.rewrite_llm(), FakeRewriteLLM)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    models.claude.cache_clear()
    crowd, rewrite = models.crowd_llm(), models.rewrite_llm()
    assert isinstance(crowd, ClaudeCrowdLLM) and isinstance(rewrite, ClaudeRewriteLLM)
    assert crowd.claude is rewrite.claude, "one client, one concurrency cap"
    models.claude.cache_clear()


def test_the_recursive_insert_block_is_unrolled_to_a_fixed_depth():
    from anthropic.lib._parse._transform import transform_schema

    from modal_app.claude import NESTING, unroll

    schema = unroll(transform_schema(RewriteOutput), depth=3)
    assert '"#/$defs/InsertBlock"' not in json.dumps(schema)
    assert schema["$defs"]["InsertBlock_0"]["properties"]["children"]["items"] == {"$ref": "#/$defs/InsertBlock_1"}
    assert "children" not in schema["$defs"]["InsertBlock_2"]["properties"]
    flat = unroll(transform_schema(RewriteOutput))
    assert "children" not in flat["$defs"][f"InsertBlock_{NESTING - 1}"]["properties"]


def test_bios_are_written_on_the_small_model_in_parallel_chunks():
    personas = sample_crowd(FakeCrowdLLM().infer_audience(tree()), 45)
    answers = [reply({"bios": [{"id": p.id, "name": "Ann", "bio": f"Bio of {p.id}."} for p in personas[i : i + 20]]})
               for i in range(0, 45, 20)]
    claude, seen = claude_with(*answers)
    bios = ClaudeCrowdLLM(claude).write_bios(personas)
    assert len(seen) == 3
    assert {r["model"] for r in seen} == {claude.step_model}
    # Each persona vector carries one age_band: count them per request.
    assert sorted(json.dumps(r["messages"]).count("age_band") for r in seen) == [5, 20, 20]
    assert bios[0] == ("Ann", f"Bio of {personas[0].id}.") and bios[-1] == ("Ann", f"Bio of {personas[-1].id}.")


def test_optional_op_refs_are_required_strings_in_the_answer_schema():
    from anthropic import transform_schema

    from modal_app.claude import REQUIRED_REFS, required_refs, unroll
    from modal_app.schema import RewriteOutput

    schema = required_refs(unroll(transform_schema(RewriteOutput)))
    bodies = [b for b in schema["$defs"].values() if any(k in b.get("properties", {}) for k in REQUIRED_REFS)]
    assert bodies
    for body in bodies:
        for key in REQUIRED_REFS:
            if key in body["properties"]:
                assert body["properties"][key]["type"] == "string"
                assert key in body["required"]


def test_blank_refs_read_back_as_none_and_other_blanks_stay():
    from modal_app.claude import blank_refs_to_none

    answer = {"ops": [{"source_id": "", "friction_id": "f2", "text": ""}]}
    assert blank_refs_to_none(answer) == {"ops": [{"source_id": None, "friction_id": "f2", "text": ""}]}
