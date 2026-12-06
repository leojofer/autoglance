"""Render the hand-written op set on the real fixture, offline, and check the
output snapshot by DOM queries: the edits land, and nothing else moves."""

import asyncio
from pathlib import Path

import pytest
from PIL import Image
from playwright.async_api import async_playwright

from modal_app.render.driver import InvalidOps, render
from modal_app.schema import PageTree, RewriteOutput

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "fixtures" / "capture" / "buildingasecondbrain"
OPS = ROOT / "tests" / "rewrite" / "data" / "basb_ops.json"

# Per data-ag-id: tag, trimmed text, nearest identified ancestor, inline style,
# and whether it contains other identified nodes.
DOM_JS = """() => [...document.querySelectorAll('[data-ag-id]')].map((el) => ({
  id: el.getAttribute('data-ag-id'),
  tag: el.tagName.toLowerCase(),
  text: el.textContent.replace(/\\s+/g, ' ').trim(),
  parent: el.parentElement.closest('[data-ag-id]')?.getAttribute('data-ag-id') ?? null,
  prev: el.previousElementSibling?.getAttribute('data-ag-id') ?? null,
  href: el.getAttribute('href'),
  style: el.getAttribute('style') ?? '',
  leaf: !el.querySelector('[data-ag-id]'),
}))"""


def tree() -> PageTree:
    return PageTree.model_validate_json((FIXTURE / "tree.json").read_text())


def hand_ops():
    return RewriteOutput.model_validate_json(OPS.read_text()).ops


def dom(snapshot: Path) -> dict[str, dict]:
    async def run():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            ctx = await browser.new_context()
            await ctx.route("**/*", lambda r: r.abort())
            page = await ctx.new_page()
            await page.set_content(snapshot.read_text(), wait_until="domcontentloaded")
            rows = await page.evaluate(DOM_JS)
            await browser.close()
            return rows

    return {r["id"]: r for r in asyncio.run(run())}


def run_render(ops, out: Path) -> PageTree:
    return asyncio.run(render((FIXTURE / "snapshot.html").read_text(), tree(), ops, out))


@pytest.fixture(scope="module")
def before(tmp_path_factory) -> dict[str, dict]:
    out = tmp_path_factory.mktemp("before")
    run_render([], out)
    return dom(out / "snapshot.html")


@pytest.fixture(scope="module")
def after(tmp_path_factory):
    out = tmp_path_factory.mktemp("after")
    improved = run_render(hand_ops(), out)
    return out, improved, dom(out / "snapshot.html")


def test_unchanged_render_keeps_every_tree_node(before):
    ids = set()
    stack = [*tree().sections]
    while stack:
        n = stack.pop()
        ids.add(n.id)
        stack.extend(n.children)
    assert set(before) == ids


def test_edits_land(after, before):
    _, _, d = after
    assert d["n36"]["text"] == "Organize your digital life and unlock your creative potential"
    assert "n1" not in d and "n4" not in d and "n5" not in d, "the banner and everything in it is gone"

    assert d["n39"]["parent"] == before["n39"]["parent"] == "n35"
    assert d["n39"]["prev"] == "n36"
    assert "border-radius: 100px" in d["n39"]["style"] and "font-size: 20px" in d["n39"]["style"]

    trust = d["n5000"]
    assert (trust["tag"], trust["prev"], trust["parent"]) == ("p", "n39", "n35")
    assert trust["text"] == "Join over 25,000 people who have built a Second Brain"
    assert "color: rgb(96, 99, 132)" in trust["style"], "c8 is #606384"
    assert d["n37"]["prev"] == "n5000"

    clone = d["n6000"]
    assert (clone["prev"], clone["text"]) == ("n180", "Get the free Quickstart Guide")
    assert clone["href"] == before["n39"]["href"]
    assert "border-radius" not in clone["style"], "a clone copies the page as captured"


def test_nothing_else_changes(after, before):
    _, _, d = after
    changed = {"n36", "n39", "n1", "n4", "n5"}
    for id, row in before.items():
        if id in changed or id not in d:
            continue
        for key in ("tag", "parent", "href", "style", "leaf"):
            assert d[id][key] == row[key], f"{id}.{key}"
        if row["leaf"]:
            assert d[id]["text"] == row["text"], f"{id}.text"
    order_before = [i for i in before if i not in changed]
    order_after = [i for i in d if i in before and i not in changed]
    assert order_after == order_before
    assert set(d) - set(before) == {"n5000", "n6000"}
    assert set(before) - set(d) == {"n1", "n4", "n5"}


def test_outputs(after):
    out, improved, _ = after
    for name in ("fold.jpg", "full.jpg", "mobile.jpg", "snapshot.html", "tree.json"):
        assert (out / name).is_file()
    assert Image.open(out / "fold.jpg").size == (1440, 900)
    assert Image.open(out / "mobile.jpg").size[0] == 390
    assert PageTree.model_validate_json((out / "tree.json").read_text()) == improved

    hero = next(s for s in improved.sections if s.id == "n32").children[0].children[0]
    cta, trust, sub = hero.children[1:4]
    assert (cta.id, trust.id, sub.id) == ("n39", "n5000", "n37")
    assert cta.box.y + cta.box.h <= trust.box.y < sub.box.y, "boxes are measured in the rendered page"
    assert trust.box.h > 0


def test_a_subset_re_renders_and_keeps_new_ids(tmp_path):
    ops = [op for op in hand_ops() if op.op_id in ("o5", "o6")]
    run_render(ops, tmp_path)
    d = dom(tmp_path / "snapshot.html")
    assert "n1" not in d
    assert "n6000" in d and "n5000" not in d
    assert d["n36"]["text"].startswith("A Proven Method")


def test_refuses_invalid_ops(tmp_path):
    bad = RewriteOutput.model_validate(
        {"ops": [{"op": "remove", "op_id": "o1", "id": "n9999", "rationale": "x"}]}
    ).ops
    with pytest.raises(InvalidOps, match="unknown_id"):
        run_render(bad, tmp_path)


HERO_MARKUP_JS = """() => {
  const h = document.querySelector('[data-ag-id="n36"]');
  const span = h.querySelector('.hero-highlight-1');
  return { text: h.textContent, highlight: span ? span.textContent : null };
}"""


@pytest.mark.parametrize(
    ("text", "highlight"),
    [
        # The highlighted words survive: the wrapper stays around them.
        ("A Proven Method to Organize Your Notes and Ideas", "A Proven Method"),
        # The edit lies inside the wrapper: the new words take its style.
        ("A Simple Method to Organize Your Digital Life and Unlock Your Creative Potential", "A Simple Method"),
        # The edit crosses out of the wrapper: new words go in plain text.
        ("A Proven Way to Grow", "A Proven "),
        # Nothing of the wrapper's text is left: it goes.
        ("Organize your digital life and unlock your creative potential", None),
    ],
)
def test_replace_text_keeps_inline_markup_around_unchanged_words(tmp_path, text, highlight):
    op = RewriteOutput.model_validate(
        {"ops": [{"op": "replace_text", "op_id": "o1", "id": "n36", "text": text, "rationale": "x"}]}
    ).ops
    run_render(op, tmp_path)

    async def run():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            await page.route("**/*", lambda r: r.abort())
            await page.set_content((tmp_path / "snapshot.html").read_text(), wait_until="domcontentloaded")
            got = await page.evaluate(HERO_MARKUP_JS)
            await browser.close()
            return got

    assert asyncio.run(run()) == {"text": text, "highlight": highlight}
