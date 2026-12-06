"""Drive Chromium: load the page, emit events, write the capture outputs."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from PIL import Image
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import APIRequestContext, Page, Playwright, Response, async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeout

from modal_app.capture.assets import BUNDLE_NAME, Recorder
from modal_app.capture.guard import EgressGuard
from modal_app.capture.raw import RawNodes
from modal_app.capture.tree import build_tree, is_login_wall, layout_blocks
from modal_app.schema import (
    Envelope,
    ErrorCode,
    JobError,
    JobEvent,
    PageCaptured,
    PageFound,
    PageLayout,
    PageMeta,
    PageTree,
    Size,
)

HERE = Path(__file__).parent
COLLECT_JS = (HERE / "collect.js").read_text()
SNAPSHOT_JS = (HERE / "snapshot.js").read_text()
DECLUTTER_JS = (HERE / "declutter.js").read_text()
VIDEOS_JS = (HERE / "videos.js").read_text()

VIEWPORT = Size(w=1440, h=900)
MOBILE = Size(w=390, h=844)
LOAD_TIMEOUT_MS = 20_000
IDLE_CAP_MS = 3_000
MAX_SHOT_H = 12_000
THUMB_W = 480
FETCH_TIMEOUT_MS = 4_000
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)
OUTPUTS = PageCaptured(
    fold="fold.jpg", full="full.jpg", mobile="mobile.jpg", thumb="thumb.jpg", tree="tree.json"
)

Emit = Callable[[Envelope], None]


class CaptureFailed(Exception):
    def __init__(self, code: ErrorCode, message: str):
        super().__init__(f"{code}: {message}")
        self.code: ErrorCode = code
        self.message = message


class EventLog:
    """Numbers events from 0, appends them to events.ndjson, forwards them."""

    def __init__(self, path: Path, emit: Emit):
        self._path = path
        self._emit = emit
        self._seq = 0
        path.write_text("")

    def __call__(self, event: JobEvent) -> None:
        env = Envelope(seq=self._seq, event=event)
        self._seq += 1
        with self._path.open("a") as f:
            f.write(env.model_dump_json() + "\n")
        self._emit(env)


async def capture(url: str, out_dir: Path | str, emit: Emit, *, allow_hosts: Iterable[str] = ()) -> PageTree:
    """Capture `url` into `out_dir`. Emits page.found, page.layout and
    page.captured in that order, or one error event and raises CaptureFailed.

    `allow_hosts` exempts host names from the SSRF guard (tests only)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    log = EventLog(out / "events.ndjson", emit)
    try:
        if urlsplit(url).scheme not in ("http", "https"):
            raise CaptureFailed("unreachable", "only http and https URLs can be captured")
        async with EgressGuard(allow_hosts) as guard, async_playwright() as pw:
            return await _capture(pw, guard, url, out, log)
    except CaptureFailed as e:
        log(JobError(code=e.code, message=e.message))
        raise
    except Exception as e:
        log(JobError(code="internal", message=f"{type(e).__name__}: {e}"[:500]))
        raise CaptureFailed("internal", str(e)) from e


