"""Full-page screenshots at DPR 1 for the eye-model spike.

    uv run --with playwright python spikes/eyes/shoot.py
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = {
    "secondbrain": "https://www.buildingasecondbrain.com/",
    "basecamp": "https://basecamp.com/",
}
VIEWPORTS = {"desktop": (1440, 900), "mobile": (390, 844)}
OUT = Path(__file__).parent / "pages"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, url in PAGES.items():
            for vp, (w, h) in VIEWPORTS.items():
                page = browser.new_page(
                    viewport={"width": w, "height": h},
                    device_scale_factor=1,
                    is_mobile=vp == "mobile",
                    has_touch=vp == "mobile",
                )
                page.goto(url, wait_until="networkidle", timeout=60_000)
                # Scroll through once so lazy images load, then back to the top.
                page.evaluate(
                    "async () => { for (let y = 0; y < document.body.scrollHeight; y += 600)"
                    " { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); }"
                    " window.scrollTo(0, 0); }"
                )
                page.wait_for_timeout(1500)
                page.screenshot(path=OUT / f"{name}-{vp}.png", full_page=True)
                page.close()
        browser.close()


if __name__ == "__main__":
    main()
