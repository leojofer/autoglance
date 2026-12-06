"""One analysis, spawned per job. The only writer of the job's event log; its
last act is report.json, the folded log, beside the artifacts.

Stages, per ARCHITECTURE.md "The pipeline":
  1 capture → 2 eyes ∥ 3 crowd → 4 visits (streamed) → 5 aggregate → 6 rewrite
  → 7 render (one version per focus, in parallel) → 8 re-visit + score each
  version → the best one is `page.improved`. Any stage failure ends the log with one
  `error` (code internal) naming the stage; events already sent stay.
"""

from __future__ import annotations

import functools
import json
import queue
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import modal

from modal_app.app import ARTIFACTS_MOUNT, app, artifacts_volume, capture_in_sandbox, events_dict, llm_secret, model_env, web_image
from modal_app.artifacts import ArtifactStore, VolumeArtifacts, serve_artifacts
from modal_app.crowd.llm import CrowdLLM
from modal_app.crowd.run import build_crowd
from modal_app.crowd.visit import VisitPage, hero_event, score_visit, visit_one
from modal_app.joblog import EventLog, Store, read_after
from modal_app.claude import for_job
from modal_app.models import EyeModel, Seen, crowd_llm, eye_model, from_table, look, rewrite_llm
from modal_app.render.modal import render_in_sandbox
from modal_app.rewrite.llm import RewriteLLM, rewrite
from modal_app.rewrite.prompt import FOCUSES
from modal_app.rewrite.sources import cited
from modal_app.schema import (
    AttentionMap,
    CrowdMerged,
    CrowdVisit,
    Envelope,
    Fixation,
    JobDone,
    JobError,
    Op,
    PageCaptured,
    PageImproved,
    PageVersion,
    Persona,
    Report,
    Results,
    VersionScored,
    VisitResult,
)
from modal_app.score.aggregate import aggregate, compact
from modal_app.score.grid import fixation_grid
from modal_app.score.stats import page_price, score
from modal_app.score.visits import Visit

Capture = Callable[[str, Callable[[Envelope], None]], dict[str, bytes]]
PathTable = dict[str, list[Fixation]]
"""tile_key → the one scanpath a given visitor follows on that tile."""
Visits = Callable[[VisitPage, str, list[Persona], list[PathTable]], Iterable[tuple[int, VisitResult]]]
"""(page, its file prefix in the job, personas, each one's PathTable) → (persona index, result), in any order."""
Render = Callable[[bytes, bytes, Sequence[Op], bytes | None], dict[str, bytes]]

FLUSH_S = 0.25
"""The gateway polls the log every 0.25 s, so grouping visits this long costs no latency."""
CROWD_SIZE = 100
CROWD_SEED = 0
AFTER = "after"
"""File prefix of the versions' files, before the version's index: after0fold.jpg, after0tree.json, …"""
PIPELINE_TIMEOUT_S = 600
BUDGET_S = {
    # Roughly 3× ARCHITECTURE.md's upper estimate, so slow real models still fit.
    # Eyes measured ~13 s per page warm on an L4, ~20 s more cold (spikes/eyes/README.md).
    "eyes": 90,
    "crowd": 60,
    "visits": 150,
    "rewrite": 120,
    "render": 90,
    "revisit": 180,
}


@dataclass
class Stages:
    """What the pipeline runs on. Modal's are built in `run`; tests pass in-process ones."""

    capture: Capture
    eyes: EyeModel
    crowd: CrowdLLM
    rewrite: RewriteLLM
    visits: Visits
    render: Render
    timings: dict[str, float] = field(default_factory=dict)


class StageFailed(Exception):
    pass


@contextmanager
def stage(name: str, timings: dict[str, float]) -> Iterator[None]:
    start = time.monotonic()
    try:
        yield
    except StageFailed:
        raise
    except Exception as e:
        raise StageFailed(f"{name} failed: {type(e).__name__}: {e}"[:500]) from e
    finally:
        timings[name] = round(time.monotonic() - start, 2)