async def _capture(pw: Playwright, guard: EgressGuard, url: str, out: Path, log: EventLog) -> PageTree:
    browser = await pw.chromium.launch(
        proxy={"server": guard.server, "bypass": "<-loopback>"},
        args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
    )
    try:
        ctx = await browser.new_context(
            viewport={"width": int(VIEWPORT.w), "height": int(VIEWPORT.h)},
            user_agent=USER_AGENT,
            locale="en-US",
            service_workers="block",
        )
        recorder = Recorder()
        ctx.on("response", recorder.on_response)
        page = await ctx.new_page()
        await _load(page, url, guard)

        title = (await page.title()).strip() or (urlsplit(page.url).hostname or url)
        favicon = await page.evaluate(
            "() => (document.querySelector('link[rel~=\"icon\"]') || {}).href"
            " || new URL('/favicon.ico', location.href).href"
        )
        log(PageFound(title=title, favicon=favicon))

        await _settle(page)
        raw = RawNodes.validate_python(await page.evaluate(COLLECT_JS))
        if is_login_wall(raw):
            raise CaptureFailed("login_wall", "the page is mostly a password form")

        dims = await page.evaluate(
            "() => ({w: document.documentElement.clientWidth,"
            " h: Math.max(document.documentElement.scrollHeight, document.body.scrollHeight),"
            " lang: document.documentElement.lang || null})"
        )
        page_size = Size(w=dims["w"], h=dims["h"])
        meta = PageMeta(url=url, final_url=page.url, title=title, lang=dims["lang"], favicon=favicon)
        tree = build_tree(raw, meta, VIEWPORT, page_size)
        (out / OUTPUTS.tree).write_text(tree.model_dump_json())
        log(PageLayout(viewport=VIEWPORT, page=page_size, blocks=layout_blocks(tree)))

        await _replace_videos(pw, page, guard)

        await page.screenshot(path=out / OUTPUTS.fold, type="jpeg", quality=75)
        await _full_shot(page, out / OUTPUTS.full, VIEWPORT.w, page_size.h)
        with Image.open(out / OUTPUTS.fold) as fold:
            thumb = fold.resize((THUMB_W, round(fold.height * THUMB_W / fold.width)), Image.LANCZOS)
            thumb.save(out / OUTPUTS.thumb, quality=80)

        (out / "snapshot.html").write_text(await _snapshot(pw, page, guard))

        await page.set_viewport_size({"width": int(MOBILE.w), "height": int(MOBILE.h)})
        await _scroll_through(page, settle_ms=1_500)
        await page.evaluate(DECLUTTER_JS)
        mobile_h = await page.evaluate("() => document.documentElement.scrollHeight")
        await _full_shot(page, out / OUTPUTS.mobile, MOBILE.w, mobile_h)

        (out / BUNDLE_NAME).write_bytes((await recorder.done()).to_tar())
        log(OUTPUTS)
        return tree
    finally:
        await browser.close()


# ---- loading --------------------------------------------------------------

CHALLENGE_JS = """() => {
  const t = document.title.toLowerCase();
  const titles = ["just a moment", "attention required", "verify you are human", "are you a robot",
    "pardon our interruption", "request unsuccessful", "access denied", "security check"];
  return titles.some((x) => t.includes(x)) || !!document.querySelector(
    "#challenge-form, #cf-challenge-running, .cf-browser-verification, #px-captcha, " +
    "iframe[src*='captcha-delivery.com'], iframe[src*='challenges.cloudflare.com']");
}"""


async def _load(page: Page, url: str, guard: EgressGuard) -> None:
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=LOAD_TIMEOUT_MS)
    except PlaywrightTimeout:
        raise CaptureFailed("timeout", f"the page did not load within {LOAD_TIMEOUT_MS // 1000} s") from None
    except PlaywrightError as e:
        raise _unreachable(guard, str(e)) from None
    _check_status(resp, guard)
    if await page.evaluate(CHALLENGE_JS):
        # Some challenges clear themselves after a few seconds of JS.
        try:
            await page.wait_for_function(f"!({CHALLENGE_JS})()", timeout=8_000)
            await page.wait_for_load_state("domcontentloaded")
        except PlaywrightTimeout:
            raise CaptureFailed("blocked", "the site showed a bot challenge") from None


def _unreachable(guard: EgressGuard, error: str) -> CaptureFailed:
    reasons = {
        "private": "the address resolves to a non-public network",
        "dns": "the domain does not resolve",
        "connect": "the server refused the connection",
    }
    for reason in guard.refused.values():
        return CaptureFailed("unreachable", reasons.get(reason, reason))
    net = re.search(r"net::ERR_[A-Z_]+", error)
    if net:
        return CaptureFailed("unreachable", net.group(0))
    return CaptureFailed("internal", error[:500])


def _check_status(resp: Response | None, guard: EgressGuard) -> None:
    if resp is None:
        return
    if urlsplit(resp.url).hostname in guard.refused:
        raise _unreachable(guard, "")
    if resp.status in (401, 403, 429):
        raise CaptureFailed("blocked", f"the site answered HTTP {resp.status}")
    if resp.status >= 400:
        raise CaptureFailed("unreachable", f"the site answered HTTP {resp.status}")


async def _quietly(coro: object, timeout_s: float) -> None:
    try:
        await asyncio.wait_for(coro, timeout_s)  # type: ignore[arg-type]
    except (TimeoutError, PlaywrightTimeout, PlaywrightError):
        pass


