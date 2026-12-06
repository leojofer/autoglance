from pathlib import Path

import pytest

from modal_app.publish.patch import Anchor, PageRule, Patch, PatchError, Site, _check_block, build_patch, select_ops
from modal_app.publish.script import embed_script
from modal_app.schema import PageTree, Remove, RewriteOutput

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "fixtures" / "capture" / "buildingasecondbrain"
OPS = RewriteOutput.model_validate_json((ROOT / "tests" / "rewrite" / "data" / "basb_ops.json").read_text()).ops
JOB = "0123456789abcdef0123"


def tree() -> PageTree:
    return PageTree.model_validate_json((FIXTURE / "tree.json").read_text())


def snapshot() -> str:
    return (FIXTURE / "snapshot.html").read_text()


def test_patch_carries_one_step_per_op_and_anchors_for_captured_nodes_only():
    p = build_patch(JOB, snapshot(), tree(), OPS)
    assert p.op_ids == ["o1", "o2", "o3", "o4", "o5", "o6"]
    assert [s["op"] for s in p.plan["steps"]] == p.op_ids
    assert "keep" not in p.plan, "the embed script fills keep in from what it finds"
    assert [a.id for a in p.anchors] == ["n1", "n36", "n39", "n124", "n180"]
    assert p.url.startswith("https://www.buildingasecondbrain.com")


def test_select_ops_keeps_analysis_order():
    assert [o.op_id for o in select_ops(OPS, ["o6", "o1"])] == ["o1", "o6"]
    assert len(select_ops(OPS, None)) == 6
    with pytest.raises(PatchError, match="o9"):
        select_ops(OPS, ["o1", "o9"])


def test_ops_that_do_not_validate_are_refused():
    with pytest.raises(PatchError, match="unknown_id"):
        build_patch(JOB, snapshot(), tree(), [Remove(op_id="o1", id="n99999", rationale="x")])
    with pytest.raises(PatchError, match="no ops"):
        build_patch(JOB, snapshot(), tree(), [])


@pytest.mark.parametrize(
    "block",
    [
        {"tag": "script", "href": None, "children": []},
        {"tag": "p", "href": "javascript:alert(1)", "children": []},
        {"tag": "div", "href": None, "children": [{"tag": "iframe", "href": None, "children": []}]},
    ],
)
def test_unsafe_inserts_are_refused(block):
    with pytest.raises(PatchError):
        _check_block(block)


def test_script_stays_one_script_whatever_the_page_text():
    evil = "</script><script>alert(1)</script> "
    patch = Patch(
        job_id=JOB, op_ids=["o1"], url="https://x.com/",
        plan={"steps": [{"k": "text", "id": "n1", "text": evil, "op": "o1"}]},
        anchors=[Anchor(id="n1", tag="h1", path=[("h1", 0)], text_hash="811c9dc5")],
    )
    js = embed_script(Site(site_id="demo", hosts=["x.com"], pages=[PageRule(path="/", patch=patch)]))
    assert "</script" not in js and " " not in js
    assert "/*__SITE__*/" not in js and "/*__APPLY__*/" not in js
    assert "const APPLY = // Runs in the snapshot" in js.replace("\n", " ")
