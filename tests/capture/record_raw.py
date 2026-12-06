"""Re-record the collector output that test_tree.py builds trees from.

    uv run python tests/capture/record_raw.py
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).parent)]

from playwright.async_api import async_playwright  # noqa: E402

from modal_app.capture.driver import COLLECT_JS, VIEWPORT  # noqa: E402
from conftest import FixtureServer  # noqa: E402

DATA = Path(__file__).parent / "data"


async def main() -> None:
    server = FixtureServer()
    DATA.mkdir(exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": int(VIEWPORT.w), "height": int(VIEWPORT.h)})
        for name in ("saas", "d2c", "login"):
            await page.goto(f"{server.base}/{name}.html")
            raw = await page.evaluate(COLLECT_JS)
            h = await page.evaluate("() => document.documentElement.scrollHeight")
            out = {"page": {"w": VIEWPORT.w, "h": h}, "raw": raw}
            (DATA / f"{name}.raw.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
        await browser.close()
    server.httpd.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
