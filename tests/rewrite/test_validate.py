from pathlib import Path

import pytest

from modal_app.rewrite.apply import apply_to_tree
from modal_app.rewrite.validate import validate
from modal_app.schema import PageTree, RewriteOutput

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "fixtures" / "capture" / "buildingasecondbrain"
OPS = Path(__file__).parent / "data" / "basb_ops.json"


@pytest.fixture(scope="module")
def tree() -> PageTree:
    return PageTree.model_validate_json((FIXTURE / "tree.json").read_text())


def ops(*raw: dict):
    return RewriteOutput.model_validate(
        {"ops": [{"op_id": f"o{i}", "rationale": "test", **r} for i, r in enumerate(raw, 1)]}
    ).ops


def reasons(tree: PageTree, *raw: dict) -> list[str]:
    return [r.reason for r in validate(ops(*raw), tree)[1]]


def test_hand_written_set_is_valid(tree):
    hand = RewriteOutput.model_validate_json(OPS.read_text()).ops
    valid, rejected = validate(hand, tree, require_source=True)
    assert rejected == []
    assert valid == hand


def test_every_subset_of_valid_ops_is_valid(tree):
    hand = RewriteOutput.model_validate_json(OPS.read_text()).ops
    for i in range(len(hand)):
        subset = hand[:i] + hand[i + 1 :]
        assert validate(subset, tree)[1] == []


@pytest.mark.parametrize(
    "raw, reason",
    [
        ({"op": "remove", "id": "n9999"}, "unknown_id"),
        ({"op": "move", "id": "n39", "after_id": "n9999"}, "unknown_id"),
        ({"op": "replace_text", "id": "n55", "text": "x"}, "unknown_id"),  # a section, not a node
        ({"op": "move", "id": "n39", "after_id": "n55"}, "unknown_id"),  # node after a section
        ({"op": "restyle", "id": "n39", "token_refs": {"background": "c99"}}, "off_palette"),
        ({"op": "restyle", "id": "n39", "token_refs": {"background": "t1"}}, "off_palette"),
        ({"op": "restyle", "id": "n39", "token_refs": {}}, "empty_restyle"),
        ({"op": "move", "id": "n35", "after_id": "n36"}, "inside_itself"),
        ({"op": "clone", "id": "n32", "after_id": "n39"}, "inside_itself"),
        ({"op": "move", "id": "n39", "after_id": "n17"}, "interactive_nesting"),  # n17 is inside button n15
        ({"op": "insert", "after_id": "n17", "block": {"role": "link", "text": "x"}}, "interactive_nesting"),
        (
            {"op": "insert", "after_id": "n39", "block": {"role": "button", "children": [{"role": "link", "text": "x"}]}},
            "not_text_leaf",
        ),
        ({"op": "insert", "after_id": "n39", "block": {"role": "group", "children": [
            {"role": "button", "text": "a"}, {"role": "group", "children": []}]}}, "empty_text"),
        ({"op": "replace_text", "id": "n36", "text": "   "}, "empty_text"),
        ({"op": "replace_text", "id": "n39", "text": "Yes " * 40}, "text_too_long"),
        ({"op": "clone", "id": "n39", "after_id": "n180", "overrides": {"text": "Go " * 60}}, "text_too_long"),
        ({"op": "replace_text", "id": "n35", "text": "x"}, "not_text_leaf"),
        ({"op": "replace_text", "id": "n119", "text": "x"}, "not_text_leaf"),  # an image
        ({"op": "insert", "after_id": "n39", "block": {"role": "price", "text": "$9"}}, "unknown_role"),
        ({"op": "insert", "after_id": "n39", "block": {"role": "paragraph", "like": "n36", "text": "x"}}, "unknown_role"),
        (
            {"op": "insert", "after_id": "n39", "block": {"role": "button", "text": "Go", "href": "https://evil.example"}},
            "unknown_href",
        ),
    ],
)
def test_rejects(tree, raw, reason):
    assert reasons(tree, raw) == [reason]