def run_job(job_id: str, url: str, store: Store, artifacts: ArtifactStore, stages: Stages) -> None:
    log = EventLog(store, job_id)
    captured: list[PageCaptured] = []

    def on_event(env: Envelope) -> None:
        # The capture's own seq is local to it; the log numbers events itself.
        # page.captured names files that exist only once capture returns.
        if env.event.t == "page.captured":
            captured.append(env.event)
        elif not log.ended:
            log.append(env.event)

    started = time.monotonic()
    stop_warming = stages.eyes.warm()
    try:
        with stage("capture", stages.timings):
            files = stages.capture(url, on_event)
            if not log.ended:
                if not captured:
                    raise RuntimeError("capture ended without a result")
                log.append(publish(job_id, captured[0], files, artifacts))
        if not log.ended:
            analyse(job_id, files, log, artifacts, stages)
    except StageFailed as e:
        if not log.ended:
            log.append(JobError(code="internal", message=str(e)))
    except Exception as e:
        if not log.ended:
            log.append(JobError(code="internal", message=f"{type(e).__name__}: {e}"[:500]))
    finally:
        stop_warming()
        stages.timings["total"] = round(time.monotonic() - started, 2)
        print(json.dumps({"job": job_id, "timings_s": stages.timings}))
        report = fold(job_id, url, read_after(store, job_id, -1))
        report_url = artifacts.put_many({f"{job_id}/report.json": report.model_dump_json().encode()})
        if not log.ended:
            log.append(JobDone(report=report_url[f"{job_id}/report.json"]))


def analyse(job_id: str, files: dict[str, bytes], log: EventLog, artifacts: ArtifactStore, stages: Stages) -> None:
    """Stages 2–8 on a captured page."""
    t = stages.timings
    page = VisitPage.of(files["tree.json"], files["full.jpg"], files["mobile.jpg"])
    tree = page.tree
    eyes_sim, crowd_sim = stages.eyes.simulated, stages.crowd.simulated

    with ThreadPoolExecutor(2) as pool:
        eyes_job = pool.submit(timed, t, "eyes", look, page, stages.eyes)
        crowd_job = pool.submit(timed, t, "crowd", build_crowd, tree, stages.crowd, CROWD_SIZE, CROWD_SEED)
        with stage("eyes", {}):
            seen = eyes_job.result(timeout=BUDGET_S["eyes"])
        log.append(AttentionMap(grid=attention_grid(page, seen), simulated=eyes_sim))
        with stage("crowd", {}):
            _, personas, hero = crowd_job.result(timeout=BUDGET_S["crowd"])
    hero_paths = from_table(seen.path(hero.seed, "desktop"))
    log.append(hero_event(hero, page, hero_paths).model_copy(update={"simulated": eyes_sim or crowd_sim}))

    before: list[Visit] = []
    with stage("visits", t):
        tables = [seen.for_persona(p) for p in personas]
        arrivals = within(BUDGET_S["visits"], stages.visits(page, "", personas, tables))
        for batch in batched(arrivals, FLUSH_S):
            events = []
            for i, result in batch:
                visit = score_visit(personas[i], result, page)
                before.append(visit)
                events.append(CrowdVisit(i=i, avatar=personas[i].avatar, segment=personas[i].segment,
                                         fixations=compact(visit.fixations), outcome=visit.outcome,
                                         simulated=eyes_sim or crowd_sim))
            log.extend(events)

    with stage("aggregate", t):
        merged = aggregate(before, tree)
    log.append(CrowdMerged(grid=merged.grid, friction=merged.friction, simulated=eyes_sim or crowd_sim))

    versions = make_versions(job_id, files, tree, merged.friction, log, artifacts, stages)

    with stage("revisit", t), ThreadPoolExecutor(len(versions)) as pool:
        price_before = page_price(tree)

        def revisit(v: Version):
            improved = VisitPage.of(v.files["tree.json"], v.files["full.jpg"], v.files["mobile.jpg"])
            after_seen = look(improved, stages.eyes)
            after_tables = [after_seen.for_persona(p) for p in personas]
            after = [score_visit(personas[i], r, improved)
                     for i, r in within(BUDGET_S["revisit"], stages.visits(improved, v.prefix, personas, after_tables))]
            return score(before, after, op_ids=[op.op_id for op in v.event.ops], price_before=price_before,
                         price_after=page_price(improved.tree), seed=CROWD_SEED)

        scored: dict[int, Results] = {}
        pending = {pool.submit(revisit, v): v for v in versions}
        for done in as_completed(pending):
            v = pending[done]
            scored[v.event.i] = done.result()
            log.append(VersionScored(i=v.event.i, conversion_rate=scored[v.event.i].after.conversion_rate,
                                     delta=scored[v.event.i].delta.conversion_rate,
                                     simulated=eyes_sim or crowd_sim or v.event.simulated))

    # Best conversion wins; on a tie, the earlier version.
    best = max(versions, key=lambda v: (scored[v.event.i].after.conversion_rate, -v.event.i)).event
    log.append(PageImproved(version=best.i, ops=best.ops, fold=best.fold, full=best.full, preview=best.fold,
                            sources=best.sources, simulated=best.simulated))
    log.append(scored[best.i].model_copy(update={"simulated": eyes_sim or crowd_sim or best.simulated}))


