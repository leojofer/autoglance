import json
from pathlib import Path

import pytest

from modal_app.schema import AttentionMap, CrowdMerged, PageTree
from modal_app.score.aggregate import aggregate
from modal_app.score.stats import calibrate, page_price, score
from modal_app.score.synthetic import personas, visit

ROOT = Path(__file__).parents[2]
REAL = PageTree.model_validate_json(
    (ROOT / "fixtures/capture/buildingasecondbrain/tree.json").read_text()
)


def tree_with_cta_at(y: float) -> PageTree:
    box = lambda y, h: {"x": 100, "y": y, "w": 600, "h": h}
    return PageTree.model_validate({
        "meta": {"url": "https://x.test", "final_url": "https://x.test/", "title": "T",
                 "prices": [{"amount": 49, "currency": "USD", "node_id": "n9"}],
                 "primary_cta_ids": ["n8"]},
        "viewport": {"w": 1440, "h": 900},
        "page": {"w": 1440, "h": 5400},
        "tokens": {"colors": [], "typography": [], "radii": [], "spacing": []},
        "sections": [
            {"id": "n1", "role": "hero", "box": box(0, 900), "children": [
                {"id": "n2", "role": "heading", "tag": "h1", "text": "Hi", "box": box(100, 80)},
                {"id": "n3", "role": "image", "tag": "img", "box": box(300, 400)}]},
            {"id": "n4", "role": "features", "box": box(900, 1800), "children": [
                {"id": "n5", "role": "paragraph", "tag": "p", "box": box(1000, 200)},
                {"id": "n6", "role": "heading", "tag": "h2", "box": box(1500, 60)}]},
            {"id": "n7", "role": "pricing", "box": box(2700, 2700), "children": [
                {"id": "n8", "role": "button", "tag": "a", "text": "Buy", "box": box(2900, 56)},
                {"id": "n9", "role": "price", "tag": "span", "text": "$49", "box": box(3000, 40)}]},
        ],
    })


def crowd(tree, quality=1.0, seed=0):
    return [visit(tree, p, quality) for p in personas(seed=seed)]


def test_deterministic_given_seed():
    a, b = crowd(REAL, seed=7), crowd(REAL, seed=7)
    assert a == b
    r = lambda: score(a, crowd(REAL, 1.6, seed=7), op_ids=[], price_before=None,
                      price_after=None, seed=3)
    assert r() == r()
    assert aggregate(a, REAL) == aggregate(b, REAL)


def test_ci_covers_zero_when_pages_match():
    before = crowd(REAL)
    r = score(before, crowd(REAL), op_ids=[], price_before=20, price_after=20)
    for iv in (r.ci.conversion_rate, r.ci.bounce_rate, r.ci.revenue_per_visitor):
        assert iv.lo <= 0 <= iv.hi
    assert r.delta.conversion_rate == 0


def test_ci_excludes_zero_for_a_clearly_better_page():
    r = score(crowd(REAL), crowd(REAL, 2.0), op_ids=["op1"], price_before=20, price_after=20)
    assert r.ci.conversion_rate.lo > 0
    assert r.ci.revenue_per_visitor.lo > 0
    assert r.ci.bounce_rate.hi < 0
    assert r.after.conversion_rate > r.before.conversion_rate


def test_unpaired_crowds_are_refused():
    with pytest.raises(ValueError):
        score(crowd(REAL)[:50], crowd(REAL)[50:], op_ids=[], price_before=None, price_after=None)


def test_revenue_is_null_without_a_price():
    assert page_price(REAL) is None
    r = score(crowd(REAL), crowd(REAL), op_ids=[], price_before=None, price_after=None)
    assert r.before.revenue_per_visitor is None and r.ci.revenue_per_visitor is None
    assert page_price(tree_with_cta_at(2900)) == 49


def test_calibration_shrinks_toward_prior_and_keeps_order():
    assert 0.03 < calibrate(0.30, 0.03) < 0.30
    assert 0.03 > calibrate(0.001, 0.03) > 0.001
    assert calibrate(0.2, 0.05) > calibrate(0.1, 0.05)
    assert calibrate(0.0, 0.05) > 0  # no infinities at the edges


def test_friction_flags_a_cta_below_two_viewports():
    tree = tree_with_cta_at(2900)
    friction = aggregate(crowd(tree), tree).friction
    kinds = {f.kind: f for f in friction}
    assert "cta_unseen" in kinds and kinds["cta_unseen"].node_ids == ["n8"]
    assert kinds["cta_unseen"].share_of_visitors > 0.5
    assert friction[0].kind == "cta_unseen"  # ranked first
    assert "price_unseen" in kinds
    assert [f.id for f in friction] == [f"f{i + 1}" for i in range(len(friction))]
    assert len(friction) <= 6


def test_grid_sums_to_one():
    g = aggregate(crowd(REAL), REAL).grid
    assert len(g.weights) == g.cols * g.rows
    assert sum(g.weights) == pytest.approx(1, abs=1e-3)
    assert g.page == REAL.page


def _bytes(model) -> int:
    return len(model.model_dump_json().encode())


def test_payload_sizes_within_budget():
    visits = crowd(REAL)
    agg = aggregate(visits, REAL)
    assert _bytes(AttentionMap(grid=agg.grid)) < 8_000
    assert _bytes(CrowdMerged(grid=agg.grid, friction=agg.friction)) < 10_000
    for fx in agg.compact:
        assert len(fx) <= 10
        assert len(json.dumps([f.model_dump() for f in fx]).encode()) < 600
    r = score(visits, crowd(REAL, 1.6), op_ids=["op1", "op2"], price_before=20, price_after=20)
    assert _bytes(r) < 1_000
