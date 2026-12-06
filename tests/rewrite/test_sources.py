"""The citation catalogue: every change the rewrite makes can point at one of these."""

from modal_app.rewrite.sources import CATALOGUE, SOURCES, cited
from modal_app.schema import Move, Remove, ReplaceText

OP_KINDS = {"replace_text", "restyle", "move", "clone", "insert", "remove"}


def test_ids_are_unique():
    assert len(SOURCES) == len(CATALOGUE)


def test_every_op_kind_can_be_cited():
    for kind in OP_KINDS:
        assert any(kind in e.backs for e in CATALOGUE), kind


def test_entries_back_only_real_op_kinds_and_link_over_https():
    for e in CATALOGUE:
        assert e.backs and e.backs <= OP_KINDS, e.source.id
        assert e.source.url.startswith("https://"), e.source.id


def test_cited_lists_each_source_once_in_order_of_first_use():
    ops = [
        ReplaceText(op_id="o1", id="n1", text="x", rationale="r", source_id="nng-f-pattern"),
        Move(op_id="o2", id="n2", after_id="n1", rationale="r", source_id="fitts-1954"),
        ReplaceText(op_id="o3", id="n3", text="y", rationale="r", source_id="nng-f-pattern"),
        Remove(op_id="o4", id="n4", rationale="r"),
        Remove(op_id="o5", id="n5", rationale="r", source_id="not-in-the-catalogue"),
    ]
    assert [s.id for s in cited(ops)] == ["nng-f-pattern", "fitts-1954"]