@dataclass
class Version:
    event: PageVersion
    files: dict[str, bytes]
    prefix: str
    """Its files' prefix in the job: after0fold.jpg, after0tree.json, …"""


def make_versions(job_id: str, files: dict[str, bytes], tree, friction, log: EventLog, artifacts: ArtifactStore,
                  stages: Stages) -> list[Version]:
    """One version per focus, rewritten and rendered in parallel; each `page.version` is sent as it's ready."""
    t = stages.timings

    def make(i: int) -> Version:
        focus = FOCUSES[i]
        ops = rewrite(tree, friction, stages.rewrite, focus)
        # No valid change: the version is the page, and its numbers say so.
        out = stages.render(files["snapshot.html"], files["tree.json"], ops, files.get("assets.tar")) if ops else files
        prefix = f"{AFTER}{i}"
        urls = artifacts.put_many({f"{job_id}/{prefix}{name}": out[name] for name in VERSION_FILES})
        event = PageVersion(i=i, focus=focus.label, ops=ops, fold=urls[f"{job_id}/{prefix}fold.jpg"],
                            full=urls[f"{job_id}/{prefix}full.jpg"], sources=cited(ops),
                            simulated=stages.rewrite.simulated)
        return Version(event, out, prefix)

    versions: list[Version] = []
    with stage("versions", t), ThreadPoolExecutor(len(FOCUSES)) as pool:
        for done in as_completed([pool.submit(make, i) for i in range(len(FOCUSES))],
                                 timeout=BUDGET_S["rewrite"] + BUDGET_S["render"]):
            versions.append(done.result())
            log.append(versions[-1].event)
    return sorted(versions, key=lambda v: v.event.i)


VERSION_FILES = ("fold.jpg", "full.jpg", "mobile.jpg", "tree.json")


def timed(timings: dict[str, float], name: str, fn: Callable, *args):
    start = time.monotonic()
    try:
        return fn(*args)
    finally:
        timings[name] = round(time.monotonic() - start, 2)


def batched(items: Iterable, every_s: float) -> Iterator[list]:
    """Whatever arrived in each `every_s` window, so a burst of visits costs one
    log write while a slow trickle still streams within `every_s`."""
    q: queue.Queue = queue.Queue()
    END = object()

    def pump() -> None:
        try:
            for item in items:
                q.put(item)
        except BaseException as e:
            q.put(e)
        q.put(END)

    threading.Thread(target=pump, daemon=True).start()
    while True:
        batch: list = [q.get()]
        deadline = time.monotonic() + every_s
        while batch[-1] is not END and not isinstance(batch[-1], BaseException):
            try:
                batch.append(q.get(timeout=max(0.0, deadline - time.monotonic())))
            except queue.Empty:
                break
        last = batch[-1]
        if last is END or isinstance(last, BaseException):
            batch.pop()
        if batch:
            yield batch
        if isinstance(last, BaseException):
            raise last
        if last is END:
            return