async def _scroll_through(page: Page, settle_ms: int = 3_000) -> None:
    """Scroll to the bottom in steps so lazy content loads, keep going while
    the page grows, then wait until its height holds still for a second."""
    await page.evaluate(
        """async ([cap, settleMs]) => {
          const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
          const height = () => document.documentElement.scrollHeight;
          const step = innerHeight * 0.8;
          let y = 0;
          const deadline = Date.now() + settleMs;
          for (;;) {
            for (; y < Math.min(height(), cap); y += step) {
              scrollTo(0, y);
              await sleep(150);
            }
            let h = height(), stableSince = Date.now();
            while (Date.now() - stableSince < 1000 && Date.now() < deadline) {
              await sleep(250);
              if (height() !== h) { h = height(); stableSince = Date.now(); }
            }
            if (y >= Math.min(height(), cap) || Date.now() >= deadline) break;
          }
          scrollTo(0, 0);
        }""",
        [MAX_SHOT_H, settle_ms],
    )
    await _quietly(page.evaluate("() => document.fonts.ready.then(() => true)"), 3)
    await page.wait_for_timeout(300)


async def _settle(page: Page) -> None:
    await _quietly(page.wait_for_load_state("networkidle", timeout=IDLE_CAP_MS), IDLE_CAP_MS / 1000 + 0.5)
    await page.evaluate(DECLUTTER_JS)
    await _scroll_through(page)
    # Popups often open on a timer or on scroll.
    await page.evaluate(DECLUTTER_JS)


async def _full_shot(page: Page, path: Path, width: float, height: float) -> None:
    clip = {"x": 0, "y": 0, "width": width, "height": min(height, MAX_SHOT_H)}
    await page.screenshot(path=path, type="jpeg", quality=70, full_page=True, clip=clip)


# ---- videos ---------------------------------------------------------------

VIMEO_OEMBED = "https://vimeo.com/api/oembed.json"


async def _replace_videos(pw: Playwright, page: Page, guard: EgressGuard) -> None:
    """Swap embedded players for still images (see videos.js). YouTube and
    Vimeo get their public thumbnail; the page loads it, so it lands in the
    asset bundle like any other image."""
    found = await page.evaluate(VIDEOS_JS, None)
    if not found:
        return
    posters: dict[str, str | None] = {}
    vimeo = [v for v in found if v["provider"] == "vimeo"]
    for v in found:
        if v["provider"] == "youtube":
            posters[v["key"]] = f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg"
    if vimeo:
        req = await pw.request.new_context(proxy={"server": guard.server}, user_agent=USER_AGENT, timeout=FETCH_TIMEOUT_MS)
        try:
            for v in vimeo:
                posters[v["key"]] = await _vimeo_thumbnail(req, v["id"])
        finally:
            await req.dispose()
    await page.evaluate(VIDEOS_JS, posters)


async def _vimeo_thumbnail(req: APIRequestContext, video_id: str) -> str | None:
    try:
        r = await req.get(VIMEO_OEMBED, params={"url": f"https://vimeo.com/{video_id}", "width": "1280"})
        url = (await r.json()).get("thumbnail_url") if r.ok else None
    except (PlaywrightError, ValueError):
        return None
    return url if isinstance(url, str) and url.startswith("https://") else None


# ---- snapshot -------------------------------------------------------------

CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)([^'\")]+)\1\s*\)")
MAX_FETCHED_SHEETS = 40


async def _snapshot(pw: Playwright, page: Page, guard: EgressGuard) -> str:
    snap = await page.evaluate(SNAPSHOT_JS)
    html: str = snap["html"]
    pending = [p for p in snap["pending"] if p["href"]]
    for p in pending[MAX_FETCHED_SHEETS:]:
        html = html.replace(p["key"], p["fallback"].replace("</style", "<\\/style"), 1)
    pending = pending[:MAX_FETCHED_SHEETS]
    if not pending:
        return html
    req = await pw.request.new_context(proxy={"server": guard.server}, user_agent=USER_AGENT, timeout=FETCH_TIMEOUT_MS)

    async def fetch(href: str) -> str:
        try:
            r = await req.get(href)
            if not r.ok:
                return ""
            css = await r.text()
        except PlaywrightError:
            return ""
        return CSS_URL_RE.sub(
            lambda m: m[0] if m[2].startswith("data:") else f'url("{urljoin(href, m[2])}")', css
        ).replace("</style", "<\\/style")

    try:
        sheets = await asyncio.gather(*(fetch(p["href"]) for p in pending))
    finally:
        await req.dispose()
    for p, css in zip(pending, sheets):
        html = html.replace(p["key"], css or p["fallback"].replace("</style", "<\\/style"), 1)
    return html
