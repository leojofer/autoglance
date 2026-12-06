"""End to end: real Chromium against the local fixture pages."""

import asyncio
import json
import re
from pathlib import Path

import pytest
from PIL import Image

from modal_app.capture import driver
from modal_app.capture.assets import Bundle
from modal_app.capture.driver import CaptureFailed, capture
from modal_app.capture.guard import EgressGuard
from modal_app.schema import Envelope, PageTree

PAGES = Path(__file__).parent / "pages"

EXPECTED_ROLES = {
    "saas": ["header", "hero", "features", "social_proof", "pricing", "faq", "footer"],
    "d2c": ["header", "hero", "features", "social_proof", "faq", "footer"],
}


def run(url: str, out: Path, **kw) -> tuple[list[Envelope], CaptureFailed | None]:
    events: list[Envelope] = []
    try:
        asyncio.run(capture(url, out, events.append, **kw))
    except CaptureFailed as e:
        return events, e
    return events, None


@pytest.fixture(scope="module", params=["saas", "d2c"])
def captured(request, server, tmp_path_factory):
    out = tmp_path_factory.mktemp(request.param)
    events, err = run(f"{server.base}/{request.param}.html", out, allow_hosts=["127.0.0.1"])
    assert err is None
    return request.param, out, events


def nodes(tree: PageTree):
    stack = [n for s in tree.sections for n in s.children]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(n.children)


def test_events_arrive_in_order_and_match_the_log(captured):
    _, out, events = captured
    assert [e.event.t for e in events] == ["page.found", "page.layout", "page.captured"]
    logged = [Envelope.model_validate_json(line) for line in (out / "events.ndjson").read_text().splitlines()]
    assert logged == events
    assert [e.seq for e in logged] == list(range(len(logged)))
    assert events[1].event.blocks


def test_outputs_exist_and_validate(captured):
    _, out, events = captured
    done = events[-1].event
    tree = PageTree.model_validate_json((out / done.tree).read_text())
    assert tree.viewport.w == 1440
    for name, width in ((done.fold, 1440), (done.full, 1440), (done.mobile, 390), (done.thumb, 480)):
        with Image.open(out / name) as im:
            assert im.format == "JPEG" and im.width == width
    with Image.open(out / done.fold) as im:
        assert im.size == (1440, 900)
    assert (out / "snapshot.html").stat().st_size > 0


def test_sections_ctas_and_prices(captured):
    name, out, _ = captured
    tree = PageTree.model_validate_json((out / "tree.json").read_text())
    assert [s.role for s in tree.sections] == EXPECTED_ROLES[name]
    assert tree.meta.primary_cta_ids
    assert tree.meta.prices


def test_every_tree_id_is_stamped_in_the_snapshot(captured):
    _, out, _ = captured
    tree = PageTree.model_validate_json((out / "tree.json").read_text())
    stamped = set(re.findall(r'data-ag-id="(n\d+)"', (out / "snapshot.html").read_text()))
    ids = {n.id for n in nodes(tree)} | {s.id for s in tree.sections}
    assert ids <= stamped


def test_every_style_ref_resolves(captured):
    _, out, _ = captured
    tree = PageTree.model_validate_json((out / "tree.json").read_text())
    t = tree.tokens
    known = {x.id for x in t.colors} | {x.id for x in t.typography} | {x.id for x in t.radii}
    for n in nodes(tree):
        assert {r for r in n.style.model_dump().values() if r} <= known


def test_snapshot_is_static_and_self_contained(captured):
    name, out, _ = captured
    html = (out / "snapshot.html").read_text()
    assert "<script" not in html.lower()
    assert not re.search(r"\son[a-z]+=", html)
    assert not re.search(r"<link[^>]+stylesheet", html)
    assert "border-radius" in html  # stylesheet rules were inlined
    if name == "saas":
        assert re.search(r'url\("http://127\.0\.0\.1:\d+/img/bg\.png"\)', html)
        assert re.search(r'src="http://127\.0\.0\.1:\d+/img/logo\.svg"', html)


def test_bundle_holds_what_the_page_loaded(captured):
    name, out, _ = captured
    bundle = Bundle.load(out)
    html = (out / "snapshot.html").read_text()
    referenced = set(re.findall(r'(?:src="|url\(")(http[^"]+)"', html))
    assert referenced and referenced <= set(bundle.assets), "everything the snapshot names is in the bundle"
    if name == "saas":
        base = re.search(r'src="(http://[^/]+)/img/logo\.svg"', html)[1]
        for file in ("img/logo.svg", "img/bg.png", "styles.css"):
            assert bundle.body(f"{base}/{file}")[0] == (PAGES / file).read_bytes()


