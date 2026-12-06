"""The embed script in a real browser, on the fixture page as the live site
would serve it: no capture ids, scripts free to run."""

import asyncio
import re
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from modal_app.publish.__main__ import live_html
from modal_app.publish.patch import PageRule, Site, build_patch
from modal_app.publish.script import embed_script
from modal_app.schema import PageTree, RewriteOutput

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "fixtures" / "capture" / "buildingasecondbrain"
OPS = RewriteOutput.model_validate_json((ROOT / "tests" / "rewrite" / "data" / "basb_ops.json").read_text()).ops
HOST = "www.buildingasecondbrain.com"

STATE_JS = """() => ({
  ...window.autoglance,
  h1: document.querySelector('h1').textContent.replace(/\\s+/g, ' ').trim(),
  ctaAfterH1: document.querySelector('h1').nextElementSibling?.textContent.trim() ?? null,
  trust: [...document.querySelectorAll('p')].some((p) => p.textContent === 'Join over 25,000 people who have built a Second Brain'),
  clones: [...document.querySelectorAll('a')].filter((a) => a.textContent.trim() === 'Get the free Quickstart Guide').length,
  leftoverIds: document.querySelectorAll('[data-ag-id]').length,
  hidden: !!document.querySelector('style[data-autoglance]'),
})"""


@pytest.fixture(scope="module")
def site_js() -> str:
    tree = PageTree.model_validate_json((FIXTURE / "tree.json").read_text())
    patch = build_patch("0" * 20, (FIXTURE / "snapshot.html").read_text(), tree, OPS)
    return embed_script(Site(site_id="demo", hosts=[HOST], pages=[PageRule(path="/", patch=patch)]))


def visit(site_js: str, url: str, edit=lambda html: html) -> dict:
    html = edit(live_html((FIXTURE / "snapshot.html").read_text(), "/embed/demo.js"))

    async def serve(route):
        u = route.request.url
        if u.split("?")[0].endswith("/embed/demo.js"):
            return await route.fulfill(content_type="text/javascript", body=site_js)
        if route.request.resource_type == "document":
            return await route.fulfill(content_type="text/html", body=html)
        return await route.abort()

    async def run():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            try:
                ctx = await browser.new_context()
                await ctx.route("**/*", serve)
                page = await ctx.new_page()
                await page.goto(url, wait_until="domcontentloaded")
                await page.wait_for_function("() => window.autoglance && window.autoglance.status !== 'idle'")
                return await page.evaluate(STATE_JS)
            finally:
                await browser.close()

    return asyncio.run(run())


def test_applies_every_op(site_js):
    s = visit(site_js, f"https://{HOST}/")
    assert (s["status"], s["applied"], s["skipped"]) == ("applied", ["o1", "o2", "o3", "o4", "o5", "o6"], [])
    assert s["h1"] == "Organize your digital life and unlock your creative potential"
    assert s["ctaAfterH1"] == "Yes, I want to build my Second Brain"
    assert s["trust"] and s["clones"] == 1
    assert s["leftoverIds"] == 0 and not s["hidden"]


def test_changed_node_skips_only_its_ops(site_js):
    def new_headline(html):
        return re.sub(r"(<h1[^>]*>)[\s\S]*?(</h1>)", r"\1A brand new headline\2", html, count=1)

    s = visit(site_js, f"https://{HOST}/", new_headline)
    assert s["status"] == "partial"
    assert s["applied"] == ["o3", "o4", "o5", "o6"]
    assert [x["op"] for x in s["skipped"]] == ["o1", "o2"]
    assert s["h1"] == "A brand new headline"


@pytest.mark.parametrize(
    ("url", "status"),
    [
        (f"https://{HOST}/?autoglance=off", "off"),
        (f"https://{HOST}/pricing", "no_page"),
        ("https://staging.example.com/", "other_host"),
    ],
)
def test_leaves_other_pages_alone(site_js, url, status):
    s = visit(site_js, url)
    assert (s["status"], s["applied"]) == (status, [])
    assert s["h1"].startswith("A Proven Method") and not s["hidden"]
