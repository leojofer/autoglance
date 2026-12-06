import json
from pathlib import Path

import pytest

from modal_app.crowd.llm import FakeCrowdLLM
from modal_app.crowd.visit import VisitPage, visit_one
from modal_app.joblog import read_after
from modal_app.models import StubEyes, from_table
from modal_app.pipeline import Stages, run_job
from modal_app.rewrite.apply import apply_to_tree
from modal_app.rewrite.llm import FakeRewriteLLM
from modal_app.schema import Envelope, JobError, LayoutBlock, PageCaptured, PageFound, PageLayout, PageTree, Size

CAPTURE = Path(__file__).resolve().parents[2] / "fixtures/capture/buildingasecondbrain"
NAMES = ("fold.jpg", "full.jpg", "mobile.jpg", "thumb.jpg", "tree.json", "snapshot.html", "assets.tar", "events.ndjson")
FILES = {name: (CAPTURE / name).read_bytes() for name in NAMES}
CAPTURED = PageCaptured(fold="fold.jpg", full="full.jpg", mobile="mobile.jpg", thumb="thumb.jpg", tree="tree.json")
LAYOUT = PageLayout(viewport=Size(w=1440, h=900), page=Size(w=1440, h=3000), blocks=[])
STEPS = ["page.found", "page.layout", "page.captured", "attention.map", "crowd.hero"]


class Memory:
    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.batches = 0

    def put_many(self, files):
        self.batches += 1
        self.files.update(files)
        return {key: f"https://art/{key}" for key in files}


def fake_capture(events, files=FILES, raises=None):
    def capture(url, emit):
        # The capture numbers its own events; the pipeline must renumber.
        for i, event in enumerate(events):
            emit(Envelope(seq=100 + i, event=event))
        if raises:
            raise raises
        return files

    return capture


def local_visits(page: VisitPage, prefix, personas, tables):
    return ((i, visit_one(p, page, FakeCrowdLLM(), from_table(t))) for i, (p, t) in enumerate(zip(personas, tables)))


def fake_render(snapshot, tree_json, ops, assets):
    """The page's own screenshots, with the ops applied to its tree."""
    tree = apply_to_tree(PageTree.model_validate_json(tree_json), ops)
    return {**{n: FILES[n] for n in ("fold.jpg", "full.jpg", "mobile.jpg")}, "tree.json": tree.model_dump_json().encode()}


def stages(capture, **overrides):
    return Stages(**{
        "capture": capture,
        "eyes": StubEyes(),
        "crowd": FakeCrowdLLM(),
        "rewrite": FakeRewriteLLM(),
        "visits": local_visits,
        "render": fake_render,
        **overrides,
    })


def run(capture, **overrides):
    store, art = {}, Memory()
    run_job("j", "https://x.com", store, art, stages(capture, **overrides))
    return read_after(store, "j", -1), art


@pytest.fixture(scope="module")
def full_run():
    return run(fake_capture([PageFound(title="X"), LAYOUT, CAPTURED]))


def test_a_capture_plays_all_nine_steps_in_order(full_run):
    log, _ = full_run
    kinds = [e.event.t for e in log]
    assert [e.seq for e in log] == list(range(len(log)))
    assert kinds[:5] == STEPS
    assert kinds[5:105] == ["crowd.visit"] * 100
    assert kinds[105] == "crowd.merged"
    assert kinds[106:110] == ["page.version"] * 4
    assert kinds[110:114] == ["version.scored"] * 4
    assert kinds[114:] == ["page.improved", "results", "done"]
    assert sorted(e.event.i for e in log if e.event.t == "crowd.visit") == list(range(100))


def test_each_version_takes_its_own_angle_and_the_best_one_wins(full_run):
    log, _ = full_run
    versions = {e.event.i: e.event for e in log if e.event.t == "page.version"}
    scores = {e.event.i: e.event for e in log if e.event.t == "version.scored"}
    assert sorted(versions) == sorted(scores) == [0, 1, 2, 3]
    assert len({v.focus for v in versions.values()}) == 4
    assert len({tuple(op.model_dump_json() for op in v.ops) for v in versions.values()}) > 1, "versions differ"
    by = {e.event.t: e.event for e in log}
    best = max(scores.values(), key=lambda s: (s.conversion_rate, -s.i))
    assert by["page.improved"].version == best.i
    assert by["page.improved"].ops == versions[best.i].ops
    assert by["results"].after.conversion_rate == best.conversion_rate


def test_events_made_by_stand_in_models_say_so(full_run):
    log, _ = full_run
    for env in log:
        if env.event.t in ("attention.map", "crowd.hero", "crowd.visit", "crowd.merged", "page.version", "version.scored",
                           "page.improved", "results"):
            assert env.event.simulated, env.event.t


