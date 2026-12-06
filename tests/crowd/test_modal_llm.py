import json

import httpx
import pytest
from pydantic import ValidationError

from modal_app import models
from modal_app.crowd.llm import FakeCrowdLLM, ModalCrowdLLM
from modal_app.crowd.sample import sample_crowd
from modal_app.crowd.visit import VisitPage
from modal_app.llm import client as llm_client
from modal_app.llm.client import LLMNotReady, ModalLLM, for_job
from modal_app.llm.presets import EFFORT, SERVED_NAME
from modal_app.rewrite.llm import FakeRewriteLLM, ModalRewriteLLM
from modal_app.rewrite.prompt import build_prompt
from modal_app.schema import RewriteOutput, VisitStep
from tests.crowd.test_crowd import CAPTURE
from tests.rewrite.test_llm import GOOD
from tests.rewrite.test_prompt import FRICTION, tree

STEP = {"action": "click", "node_id": "n39", "monologue": "Fine.", "p_convert": 0.4}
USAGE = {"prompt_tokens": 1100, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 1000}}


def reply(payload, usage=None, status=200, finish="stop"):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    body = {"id": "c1", "object": "chat.completion", "model": SERVED_NAME,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
            "usage": usage or USAGE}
    return httpx.Response(status, json=body)


def llm_with(*responses, health=True):
    """A ModalLLM whose server answers chat calls with `responses` in order; records them."""
    queue, seen = list(responses), []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/health":
            return httpx.Response(200 if health else 503)
        seen.append(json.loads(req.content))
        return queue.pop(0)

    llm = ModalLLM("https://srv.modal.run/v1", client=httpx.Client(transport=httpx.MockTransport(handler)),
                   ready_timeout_s=0.1)
    return llm, seen


@pytest.fixture(scope="module")
def page() -> VisitPage:
    return VisitPage.load(CAPTURE)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(llm_client.time, "sleep", lambda s: None)


def visitor_step(llm, page):
    persona = sample_crowd(FakeCrowdLLM().infer_audience(page.tree), 10)[0]
    tile = page.tile("desktop", 0, 900)
    return llm.step(persona, tile.image, [], page.tree_slice(tile), [])


def test_a_step_asks_the_modal_server_without_thinking_and_parses_the_answer(page):
    llm, seen = llm_with(reply(STEP))
    step = visitor_step(ModalCrowdLLM(llm), page)
    assert step == VisitStep(viewport=0, action={"kind": "click", "node_id": "n39"}, monologue="Fine.", p_convert=0.4)
    body = seen[0]
    assert body["model"] == SERVED_NAME
    assert body["chat_template_kwargs"] == EFFORT["crowd"] == {"thinking": False}
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"]["properties"]["action"]["enum"] == ["scroll", "click", "leave"]
    image, nodes, visitor = body["messages"][1]["content"]
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "<page_data>" in nodes["text"] and "Visitor:" in visitor["text"]


def test_an_invalid_answer_is_asked_once_more_and_both_calls_are_counted(page):
    llm, seen = llm_with(reply("{not json"), reply({**STEP, "p_convert": 7}), reply(STEP))
    with pytest.raises(ValidationError):
        visitor_step(ModalCrowdLLM(llm), page)
    assert len(seen) == 2
    assert llm.usage.calls == 2 and llm.usage.retries == 1
    assert llm.usage.input_tokens == 2200 and llm.usage.cached_tokens == 2000 and llm.usage.output_tokens == 100


def test_a_server_error_is_retried_once(page):
    llm, seen = llm_with(httpx.Response(503, text="busy"), reply(STEP))
    assert visitor_step(ModalCrowdLLM(llm), page).p_convert == 0.4
    assert len(seen) == 2 and llm.usage.calls == 1


def test_a_second_server_error_fails_the_call(page):
    llm, _ = llm_with(httpx.Response(503, text="busy"), httpx.Response(500, text="down"))
    with pytest.raises(httpx.HTTPStatusError):
        visitor_step(ModalCrowdLLM(llm), page)


