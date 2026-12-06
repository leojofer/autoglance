import json
from pathlib import Path

import pytest

from modal_app.capture.raw import RawNode, RawNodes
from modal_app.capture.roles import find_price
from modal_app.capture.tree import build_tree, is_login_wall, layout_blocks
from modal_app.schema import Node, PageMeta, PageTree, Size

DATA = Path(__file__).parent / "data"
VIEWPORT = Size(w=1440, h=900)
META = PageMeta(url="https://x.test/", final_url="https://x.test/", title="x")


def recorded(name: str) -> tuple[list[RawNode], Size]:
    d = json.loads((DATA / f"{name}.raw.json").read_text())
    return RawNodes.validate_python(d["raw"]), Size(**d["page"])


def tree_of(name: str) -> PageTree:
    raw, page = recorded(name)
    return build_tree(raw, META, VIEWPORT, page)


def walk(nodes: list[Node]):
    for n in nodes:
        yield n
        yield from walk(n.children)


def all_nodes(tree: PageTree) -> list[Node]:
    return [n for s in tree.sections for n in walk(s.children)]


def raw(id: int, parent: int | None, tag: str, text: str = "", y: float = 0, h: float = 20, **style) -> RawNode:
    return RawNode.model_validate(
        {
            "id": f"n{id}",
            "parent": None if parent is None else f"n{parent}",
            "tag": tag,
            "aria_role": None,
            "text": text,
            "attrs": {},
            "box": {"x": 0, "y": y, "w": 400, "h": h},
            "style": {
                "color": "rgba(0,0,0,1)",
                "background": None,
                "font_family": "Inter, sans-serif",
                "font_size": 16,
                "font_weight": 400,
                "line_height": "normal",
                "radius": "0px",
            }
            | style,
        }
    )


def test_saas_sections_in_order():
    assert [s.role for s in tree_of("saas").sections] == [
        "header", "hero", "features", "social_proof", "pricing", "faq", "footer",
    ]


def test_div_only_page_is_split_by_headings_and_bands():
    assert [s.role for s in tree_of("d2c").sections] == [
        "header", "hero", "features", "social_proof", "faq", "footer",
    ]


def test_prices_are_parsed_with_currency():
    assert [(p.amount, p.currency) for p in tree_of("saas").meta.prices] == [(29, "USD"), (99, "USD")]
    assert [(p.amount, p.currency) for p in tree_of("d2c").meta.prices] == [(49, "EUR")]


def test_primary_cta_is_the_repeated_filled_button():
    tree = tree_of("saas")
    by_id = {n.id: n for n in all_nodes(tree)}
    labels = {by_id[i].text for i in tree.meta.primary_cta_ids}
    hero = tree.sections[1]
    assert labels == {"Start free trial"}
    assert any(n.id in tree.meta.primary_cta_ids for n in walk(hero.children))


def test_ids_are_unique_and_come_from_the_collector():
    for name in ("saas", "d2c"):
        raw_nodes, _ = recorded(name)
        ids = [n.id for n in all_nodes(tree_of(name))]
        assert len(ids) == len(set(ids))
        assert set(ids) <= {r.id for r in raw_nodes}


def test_every_style_ref_resolves_to_a_token():
    for name in ("saas", "d2c"):
        tree = tree_of(name)
        t = tree.tokens
        known = {x.id for x in t.colors} | {x.id for x in t.typography} | {x.id for x in t.radii}
        refs = [r for n in all_nodes(tree) for r in n.style.model_dump().values() if r]
        assert refs and set(refs) <= known


def test_wrappers_collapse_to_their_content():
    nodes = [
        raw(0, None, "body", h=200),
        raw(1, 0, "div", h=100),
        raw(2, 1, "div", h=100),
        raw(3, 2, "p", "Hello there", y=10),
    ]
    tree = build_tree(nodes, META, VIEWPORT, Size(w=1440, h=200))
    assert [(n.id, n.tag) for n in all_nodes(tree)] == [("n3", "p")]


def test_painted_wrapper_survives_collapse():
    nodes = [
        raw(0, None, "body", h=200),
        raw(1, 0, "div", h=100, background="rgba(10,20,30,1)"),
        raw(2, 1, "p", "Banner", y=10),
        raw(3, 0, "p", "Below the banner", y=110),
    ]
    tree = build_tree(nodes, META, VIEWPORT, Size(w=1440, h=200))
    assert [n.id for n in all_nodes(tree)] == ["n1", "n2", "n3"]


def test_near_identical_colors_merge_into_one_token():
    nodes = [
        raw(0, None, "body", h=200),
        raw(1, 0, "p", "one", y=0, color="rgba(91,61,245,1)"),
        raw(2, 0, "p", "two", y=40, color="rgba(92,61,244,1)"),
        raw(3, 0, "p", "three", y=80, color="rgba(0,0,0,1)"),
    ]
    tree = build_tree(nodes, META, VIEWPORT, Size(w=1440, h=200))
    colors = {c.value: c.uses for c in tree.tokens.colors}
    assert colors == {"#5b3df5": 2, "#000000": 1}


@pytest.mark.parametrize(
    "text, expected",
    [
        ("$29/mo", (29.0, "USD")),
        ("€49,00", (49.0, "EUR")),
        ("1.299,00 €", (1299.0, "EUR")),
        ("£1,299", (1299.0, "GBP")),
        ("USD 19.99 per user/month", (19.99, "USD")),
        ("Free shipping on orders over $50", None),
        ("Loved by 4,000 teams", None),
    ],
)
def test_find_price(text, expected):
    assert find_price(text) == expected


def test_login_wall_detection():
    assert is_login_wall(recorded("login")[0])
    assert not is_login_wall(recorded("saas")[0])


def test_sliver_above_the_header_joins_the_header_not_the_hero():
    nodes = [
        raw(0, None, "body", h=1000),
        raw(1, 0, "a", "Skip to content", y=-1, h=30),
        raw(2, 0, "div", "Free shipping this week", y=0, h=40),
        raw(3, 0, "header", y=40, h=57),
        raw(4, 3, "a", "Shop", y=50),
        raw(5, 3, "a", "About", y=50),
        raw(6, 0, "section", y=97, h=600),
        raw(7, 6, "h1", "The wallet", y=200, h=60),
        raw(8, 6, "p", "Holds twelve cards.", y=280),
        raw(9, 0, "footer", y=700, h=300),
        raw(10, 9, "p", "© Ridge", y=720),
        raw(11, 9, "a", "Privacy", y=760),
    ]
    tree = build_tree(nodes, META, VIEWPORT, Size(w=1440, h=1000))
    assert [(s.id, s.role) for s in tree.sections] == [("n1", "header"), ("n6", "hero"), ("n9", "footer")]


@pytest.mark.parametrize("name", ["saas", "d2c"])
def test_layout_blocks_show_content_not_wrappers(name: str):
    tree = tree_of(name)
    blocks = layout_blocks(tree)
    assert blocks and all(b.role != "group" for b in blocks)
    above_fold = [b for b in blocks if b.box.y < VIEWPORT.h]
    assert any(b.role == "heading" for b in above_fold)
