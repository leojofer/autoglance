"""Apply ops to a capture's DOM snapshot and screenshot the result.

`render` is a pure function of (snapshot, tree, ops): accept/discard calls it
again with the kept subset, no model involved."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from playwright.async_api import async_playwright

from modal_app.capture.assets import Bundle
from modal_app.capture.driver import MOBILE, VIEWPORT, _full_shot, _quietly
from modal_app.render.plan import compile_plan
from modal_app.rewrite.apply import apply_to_tree
from modal_app.rewrite.validate import validate
from modal_app.schema import Box, Op, PageTree

APPLY_JS = (Path(__file__).parent / "apply.js").read_text()
LOAD_TIMEOUT_S = 20
OUTPUT_FILES = ("fold.jpg", "full.jpg", "mobile.jpg", "snapshot.html", "tree.json")


class InvalidOps(ValueError):
    pass


async def render(
    snapshot_html: str,
    tree: PageTree,
    ops: Sequence[Op],
    out_dir: Path | str,
    *,
    assets: Bundle | None = None,
    network: bool = False,
) -> PageTree:
    """Write OUTPUT_FILES to `out_dir` and return the improved tree, its boxes
    measured in the rendered page.

    With `network` off, the snapshot's requests are answered from `assets`,
    the capture's bundle, and every other request is refused. Only turn
    `network` on where egress is already limited to the public internet, or
    for local fixtures."""
    _, rejected = validate(ops, tree)
    if rejected:
        raise InvalidOps("; ".join(f"{r.op_id}: {r.reason} ({r.detail})" for r in rejected))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    plan = compile_plan(tree, ops)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            ctx = await browser.new_context(
                viewport={"width": int(VIEWPORT.w), "height": int(VIEWPORT.h)},
                service_workers="block",
            )
            if not network:
                await ctx.route("**/*", (assets or Bundle()).serve)
            page = await ctx.new_page()
            await _quietly(page.set_content(snapshot_html, wait_until="load"), LOAD_TIMEOUT_S)
            measured = await page.evaluate(APPLY_JS, plan)
            await _quietly(page.evaluate("() => document.fonts.ready.then(() => true)"), 5)
            await page.wait_for_timeout(200)

            html = await page.evaluate("() => '<!doctype html>\\n' + document.documentElement.outerHTML")
            (out / "snapshot.html").write_text(html)
            await page.screenshot(path=out / "fold.jpg", type="jpeg", quality=75)
            await _full_shot(page, out / "full.jpg", VIEWPORT.w, measured["page"]["h"])
            await page.set_viewport_size({"width": int(MOBILE.w), "height": int(MOBILE.h)})
            await page.wait_for_timeout(300)
            mobile_h = await page.evaluate("() => document.documentElement.scrollHeight")
            await _full_shot(page, out / "mobile.jpg", MOBILE.w, mobile_h)
        finally:
            await browser.close()

    improved = _with_boxes(apply_to_tree(tree, ops), measured["boxes"], measured["page"])
    (out / "tree.json").write_text(improved.model_dump_json())
    return improved


def _with_boxes(tree: PageTree, boxes: dict[str, dict[str, float]], page: dict[str, float]) -> PageTree:
    doc = tree.model_dump()

    def walk(n: dict[str, Any]) -> None:
        if n["id"] in boxes:
            n["box"] = boxes[n["id"]]
        for c in n["children"]:
            walk(c)

    for s in doc["sections"]:
        for b in s["children"]:
            walk(b)
        if s["id"] in boxes and s["id"] not in {b["id"] for b in s["children"]}:
            s["box"] = boxes[s["id"]]
        elif s["children"]:
            s["box"] = _union([Box(**b["box"]) for b in s["children"]]).model_dump()
    doc["page"] = {"w": page["w"], "h": page["h"]}
    return PageTree.model_validate(doc)


def _union(boxes: list[Box]) -> Box:
    x0 = min(b.x for b in boxes)
    y0 = min(b.y for b in boxes)
    x1 = max(b.x + b.w for b in boxes)
    y1 = max(b.y + b.h for b in boxes)
    return Box(x=x0, y=y0, w=x1 - x0, h=y1 - y0)
