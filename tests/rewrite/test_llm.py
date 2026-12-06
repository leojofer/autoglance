import json

import httpx
import pytest

from modal_app.rewrite.apply import apply_to_tree
from modal_app.llm.client import ModalLLM
from modal_app.rewrite.llm import FakeRewriteLLM, ModalRewriteLLM, rewrite
from modal_app.rewrite.prompt import build_prompt
from modal_app.rewrite.validate import validate
from modal_app.schema import Box, Clone, Move, ReplaceText, RewriteOutput
from tests.rewrite.test_prompt import FRICTION, tree

GOOD = ReplaceText(op_id="o1", id="n36", text="Organize your digital life", rationale="Shorter",
                   source_id="nng-how-users-read")
BAD = ReplaceText(op_id="o2", id="n99999", text="x", rationale="Unknown node", source_id="nng-how-users-read")
UNCITED = ReplaceText(op_id="o3", id="n36", text="Organize your life", rationale="Shorter")


class Scripted:
    simulated = False

    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.prompts = []

    def propose(self, prompt):
        self.prompts.append(prompt)
        return RewriteOutput(ops=self.outputs.pop(0))


def test_a_clean_proposal_is_used_without_a_retry():
    llm = Scripted([GOOD])
    assert rewrite(tree(), FRICTION, llm) == [GOOD]
    assert len(llm.prompts) == 1


def test_rejections_are_fed_back_once_and_the_second_answers_rejects_are_dropped():
    llm = Scripted([GOOD, BAD], [BAD, GOOD])
    assert rewrite(tree(), FRICTION, llm) == [GOOD]
    assert len(llm.prompts) == 2
    assert "<rejections>" in llm.prompts[1].user and "n99999" in llm.prompts[1].user


def test_an_uncited_change_is_sent_back_and_dropped_if_still_uncited():
    llm = Scripted([UNCITED], [UNCITED])
    assert rewrite(tree(), FRICTION, llm) == []
    assert "missing_source" in llm.prompts[1].user


def test_the_modal_client_asks_for_schema_constrained_json():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200)
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        content = RewriteOutput(ops=[GOOD]).model_dump_json()
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    llm = ModalRewriteLLM(ModalLLM("http://llm/v1/", client=httpx.Client(transport=httpx.MockTransport(handler))))
    assert llm.propose(build_prompt(tree(), FRICTION)).ops == [GOOD]
    assert seen["url"] == "http://llm/v1/chat/completions"
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert seen["body"]["messages"][0]["role"] == "system"


def test_the_stand_in_proposes_a_small_valid_set_tied_to_friction():
    ops = FakeRewriteLLM().propose(build_prompt(tree(), FRICTION)).ops
    assert validate(ops, tree(), require_source=True)[1] == []
    by_type = {type(op): op for op in ops}
    assert by_type[ReplaceText].id == "n36" and len(by_type[ReplaceText].text) < 60
    assert by_type[Clone].id == "n39" and by_type[Clone].after_id == "n209"
    assert Move not in by_type, "the CTA is already above the fold"


def test_the_stand_in_moves_a_cta_that_sits_below_the_fold():
    t = tree()
    doc = t.model_dump()
    # Push the hero CTA n39 two viewports down.
    def walk(nodes):
        for n in nodes:
            if n["id"] == "n39":
                n["box"] = Box(x=95, y=2000, w=406, h=56).model_dump()
            walk(n["children"])
    for s in doc["sections"]:
        walk(s["children"])
    t = type(t).model_validate(doc)
    ops = FakeRewriteLLM().propose(build_prompt(t, FRICTION)).ops
    move = next(op for op in ops if isinstance(op, Move))
    assert (move.id, move.after_id) == ("n39", "n36")
    assert validate(ops, t, require_source=True)[1] == []


def test_a_repeated_primary_cta_is_primary_in_the_improved_tree():
    clone = Clone(op_id="o3", id="n39", after_id="n209", rationale="Repeat it")
    improved = apply_to_tree(tree(), [clone])
    assert len(improved.meta.primary_cta_ids) == len(tree().meta.primary_cta_ids) + 1


def _fixture_trees():
    from tests.capture.test_tree import tree_of

    return {"saas": tree_of("saas"), "d2c": tree_of("d2c"), "buildingasecondbrain": tree()}


@pytest.mark.parametrize("name", ["saas", "d2c", "buildingasecondbrain"])
def test_the_stand_in_always_proposes_at_least_two_valid_ops(name):
    t = _fixture_trees()[name]
    ops = FakeRewriteLLM().propose(build_prompt(t, [])).ops
    assert len(ops) >= 2
    assert validate(ops, t, require_source=True)[1] == []
    assert len({op.op_id for op in ops}) == len(ops)