def within(budget_s: float, items: Iterable) -> Iterator:
    deadline = time.monotonic() + budget_s
    for item in items:
        yield item
        if time.monotonic() > deadline:
            raise TimeoutError(f"over its {budget_s:.0f} s budget")


def attention_grid(page: VisitPage, seen: Seen):
    """The eye model's density over the desktop tiles, on the page-wide grid."""
    return fixation_grid(seen.density("desktop"), page.tree.page)


def publish(job_id: str, captured: PageCaptured, files: dict[str, bytes], artifacts: ArtifactStore) -> PageCaptured:
    """Uploads the capture's files in one batch and points page.captured at their URLs."""
    urls = artifacts.put_many({f"{job_id}/{name}": data for name, data in files.items() if name != "events.ndjson"})
    return captured.model_copy(update={field: urls[f"{job_id}/{name}"] for field, name in captured if field != "t"})


REPORT_FIELDS = {
    "page.found": "found",
    "page.layout": "layout",
    "page.captured": "captured",
    "attention.map": "attention",
    "crowd.hero": "hero",
    "crowd.merged": "merged",
    "page.improved": "improved",
    "results": "results",
    "error": "error",
}


def fold(job_id: str, url: str, events: list[Envelope]) -> Report:
    state = {REPORT_FIELDS[env.event.t]: env.event for env in events if env.event.t in REPORT_FIELDS}
    def every(t: str) -> list:
        return [env.event for env in events if env.event.t == t]

    return Report(id=job_id, url=url, visits=every("crowd.visit"), versions=every("page.version"),
                  scores=every("version.scored"), **state)


# ---- Modal -------------------------------------------------------------------

VISIT_TIMEOUT_S = 120


_page_lock = threading.Lock()


@functools.lru_cache(maxsize=8)
def _cached_page(job_id: str, prefix: str) -> VisitPage:
    root = Path(ARTIFACTS_MOUNT) / job_id
    names = [f"{prefix}{n}" for n in ("tree.json", "full.jpg", "mobile.jpg")]
    if not all((root / n).exists() for n in names):
        artifacts_volume.reload()
    return VisitPage.of(*((root / n).read_bytes() for n in names))


def _page(job_id: str, prefix: str) -> VisitPage:
    """A job's page from the artifacts volume. Keys are written once per job,
    so a cached page never goes stale; a miss means this container mounted
    the volume before the pipeline committed them. One loader at a time:
    `reload` fails while another input has a volume file open."""
    with _page_lock:
        return _cached_page(job_id, prefix)


@functools.cache
def _crowd_llm() -> CrowdLLM:
    return crowd_llm()


@app.function(
    image=web_image, volumes={ARTIFACTS_MOUNT: artifacts_volume}, timeout=VISIT_TIMEOUT_S, retries=1,
    secrets=[llm_secret],
)
@modal.concurrent(max_inputs=25)
def visit(i: int, persona: Persona, table: PathTable, job_id: str, prefix: str) -> tuple[int, VisitResult]:
    """One visitor's pass over one page. Pure given its inputs: `visit_one`."""
    with for_job(job_id):
        return i, visit_one(persona, _page(job_id, prefix), _crowd_llm(), from_table(table))


def modal_visits(job_id: str) -> Visits:
    def visits(page: VisitPage, prefix: str, personas: list[Persona], tables: list[PathTable]):
        kwargs = {"job_id": job_id, "prefix": prefix}
        return visit.map(range(len(personas)), personas, tables, kwargs=kwargs, order_outputs=False)

    return visits


@app.function(image=web_image, timeout=PIPELINE_TIMEOUT_S, retries=0, secrets=[model_env, llm_secret])
def run(job_id: str, url: str) -> None:
    store = VolumeArtifacts(artifacts_volume, serve_artifacts.get_web_url())
    stages = Stages(
        capture=capture_in_sandbox,
        eyes=eye_model(),
        crowd=crowd_llm(),
        rewrite=rewrite_llm(),
        visits=modal_visits(job_id),
        render=render_in_sandbox,
    )
    with for_job(job_id):
        run_job(job_id, url, events_dict, store, stages)
