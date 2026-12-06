from modal_app.joblog import CHUNK, EventLog, read_after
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
    assert writes == [("job", "chunk", 0), ("job", "head"), ("job", "chunk", 0), ("job", "head")]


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


def test_a_long_log_written_by_restarted_writers_reads_back_whole_and_from_any_point():
    store: dict = {}
    n = CHUNK * 3 + 5
    for i in range(n):
        log = EventLog(store, "job") if i % 7 == 0 else log
        log.append(PageFound(title=str(i)))
    assert [e.event.title for e in read_after(store, "job", -1)] == [str(i) for i in range(n)]
    assert [e.seq for e in read_after(store, "job", CHUNK - 1)] == list(range(CHUNK, n))


def test_replaying_a_full_job_takes_a_few_reads():
    reads = []

    class Counting(dict):
        def get(self, key, default=None):
            reads.append(key)
            return super().get(key, default)

    store = Counting()
    log = EventLog(store, "job")
    for _ in range(110):
        log.append(PageFound(title="x"))
    reads.clear()
    assert len(read_after(store, "job", -1)) == 110
    assert len(reads) <= 1 + 110 // CHUNK + 1


def test_batches_of_any_size_across_chunk_edges_read_back_in_order():
    store: dict = {}
    log = EventLog(store, "job")
    titles = iter(str(i) for i in range(1000))
    for size in (1, CHUNK - 1, CHUNK, 3, CHUNK * 2 + 1, 1):
        envs = log.extend([PageFound(title=next(titles)) for _ in range(size)])
        assert store[("job", "head")] == envs[-1].seq
    n = 1 + CHUNK - 1 + CHUNK + 3 + CHUNK * 2 + 1 + 1
    assert [e.event.title for e in read_after(store, "job", -1)] == [str(i) for i in range(n)]
