"""The asset bundle: what capture records is what render can load, byte for
byte, and nothing else loads."""

import asyncio
import tarfile
import io
import json

from playwright.async_api import async_playwright

from modal_app.capture import assets
from modal_app.capture.assets import Bundle

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d4944415478da63f8cfc0f01f0005000201a3e0b2d40000000049454e44ae426082"
)


def test_manifest_round_trips_and_stores_each_body_once():
    b = Bundle()
    assert b.add(["https://a.com/x.png", "https://a.com/redirected.png"], PNG, "image/png")
    assert b.add(["https://cdn.com/same.png"], PNG, "image/png")
    assert b.add(["https://a.com/f.woff2"], b"wOF2font", "font/woff2")

    data = b.to_tar()
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        names = tar.getnames()
        manifest = json.load(tar.extractfile("manifest.json"))
    assert len([n for n in names if n.startswith("files/")]) == 2
    assert manifest["https://a.com/f.woff2"]["type"] == "font/woff2"

    back = Bundle.from_tar(data)
    assert back == b
    assert back.body("https://cdn.com/same.png") == (PNG, "image/png")
    assert back.body("https://a.com/missing.png") is None


def test_caps(monkeypatch):
    monkeypatch.setattr(assets, "MAX_FILE_BYTES", 10)
    monkeypatch.setattr(assets, "MAX_TOTAL_BYTES", 15)
    monkeypatch.setattr(assets, "MAX_COUNT", 2)
    b = Bundle()
    assert not b.add(["https://a.com/big"], b"x" * 11, "image/png"), "per file"
    assert b.add(["https://a.com/1"], b"1" * 8, "image/png")
    assert not b.add(["https://a.com/2"], b"2" * 8, "image/png"), "total"
    assert b.add(["https://a.com/3"], b"3" * 4, "image/png")
    assert not b.add(["https://a.com/4"], b"4", "image/png"), "count"
    assert b.add(["https://a.com/1-again"], b"1" * 8, "image/png"), "a known body costs nothing"
    assert set(b.assets) == {"https://a.com/1", "https://a.com/3", "https://a.com/1-again"}


def test_serve_answers_with_the_exact_bytes_and_aborts_the_rest():
    b = Bundle()
    b.add(["https://site.test/logo.png"], PNG, "image/png")
    b.add(["https://site.test/data.bin"], bytes(range(256)), "application/octet-stream")
    html = """<img id="hit" src="https://site.test/logo.png"><img id="miss" src="https://site.test/other.png">"""

    async def run():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            ctx = await browser.new_context()
            await ctx.route("**/*", Bundle.from_tar(b.to_tar()).serve)
            failed = []
            ctx.on("requestfailed", lambda r: failed.append(r.url))
            page = await ctx.new_page()
            await page.set_content(html, wait_until="load")
            loaded = await page.evaluate(
                "() => ['hit', 'miss'].map((id) => document.getElementById(id).naturalWidth)"
            )
            body = await page.evaluate(
                """() => fetch('https://site.test/data.bin').then((r) => r.arrayBuffer())
                  .then((b) => Array.from(new Uint8Array(b)))"""
            )
            await browser.close()
            return loaded, body, failed

    loaded, body, failed = asyncio.run(run())
    assert loaded == [1, 0]
    assert bytes(body) == bytes(range(256))
    assert failed == ["https://site.test/other.png"]
