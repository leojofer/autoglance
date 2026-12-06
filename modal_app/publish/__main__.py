"""Build a site's embed script from a capture and an op set, offline.

    uv run python -m modal_app.publish <capture dir> --ops ops.json --out out/publish \\
        [--site demo] [--path /] [--host example.com] [--shots]

Writes embed.js, plus live.html: the capture's snapshot with every data-ag-id
stripped (what the customer's real page looks like to the script) and the
script tag added. With --shots it also screenshots live.html with the script
off and on (before.jpg, after.jpg), serving the page from the capture's asset
bundle with no other network."""

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

from modal_app.publish.patch import PageRule, PatchError, Site, build_patch, default_hosts
from modal_app.publish.script import embed_script
from modal_app.schema import PageTree, RewriteOutput

LIVE_HOST = "live.autoglance.test"


def live_html(snapshot_html: str, script_src: str) -> str:
    """The snapshot as the live page would serve it: no capture ids, our tag first in <head>."""
    html = re.sub(r'\sdata-ag-id="n\d+"', "", snapshot_html)
    return re.sub(r"<head([^>]*)>", lambda m: f'<head{m[1]}><script src="{script_src}"></script>', html, count=1)


async def shots(out: Path, capture: Path) -> dict:
    from playwright.async_api import async_playwright

    from modal_app.capture.assets import Bundle
    from modal_app.capture.driver import VIEWPORT, _full_shot

    bundle = Bundle.load(capture)
    files = {"/live.html": ("text/html", out / "live.html"), "/embed.js": ("text/javascript", out / "embed.js")}

    async def serve(route):
        path = re.sub(r"^https?://[^/]+", "", route.request.url).split("?")[0]
        if route.request.url.startswith(f"https://{LIVE_HOST}/") and path in files:
            kind, file = files[path]
            return await route.fulfill(status=200, content_type=kind, body=file.read_bytes())
        return await bundle.serve(route)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            ctx = await browser.new_context(viewport={"width": int(VIEWPORT.w), "height": int(VIEWPORT.h)})
            await ctx.route("**/*", serve)
            page = await ctx.new_page()
            state = {}
            for name, query in (("before", "?autoglance=off"), ("after", "")):
                await page.goto(f"https://{LIVE_HOST}/live.html{query}", wait_until="load")
                await page.wait_for_function("() => window.autoglance && !['idle'].includes(window.autoglance.status)")
                await page.wait_for_timeout(300)
                state[name] = await page.evaluate("() => window.autoglance")
                await page.screenshot(path=out / f"{name}.jpg", type="jpeg", quality=80)
                h = await page.evaluate("() => document.documentElement.scrollHeight")
                await _full_shot(page, out / f"{name}_full.jpg", VIEWPORT.w, h)
            return state
        finally:
            await browser.close()


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m modal_app.publish")
    ap.add_argument("capture", type=Path)
    ap.add_argument("--ops", type=Path, required=True, help="a RewriteOutput")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--site", default="demo")
    ap.add_argument("--path", default="/live.html")
    ap.add_argument("--host", action="append", help="host names the script may change; default: the captured host")
    ap.add_argument("--job", default="0" * 20)
    ap.add_argument("--shots", action="store_true", help=f"screenshot live.html as https://{LIVE_HOST}")
    args = ap.parse_args()

    tree = PageTree.model_validate_json((args.capture / "tree.json").read_text())
    ops = RewriteOutput.model_validate_json(args.ops.read_text()).ops
    snapshot = (args.capture / "snapshot.html").read_text()
    try:
        patch = build_patch(args.job, snapshot, tree, ops)
    except PatchError as e:
        print(f"cannot publish: {e}", file=sys.stderr)
        sys.exit(2)
    hosts = args.host or (default_hosts(patch.url) + ([LIVE_HOST] if args.shots else []))
    site = Site(site_id=args.site, hosts=hosts, pages=[PageRule(path=args.path, patch=patch)])
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "embed.js").write_text(embed_script(site))
    (args.out / "live.html").write_text(live_html(snapshot, "/embed.js"))
    print(f"{len(patch.op_ids)} ops, {len(patch.anchors)} anchors -> {args.out}/embed.js", file=sys.stderr)
    if args.shots:
        print(json.dumps(asyncio.run(shots(args.out, args.capture)), indent=1))


if __name__ == "__main__":
    main()