def test_a_server_that_never_gets_healthy_is_reported_not_waited_on_forever(page):
    llm, seen = llm_with(reply(STEP), health=False)
    with pytest.raises(LLMNotReady, match="AUTOGLANCE_LLM_MIN_CONTAINERS=1"):
        visitor_step(ModalCrowdLLM(llm), page)
    assert seen == []


def test_a_job_sums_its_own_calls(page):
    llm, _ = llm_with(reply(STEP), reply(STEP), reply(STEP))
    crowd = ModalCrowdLLM(llm)
    with for_job("job-a") as usage:
        visitor_step(crowd, page)
        visitor_step(crowd, page)
    visitor_step(crowd, page)
    assert usage.calls == 2 and llm.usage.calls == 3
    assert usage.output_tokens == 100


def test_the_audience_thinks_a_little():
    guess = FakeCrowdLLM().infer_audience(tree())
    llm, seen = llm_with(reply(guess.model_dump(mode="json")))
    assert ModalCrowdLLM(llm).infer_audience(tree()) == guess
    assert seen[0]["chat_template_kwargs"] == EFFORT["crowd_think"]


def test_the_rewrite_thinks_at_effort_75_on_its_own_schema():
    llm, seen = llm_with(reply(RewriteOutput(ops=[GOOD]).model_dump(mode="json")))
    prompt = build_prompt(tree(), FRICTION)
    assert ModalRewriteLLM(llm).propose(prompt).ops == [GOOD]
    body = seen[0]
    assert body["chat_template_kwargs"] == EFFORT["rewrite"]
    assert body["response_format"]["json_schema"]["schema"] == prompt.output_schema
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_bios_are_written_in_parallel_chunks():
    personas = sample_crowd(FakeCrowdLLM().infer_audience(tree()), 45)
    answers = [reply({"bios": [{"id": p.id, "name": "Ann", "bio": f"Bio of {p.id}."} for p in personas[i : i + 20]]})
               for i in range(0, 45, 20)]
    llm, seen = llm_with(*answers)
    bios = ModalCrowdLLM(llm).write_bios(personas)
    assert len(seen) == 3
    assert {json.dumps(r["chat_template_kwargs"]) for r in seen} == {json.dumps(EFFORT["crowd"])}
    # Each persona vector carries one age_band: count them per request.
    assert sorted(json.dumps(r["messages"]).count("age_band") for r in seen) == [5, 20, 20]
    assert bios[0] == ("Ann", f"Bio of {personas[0].id}.") and bios[-1] == ("Ann", f"Bio of {personas[-1].id}.")


def test_the_server_url_is_looked_up_by_name_once(monkeypatch):
    lookups = []

    def lookup(ref):
        lookups.append(ref)
        return "https://srv.modal.run/v1"

    monkeypatch.setattr(llm_client, "lookup_url", lookup)
    llm = ModalLLM(cls_ref="autoglance-llm-spike:Server")
    assert llm.url() == llm.url() == "https://srv.modal.run/v1"
    assert lookups == ["autoglance-llm-spike:Server"]


def test_llm_cls_switches_both_models_onto_modal(monkeypatch):
    for key in ("LLM_CLS", "LLM_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    models.llm.cache_clear()
    assert isinstance(models.crowd_llm(), FakeCrowdLLM) and isinstance(models.rewrite_llm(), FakeRewriteLLM)
    models.warm_llm()()  # a no-op on the stand-ins
    monkeypatch.setenv("LLM_CLS", "autoglance-llm-spike:Server")
    models.llm.cache_clear()
    crowd, rewrite = models.crowd_llm(), models.rewrite_llm()
    assert isinstance(crowd, ModalCrowdLLM) and isinstance(rewrite, ModalRewriteLLM)
    assert crowd.llm is rewrite.llm, "one client, one concurrency cap"
    assert crowd.llm.cls_ref == "autoglance-llm-spike:Server" and crowd.llm.base_url is None
    models.llm.cache_clear()
