from modal_app.joblog import EventLog, read_after
from modal_app.schema import JobDone, JobError, PageFound


def test_appends_number_from_zero_and_read_returns_them_in_order():
    store: dict = {}
    log = EventLog(store, "job")
    for title in "abc":
        log.append(PageFound(title=title))
    assert [(e.seq, e.event.title) for e in read_after(store, "job", -1)] == [(0, "a"), (1, "b"), (2, "c")]


def test_resume_after_n_yields_n_plus_one_onwards():
    store: dict = {}
    log = EventLog(store, "job")
    for title in "abcde":
        log.append(PageFound(title=title))
    assert [e.seq for e in read_after(store, "job", 2)] == [3, 4]
    assert read_after(store, "job", 4) == []
    assert read_after(store, "unknown", -1) == []


def test_head_never_points_past_an_unwritten_entry():
    writes: list = []

    class Recording(dict):
        def __setitem__(self, key, value):
            writes.append(key)
            super().__setitem__(key, value)

    log = EventLog(Recording(), "job")
    log.append(PageFound(title="a"))
    log.append(PageFound(title="b"))
    assert writes == [("job", 0), ("job", "head"), ("job", 1), ("job", "head")]


def test_a_restarted_writer_continues_after_the_head():
    store: dict = {}
    EventLog(store, "job").append(PageFound(title="a"))
    EventLog(store, "job").append(PageFound(title="b"))
    assert [e.seq for e in read_after(store, "job", -1)] == [0, 1]


def test_ended_after_error_or_done():
    log = EventLog({}, "job")
    log.append(PageFound(title="a"))
    assert not log.ended
    log.append(JobError(code="unreachable", message="x"))
    assert log.ended
    log2 = EventLog({}, "job")
    log2.append(JobDone(report="https://r/x"))
    assert log2.ended
