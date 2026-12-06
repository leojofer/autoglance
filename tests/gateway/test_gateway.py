import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from modal_app import gateway
from modal_app.gateway import create_app, parse_target_url, sign
from modal_app.joblog import EventLog
from modal_app.schema import JobDone, PageFound

SECRET = "s3cret"
JOB = "0123456789abcdef0123"


class Harness:
    def __init__(self, finished=False):
        self.events: dict = {}
        self.jobs: dict = {}
        self.spawned: list = []
        self.now = time.time()
        self.client = TestClient(
            create_app(
                events=self.events,
                jobs=self.jobs,
                spawn=lambda job_id, url: self.spawned.append((job_id, url)) or "fc-1",
                finished=lambda call_id: finished,
                secret=SECRET,
                clock=lambda: self.now,
            )
        )

    def request(self, method, path, body=b"", headers=None, ts=None, secret=SECRET):
        ts = str(int(self.now if ts is None else ts))
        signed = {"x-autoglance-timestamp": ts, "x-autoglance-signature": sign(secret, ts, method, path, body)}
        return self.client.request(method, path, content=body, headers={**signed, **(headers or {})})

    def stream(self, path, headers=None):
        """SSE frames of a stream that ends on its own."""
        text = self.request("GET", path, headers=headers).text
        return [f for f in text.split("\n\n") if f]


def seqs(frames):
    return [int(f.split("\n")[0].removeprefix("id: ")) for f in frames if f.startswith("id: ")]


def with_job(h, titles, done=True):
    h.jobs[JOB] = {"url": "https://x.com", "call_id": "fc-1", "created_at": 0}
    log = EventLog(h.events, JOB)
    for t in titles:
        log.append(PageFound(title=t))
    if done:
        log.append(JobDone(report="https://art/r.json"))
    return log


# ---- signing ---------------------------------------------------------------


def test_unsigned_requests_are_rejected():
    h = Harness()
    assert h.client.post("/jobs", json={"url": "https://x.com"}).status_code == 401
    assert h.client.get(f"/jobs/{JOB}/events").status_code == 401


def test_a_wrong_secret_or_tampered_body_is_rejected():
    h = Harness()
    assert h.request("POST", "/jobs", b'{"url":"https://x.com"}', secret="other").status_code == 401
    ts = str(int(h.now))
    headers = {"x-autoglance-timestamp": ts, "x-autoglance-signature": sign(SECRET, ts, "POST", "/jobs", b'{"url":"https://a.com"}')}
    assert h.client.post("/jobs", content=b'{"url":"https://b.com"}', headers=headers).status_code == 401


def test_stale_timestamps_are_rejected():
    h = Harness()
    assert h.request("POST", "/jobs", b'{"url":"https://x.com"}', ts=h.now - 120).status_code == 401
    assert h.request("POST", "/jobs", b'{"url":"https://x.com"}', ts=h.now + 120).status_code == 401


def test_the_query_is_part_of_the_signature():
    h = Harness()
    with_job(h, ["a", "b"])
    ts = str(int(h.now))
    headers = {"x-autoglance-timestamp": ts, "x-autoglance-signature": sign(SECRET, ts, "GET", f"/jobs/{JOB}/events?after=0", b"")}
    assert h.client.get(f"/jobs/{JOB}/events?after=-1", headers=headers).status_code == 401


# ---- jobs --------------------------------------------------------------------


def test_create_spawns_the_pipeline_and_records_the_job():
    h = Harness()
    response = h.request("POST", "/jobs", json.dumps({"url": "https://linear.app"}).encode())
    assert response.status_code == 201
    job_id = response.json()["id"]
    assert h.spawned == [(job_id, "https://linear.app")]
    assert h.jobs[job_id]["call_id"] == "fc-1"


@pytest.mark.parametrize("body", [b"nope", b"{}", b'{"url":"ftp://x.com"}', b'{"url":"http://localhost:8000"}', b'{"url":"http://10.0.0.1"}'])
def test_create_rejects_bad_input(body):
    h = Harness()
    assert h.request("POST", "/jobs", body).status_code == 400
    assert h.spawned == []


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://linear.app", True),
        ("http://www.ridge.com/path?q=1", True),
        ("https://8.8.8.8/", True),
        ("javascript:alert(1)", False),
        ("https://user:pw@x.com", False),
        ("http://intranet", False),
        ("http://printer.local", False),
        ("http://127.0.0.1", False),
        ("http://169.254.169.254/latest", False),
        ("http://[::1]/", False),
        ("http://[::ffff:127.0.0.1]/", False),
        ("http://[fd00::1]/", False),
        ("https://x.com:99999", False),
    ],
)
def test_target_urls(url, ok):
    assert (parse_target_url(url) is not None) == ok


# ---- events -----------------------------------------------------------------


def test_unknown_jobs_are_404():
    h = Harness()
    assert h.request("GET", f"/jobs/{JOB}/events").status_code == 404
    assert h.request("GET", "/jobs/nope/events").status_code == 404


def test_replays_the_log_with_seq_as_sse_id_and_ends_on_done():
    h = Harness()
    with_job(h, ["a", "b"])
    frames = h.stream(f"/jobs/{JOB}/events")
    assert frames[0] == "retry: 2000"
    assert seqs(frames) == [0, 1, 2]
    assert json.loads(frames[-1].split("data: ")[1])["event"]["t"] == "done"


def test_resumes_after_last_event_id_or_after_query():
    h = Harness()
    with_job(h, ["a", "b", "c"])
    assert seqs(h.stream(f"/jobs/{JOB}/events", headers={"last-event-id": "1"})) == [2, 3]
    assert seqs(h.stream(f"/jobs/{JOB}/events?after=2")) == [3]


def test_follows_appends_as_they_land():
    h = Harness()
    log = with_job(h, ["a"], done=False)

    def later():
        time.sleep(0.4)
        log.append(PageFound(title="b"))
        time.sleep(0.4)
        log.append(JobDone(report="r"))

    threading.Thread(target=later).start()
    assert seqs(h.stream(f"/jobs/{JOB}/events")) == [0, 1, 2]


def test_a_pipeline_that_died_without_a_terminal_event_ends_the_stream_with_an_error(monkeypatch):
    monkeypatch.setattr(gateway, "FINISHED_CHECK_S", 0)
    h = Harness(finished=True)
    with_job(h, ["a"], done=False)
    frames = h.stream(f"/jobs/{JOB}/events")
    assert seqs(frames) == [0, 1]
    assert json.loads(frames[-1].split("data: ")[1])["event"]["code"] == "internal"