def test_video_players_become_posters(server, tmp_path):
    events, err = run(f"{server.base}/video.html", tmp_path, allow_hosts=["127.0.0.1"])
    assert err is None
    tree = PageTree.model_validate_json((tmp_path / "tree.json").read_text())
    videos = [n for n in nodes(tree) if n.role == "video"]
    assert len(videos) == 2
    html = (tmp_path / "snapshot.html").read_text()
    assert "<iframe" not in html and "<video" not in html
    yt, plain = (re.search(rf'<img[^>]*data-ag-id="{v.id}"[^>]*>', html)[0] for v in sorted(videos, key=lambda v: v.box.y))
    assert 'src="https://i.ytimg.com/vi/YOLELC41vtk/hqdefault.jpg"' in yt
    assert "position: absolute" in yt and "width: 100%" in yt, "fills its responsive wrapper"
    assert 'src="data:image/svg+xml,' in plain and "aspect-ratio: 640 / 360" in plain


def test_login_wall(server, tmp_path):
    events, err = run(f"{server.base}/login.html", tmp_path, allow_hosts=["127.0.0.1"])
    assert err and err.code == "login_wall"
    assert events[-1].event.t == "error" and events[-1].event.code == "login_wall"
    assert not (tmp_path / "tree.json").exists()


def test_forbidden_is_blocked(server, tmp_path):
    _, err = run(f"{server.base}/forbidden", tmp_path, allow_hosts=["127.0.0.1"])
    assert err and err.code == "blocked"


def test_unresolvable_domain_is_unreachable(tmp_path):
    events, err = run("http://autoglance-does-not-exist.invalid/", tmp_path)
    assert err and err.code == "unreachable"
    assert [e.event.t for e in events] == ["error"]


def test_navigation_timeout(server, tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "LOAD_TIMEOUT_MS", 1_000)
    _, err = run(f"{server.base}/slow", tmp_path, allow_hosts=["127.0.0.1"])
    assert err and err.code == "timeout"


def test_private_address_is_refused_without_allow(server, tmp_path):
    server.hits.clear()
    _, err = run(f"{server.base}/saas.html", tmp_path)
    assert err and err.code == "unreachable"
    assert server.hits == []


def test_page_cannot_reach_loopback_even_through_a_redirect(server, tmp_path):
    server.hits.clear()
    _, err = run(f"{server.base}/ssrf.html", tmp_path, allow_hosts=["127.0.0.1"])
    assert err is None
    assert "/redirect-to-secret" in server.hits  # the page tried
    assert "/secret" not in server.hits  # the guard stopped it


@pytest.mark.parametrize("target", ["169.254.169.254:80", "127.0.0.1:{port}", "[::1]:{port}"])
def test_guard_refuses_private_addresses(server, target):
    async def probe() -> tuple[bytes, dict[str, str]]:
        async with EgressGuard() as guard:
            host, port = guard.server.removeprefix("http://").split(":")
            r, w = await asyncio.open_connection(host, int(port))
            t = target.format(port=server.port)
            w.write(f"CONNECT {t} HTTP/1.1\r\nHost: {t}\r\n\r\n".encode())
            status = await r.readline()
            w.close()
            return status, guard.refused

    status, refused = asyncio.run(probe())
    assert status.startswith(b"HTTP/1.1 403")
    assert list(refused.values()) == ["private"]


def test_cli_prints_events(server, tmp_path):
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "-m", "modal_app.capture", f"{server.base}/saas.html", "--out", str(tmp_path),
         "--allow-host", "127.0.0.1"],
        capture_output=True, text=True, cwd=Path(__file__).parents[2], timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [line["event"]["t"] for line in lines] == ["page.found", "page.layout", "page.captured"]

    proc = subprocess.run(
        [sys.executable, "-m", "modal_app.capture", f"{server.base}/login.html", "--out", str(tmp_path / "x"),
         "--allow-host", "127.0.0.1"],
        capture_output=True, text=True, cwd=Path(__file__).parents[2], timeout=120,
    )
    assert proc.returncode == 1
    assert json.loads(proc.stdout.splitlines()[-1])["event"]["code"] == "login_wall"


def test_a_display_contents_wrapper_does_not_hide_the_page(server, tmp_path):
    events, err = run(f"{server.base}/contents.html", tmp_path, allow_hosts=["127.0.0.1"])
    assert err is None
    tree = PageTree.model_validate_json((tmp_path / "tree.json").read_text())
    texts = {n.text for n in nodes(tree)}
    assert "Everything lives inside a display: contents wrapper" in texts
    assert "Start free" in texts


def test_the_snapshot_keeps_rules_whose_shorthand_comes_from_var(server, tmp_path):
    from playwright.async_api import async_playwright

    from modal_app.capture.assets import Bundle

    _, err = run(f"{server.base}/shorthand.html", tmp_path, allow_hosts=["127.0.0.1"])
    assert err is None

    async def sizes() -> list[str]:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            ctx = await browser.new_context(viewport={"width": 1440, "height": 900})
            await ctx.route("**/*", Bundle.load(tmp_path).serve)
            page = await ctx.new_page()
            await page.set_content((tmp_path / "snapshot.html").read_text(), wait_until="load")
            out = await page.evaluate("() => ['.title', '.lede'].map(s => getComputedStyle(document.querySelector(s)).fontSize)")
            await browser.close()
            return out

    assert asyncio.run(sizes()) == ["72px", "28px"]
