"""Live check of the Claude crowd and rewrite, run inside Modal with the key.

    uv run modal run -m spikes.llm.claude_check --what ping
    uv run modal run -m spikes.llm.claude_check --what steps --n 10
    uv run modal run -m spikes.llm.claude_check --what steps --n 100
    uv run modal run -m spikes.llm.claude_check --what rewrite

Visitor steps use the capture fixture's desktop and mobile tiles, sampled
personas and stub scanpaths; the rewrite uses the rewrite tests' friction.
Writes spikes/llm/claude_<what>.json.
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import modal

from modal_app.app import llm_secret, web_image

app = modal.App("autoglance-llm-check")
image = web_image.add_local_dir("fixtures/capture/buildingasecondbrain", "/fixture").add_local_file("fixtures/capture/buildingasecondbrain/tree.json", "/root/fixtures/capture/buildingasecondbrain/tree.json").add_local_python_source("tests")


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p / 100 * len(xs)))], 2) if xs else None


@app.function(image=image, secrets=[llm_secret], timeout=1800)
def check(what: str, n: int) -> dict:
    import logging

    from modal_app.claude import for_job
    from modal_app.models import claude, crowd_llm, rewrite_llm

    logging.basicConfig(level=logging.WARNING)
    c = claude()
    if what == "ping":
        r = c.client.messages.create(model=c.step_model, max_tokens=16, messages=[{"role": "user", "content": "Say ok."}])
        return {"ok": True, "model": r.model, "text": r.content[0].text if r.content else None, "usage": r.usage.model_dump()}

    if what == "rewrite":
        from modal_app.rewrite.llm import rewrite
        from modal_app.rewrite.prompt import build_prompt
        from modal_app.rewrite.validate import validate
        from tests.rewrite.test_prompt import FRICTION, tree

        llm = rewrite_llm()
        t0 = time.perf_counter()
        with for_job("rewrite") as usage:
            proposed = llm.propose(build_prompt(tree(), FRICTION)).ops
            first = time.perf_counter() - t0
            valid, rejected = validate(proposed, tree())
            final = rewrite(tree(), FRICTION, llm)
        return {"first_call_s": round(first, 1), "total_s": round(time.perf_counter() - t0, 1),
                "proposed": len(proposed), "rejected_first": [r.model_dump() for r in rejected],
                "valid_ops_full_loop": len(final), "ops": [o.model_dump(mode="json") for o in final],
                "usage": usage.__dict__}

    from modal_app.crowd.llm import FakeCrowdLLM
    from modal_app.crowd.sample import sample_crowd
    from modal_app.crowd.visit import VisitPage, personalize, stub_fixations

    page = VisitPage.load(Path("/fixture"))
    personas = sample_crowd(FakeCrowdLLM().infer_audience(page.tree), n, seed=3)
    llm = crowd_llm()

    def one(i):
        p = personas[i]
        device, vh = p.context.device, p.context.viewport.h
        tile = page.tile(device, i % min(3, page.tile_count(device, vh)), vh)
        nodes = page.tree_slice(tile)
        t0 = time.perf_counter()
        try:
            step = llm.step(p, tile.image, personalize(stub_fixations(tile), p, nodes, page), nodes, [])
            return {"ok": True, "latency": time.perf_counter() - t0, "action": step.action.kind,
                    "monologue": step.monologue}
        except Exception as e:  # noqa: BLE001 - count it
            return {"ok": False, "latency": time.perf_counter() - t0, "error": f"{type(e).__name__}: {str(e)[:300]}"}

    t0 = time.perf_counter()
    with for_job("steps") as usage, ThreadPoolExecutor(c.max_concurrency) as pool:
        import contextvars

        # Each task runs in a copy of this thread's context, so its calls count for the job.
        contexts = [contextvars.copy_context() for _ in range(n)]
        results = list(pool.map(lambda i: contexts[i].run(one, i), range(n)))
    wall = time.perf_counter() - t0
    lat = [r["latency"] for r in results if r["ok"]]
    return {"n": n, "concurrency": c.max_concurrency, "wall_s": round(wall, 1), "ok": sum(r["ok"] for r in results),
            "errors": [r["error"] for r in results if not r["ok"]][:5],
            "latency_p50": pct(lat, 50), "latency_p90": pct(lat, 90), "latency_max": pct(lat, 100),
            "actions": {a: sum(r.get("action") == a for r in results) for a in ("scroll", "click", "leave")},
            "samples": [r["monologue"] for r in results if r["ok"]][:5], "usage": usage.__dict__,
            "per_step_usd": round(usage.cost_usd / max(1, n), 6)}


@app.local_entrypoint()
def main(what: str = "ping", n: int = 10):
    out = check.remote(what, n)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if what != "ping":
        name = f"claude_{what}{'_' + str(n) if what == 'steps' else ''}.json"
        Path(__file__).with_name(name).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