@pytest.mark.parametrize(
    "source_id, reason",
    [
        ("nng-how-users-read", None),
        ("made-up-2024", "unknown_source"),
        ("fitts-1954", "unfit_source"),  # a reaction-time law says nothing about wording
    ],
)
def test_a_cited_source_must_exist_and_back_the_op(tree, source_id, reason):
    raw = {"op": "replace_text", "id": "n36", "text": "New headline", "source_id": source_id}
    assert reasons(tree, raw) == ([reason] if reason else [])


def test_a_source_is_required_only_when_asked(tree):
    uncited = ops({"op": "replace_text", "id": "n36", "text": "New headline"})
    assert validate(uncited, tree)[1] == []
    assert [r.reason for r in validate(uncited, tree, require_source=True)[1]] == ["missing_source"]


def test_rejection_names_the_op(tree):
    _, rejected = validate(ops({"op": "remove", "id": "n9999"}), tree)
    assert rejected[0].op_id == "o1"
    assert "n9999" in rejected[0].detail


def test_duplicate_op_id(tree):
    a, b = ops({"op": "remove", "id": "n5"}, {"op": "remove", "id": "n47"})
    b = b.model_copy(update={"op_id": a.op_id})
    valid, rejected = validate([a, b], tree)
    assert valid == [a]
    assert [r.reason for r in rejected] == ["duplicate_op_id"]


def test_reference_to_removed_node(tree):
    # n36 lives inside n35; removing n35 takes n36 with it, wherever the remove sits.
    assert reasons(
        tree,
        {"op": "replace_text", "id": "n36", "text": "New headline"},
        {"op": "remove", "id": "n35"},
        {"op": "move", "id": "n209", "after_id": "n36"},
    ) == ["removed_id", "removed_id"]


def test_removing_the_last_primary_cta(tree):
    assert tree.meta.primary_cta_ids == ["n39", "n103", "n252"]
    valid, rejected = validate(
        ops({"op": "remove", "id": "n39"}, {"op": "remove", "id": "n103"}, {"op": "remove", "id": "n252"}), tree
    )
    assert [op.op_id for op in valid] == ["o1", "o2"]
    assert [(r.op_id, r.reason) for r in rejected] == [("o3", "removes_primary_cta")]


def test_conflicting_ops_on_one_node(tree):
    assert reasons(
        tree,
        {"op": "replace_text", "id": "n36", "text": "One"},
        {"op": "replace_text", "id": "n36", "text": "Two"},
        {"op": "move", "id": "n39", "after_id": "n36"},
        {"op": "move", "id": "n39", "after_id": "n37"},
        {"op": "restyle", "id": "n36", "token_refs": {"color": "c4"}},  # a different aspect: fine
    ) == ["conflict", "conflict"]


def test_sections_reorder(tree):
    raw = {"op": "move", "id": "n175", "after_id": "n32"}
    assert reasons(tree, raw) == []
    improved = apply_to_tree(tree, ops(raw))
    assert [s.id for s in improved.sections][:3] == ["n1", "n32", "n175"]


def test_apply_to_tree(tree):
    hand = RewriteOutput.model_validate_json(OPS.read_text()).ops
    improved = apply_to_tree(tree, hand)
    by_section = {s.id: s for s in improved.sections}

    hero_text = by_section["n32"].children[0].children[0]
    assert [n.id for n in hero_text.children] == ["n36", "n39", "n5000", "n37"]
    assert hero_text.children[0].text == "Organize your digital life and unlock your creative potential"
    assert hero_text.children[1].style.typography == "t11"
    assert hero_text.children[2].tag == "p" and hero_text.children[2].role == "paragraph"

    social = [n.id for n in by_section["n175"].children]
    assert social[social.index("n180") + 1] == "n6000"
    clone = by_section["n175"].children[social.index("n6000")]
    assert clone.text == "Get the free Quickstart Guide"
    assert clone.style.typography == "t5", "a clone copies the original, not the restyled node"

    assert [n.id for n in by_section["n1"].children] == ["n6"]
    # The input tree is untouched.
    assert tree.sections[0].children[0].id == "n1"
