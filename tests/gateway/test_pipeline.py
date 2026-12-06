import json

from modal_app.joblog import read_after
from modal_app.pipeline import run_job
from modal_app.schema import Envelope, JobError, LayoutBlock, PageCaptured, PageFound, PageLayout, Size

FILES = {name: name.encode() for name in ("fold.jpg", "full.jpg", "mobile.jpg", "thumb.jpg", "tree.json", "snapshot.html", "assets.tar", "events.ndjson")}
CAPTURED = PageCaptured(fold="fold.jpg", full="full.jpg", mobile="mobile.jpg", thumb="thumb.jpg", tree="tree.json")
LAYOUT = PageLayout(viewport=Size(w=1440, h=900), page=Size(w=1440, h=3000), blocks=[])


class Memory:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def put(self, key, data, content_type):
        self.files[key] = data
        return f"https://art/{key}"


def fake_capture(events, files=FILES, raises=None):
    def capture(url, emit):
        # The capture numbers its own events; the pipeline must renumber.
        for i, event in enumerate(events):
            emit(Envelope(seq=100 + i, event=event))
        if raises:
            raise raises
        return files

    return capture


def test_a_capture_becomes_found_layout_captured_done_with_public_urls():
    store, art = {}, Memory()
    run_job("j", "https://x.com", store, art, fake_capture([PageFound(title="X"), LAYOUT, CAPTURED]))
    log = read_after(store, "j", -1)
    assert [(e.seq, e.event.t) for e in log] == [(0, "page.found"), (1, "page.layout"), (2, "page.captured"), (3, "done")]
    assert log[2].event.fold == "https://art/j/fold.jpg"
    assert log[2].event.tree == "https://art/j/tree.json"
    assert log[3].event.report == "https://art/j/report.json"
    report = json.loads(art.files["j/report.json"])
    assert report["captured"]["fold"] == "https://art/j/fold.jpg"
    assert "j/events.ndjson" not in art.files
    assert art.files["j/assets.tar"] == b"assets.tar", "stored with the job for render"


def test_a_capture_error_is_the_last_event():
    store, art = {}, Memory()
    error = JobError(code="unreachable", message="DNS")
    run_job("j", "https://x.com", store, art, fake_capture([error], files={}, raises=None))
    log = read_after(store, "j", -1)
    assert [e.event for e in log] == [error]
    assert json.loads(art.files["j/report.json"])["error"]["code"] == "unreachable"


def test_a_crash_appends_one_internal_error():
    store, art = {}, Memory()
    run_job("j", "https://x.com", store, art, fake_capture([PageFound(title="X")], raises=RuntimeError("boom")))
    log = read_after(store, "j", -1)
    assert [e.event.t for e in log] == ["page.found", "error"]
    assert log[-1].event.code == "internal"


def test_a_capture_that_stops_without_a_result_is_an_error():
    store, art = {}, Memory()
    run_job("j", "https://x.com", store, art, fake_capture([PageFound(title="X"), LAYOUT], files={}))
    assert read_after(store, "j", -1)[-1].event.t == "error"