def test_captured_and_improved_files_are_uploaded_with_public_urls(full_run):
    log, art = full_run
    by = {e.event.t: e.event for e in log}
    assert by["page.captured"].fold == "https://art/j/fold.jpg"
    i = by["page.improved"].version
    assert by["page.improved"].fold == f"https://art/j/after{i}fold.jpg"
    assert by["page.improved"].preview == by["page.improved"].fold
    assert all(f"j/after{v}tree.json" in art.files for v in range(4)) and "j/assets.tar" in art.files
    assert "j/events.ndjson" not in art.files


def test_results_describe_exactly_the_proposed_ops(full_run):
    log, _ = full_run
    by = {e.event.t: e.event for e in log}
    assert by["results"].op_ids == [op.op_id for op in by["page.improved"].ops]
    assert len(by["page.improved"].ops) >= 2


def test_every_fixation_in_an_event_is_on_the_desktop_page(full_run):
    log, _ = full_run
    tree = PageTree.model_validate_json(FILES["tree.json"])
    fixations = [f for e in log if e.event.t == "crowd.visit" for f in e.event.fixations]
    fixations += next(e.event.scanpath for e in log if e.event.t == "crowd.hero")
    assert fixations
    assert all(0 <= f.x <= tree.page.w and 0 <= f.y <= tree.page.h for f in fixations)
    # Mobile visitors' x spans the desktop width, not 0–390.
    assert max(f.x for f in fixations) > 600


def test_the_report_folds_the_whole_log(full_run):
    log, art = full_run
    report = json.loads(art.files["j/report.json"])
    assert len(report["visits"]) == 100
    assert report["improved"]["fold"].startswith("https://art/j/after")
    assert len(report["versions"]) == len(report["scores"]) == 4
    assert report["results"]["op_ids"]
    assert log[-1].event.report == "https://art/j/report.json"


def test_uploads_are_batched(full_run):
    _, art = full_run
    assert art.batches == 6, "capture files, each version's files, report"


def test_a_capture_error_is_the_last_event():
    error = JobError(code="unreachable", message="DNS")
    log, art = run(fake_capture([error], files={}))
    assert [e.event for e in log] == [error]
    assert json.loads(art.files["j/report.json"])["error"]["code"] == "unreachable"


def test_a_capture_crash_appends_one_internal_error():
    log, _ = run(fake_capture([PageFound(title="X")], raises=RuntimeError("boom")))
    assert [e.event.t for e in log] == ["page.found", "error"]
    assert log[-1].event.code == "internal"
    assert "capture failed" in log[-1].event.message


def test_a_capture_that_stops_without_a_result_is_an_error():
    log, _ = run(fake_capture([PageFound(title="X"), LAYOUT], files={}))
    assert log[-1].event.t == "error"


def test_a_later_stage_failure_keeps_what_was_sent_and_names_the_stage():
    def broken_render(*args):
        raise RuntimeError("sandbox died")

    log, art = run(fake_capture([PageFound(title="X"), LAYOUT, CAPTURED]), render=broken_render)
    kinds = [e.event.t for e in log]
    assert kinds[-2:] == ["crowd.merged", "error"]
    assert log[-1].event.code == "internal"
    assert log[-1].event.message.startswith("versions failed: RuntimeError: sandbox died")
    assert json.loads(art.files["j/report.json"])["merged"] is not None


def test_no_valid_op_still_finishes_with_an_unchanged_page():
    class Nothing:
        simulated = False

        def propose(self, prompt):
            from modal_app.schema import RewriteOutput
            return RewriteOutput(ops=[])

    log, _ = run(fake_capture([PageFound(title="X"), LAYOUT, CAPTURED]), rewrite=Nothing())
    by = {e.event.t: e.event for e in log}
    assert by["page.improved"].ops == [] and not by["page.improved"].simulated
    assert by["results"].delta.conversion_rate == 0
    assert by["results"].simulated, "the crowd was still simulated"


def test_the_deployed_web_image_can_import_every_function_without_playwright():
    """The gateway, pipeline and visit workers run on web_image, which has no browser."""
    import subprocess
    import sys

    code = "import sys; sys.modules['playwright'] = None; import modal_app.deploy"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=Path(__file__).resolve().parents[2])


def test_batched_groups_a_burst_streams_a_trickle_and_raises_what_the_source_raised():
    import time

    from modal_app.pipeline import batched

    assert list(batched(iter(range(5)), 0.2)) == [[0, 1, 2, 3, 4]]

    def trickle():
        yield 1
        time.sleep(0.15)
        yield 2
        raise TimeoutError("late")

    seen = []
    with pytest.raises(TimeoutError):
        for batch in batched(trickle(), 0.05):
            seen.append(batch)
    assert seen == [[1], [2]]


def test_the_eye_model_is_warmed_from_job_start_until_the_end():
    calls = []

    class Eyes(StubEyes):
        def warm(self):
            calls.append("warm")
            return lambda: calls.append("stop")

        def look(self, tiles, n):
            calls.append("look")
            return super().look(tiles, n)

    run(fake_capture([PageFound(title="X"), LAYOUT, CAPTURED]), eyes=Eyes())
    assert calls == ["warm", "look", *["look"] * 4, "stop"], "the page, then each version"
