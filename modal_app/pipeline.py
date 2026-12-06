"""One analysis, spawned per job. The only writer of the job's event log; its
last act is report.json, the folded log, beside the artifacts."""

from __future__ import annotations

from collections.abc import Callable

from modal_app.app import app, artifacts_volume, capture_in_sandbox, events_dict, web_image
from modal_app.artifacts import ArtifactStore, VolumeArtifacts, serve_artifacts
from modal_app.joblog import EventLog, Store, read_after
from modal_app.schema import Envelope, JobDone, JobError, PageCaptured, Report

Capture = Callable[[str, Callable[[Envelope], None]], dict[str, bytes]]

# Stored with the job for render; artifacts.py serves only .jpg and .json.
CONTENT_TYPES = {".jpg": "image/jpeg", ".json": "application/json", ".html": "text/html", ".tar": "application/x-tar"}
PIPELINE_TIMEOUT_S = 300


def run_job(job_id: str, url: str, store: Store, artifacts: ArtifactStore, capture: Capture) -> None:
    log = EventLog(store, job_id)
    captured: list[PageCaptured] = []

    def on_event(env: Envelope) -> None:
        # The capture's own seq is local to it; the log numbers events itself.
        # page.captured names files that exist only once capture returns.
        if env.event.t == "page.captured":
            captured.append(env.event)
        elif not log.ended:
            log.append(env.event)

    try:
        files = capture(url, on_event)
        if not log.ended:
            if not captured:
                raise RuntimeError("capture ended without a result")
            log.append(publish(job_id, captured[0], files, artifacts))
    except Exception as e:
        if not log.ended:
            log.append(JobError(code="internal", message=f"{type(e).__name__}: {e}"[:500]))
    finally:
        report = fold(job_id, url, read_after(store, job_id, -1))
        report_url = artifacts.put(f"{job_id}/report.json", report.model_dump_json().encode(), "application/json")
        if not log.ended:
            log.append(JobDone(report=report_url))


def publish(job_id: str, captured: PageCaptured, files: dict[str, bytes], artifacts: ArtifactStore) -> PageCaptured:
    """Uploads the capture's files and points page.captured at their URLs."""
    urls = {}
    for name, data in files.items():
        if name == "events.ndjson":
            continue
        ext = name[name.rfind("."):]
        urls[name] = artifacts.put(f"{job_id}/{name}", data, CONTENT_TYPES[ext])
    return captured.model_copy(update={field: urls[name] for field, name in captured if field != "t"})


REPORT_FIELDS = {"page.found": "found", "page.layout": "layout", "page.captured": "captured", "error": "error"}


def fold(job_id: str, url: str, events: list[Envelope]) -> Report:
    state = {REPORT_FIELDS[env.event.t]: env.event for env in events if env.event.t in REPORT_FIELDS}
    return Report(id=job_id, url=url, **state)


@app.function(image=web_image, timeout=PIPELINE_TIMEOUT_S, retries=0)
def run(job_id: str, url: str) -> None:
    store = VolumeArtifacts(artifacts_volume, serve_artifacts.get_web_url())
    run_job(job_id, url, events_dict, store, capture_in_sandbox)
