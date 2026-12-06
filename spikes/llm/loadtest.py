"""Load test for modal_app/llm/serve.py. Spends GPU money: one B200:2 container, ~$18/h.

    modal run -m spikes.llm.loadtest

Cold-starts one Server container, then runs, from a CPU client container next to it:
  a1  100 visitor steps fired at once, every screenshot unique (no prefix cache)
  a2  400 visitor steps at concurrency 100, 8 shared viewports, image first (cache-friendly)
  a3  100 visitor steps at once with low-effort thinking
  b   one long JSON-schema rewrite call at effort 75
and writes spikes/llm/results.json. The server scales to zero 5 min after the last request.
"""

import asyncio
import base64
import io
import json
import random
import statistics
import time
from pathlib import Path

import modal

from modal_app.llm.serve import EFFORT, SERVED_NAME, Server, app, image_tokens

client_image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("httpx==0.28.1", "pillow==11.3.0")
    .add_local_python_source("modal_app", "spikes")
)

VIEWPORT = (1440, 900)

PERSONA = (
    "You are Dana, 41, operations manager at a 60-person logistics firm in Leeds. You are on a "
    "laptop between meetings, moderately tech-savvy, skeptical of marketing claims, and you "
    "arrived from a Google search for 'shipment tracking software for small fleets'. Your "
    "patience is low: you leave if the page does not tell you within seconds what it does and "
    "roughly what it costs. You care about integrations with Xero and about not needing IT. "
) * 3

VISITOR_SCHEMA = {
    "type": "object",
    "properties": {
        "thought": {"type": "string"},
        "noticed": {"type": "array", "items": {"type": "string"}},
        "feeling": {"type": "string", "enum": ["interested", "confused", "bored", "skeptical", "convinced"]},
        "action": {"type": "string", "enum": ["scroll", "click", "leave", "convert"]},
        "target": {"type": "string"},
    },
    "required": ["thought", "noticed", "feeling", "action", "target"],
}

REWRITE_SCHEMA = {
    "type": "object",
    "properties": {
        "ops": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": ["replace_text", "move", "remove", "insert"]},
                    "node": {"type": "string"},
                    "value": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["op", "node", "value", "reason"],
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["ops", "summary"],
}


def screenshot(seed: int) -> str:
    """A 1440x900 landing-page-like PNG as a data URL. Same seed, same bytes."""
    from PIL import Image, ImageDraw

    rng = random.Random(seed)
    w, h = VIEWPORT
    img = Image.new("RGB", (w, h), (250, 250, 248))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 72], fill=(20, 24, 40))
    for i, label in enumerate(["Product", "Pricing", "Customers", "Docs", "Sign in"]):
        d.text((700 + i * 130, 28), label, fill=(230, 230, 230))
    d.text((120, 160), f"Track every shipment. Variant {seed}.", fill=(10, 10, 10))
    for line in range(10):
        words = " ".join(rng.choice(["fleet", "realtime", "Xero", "alerts", "drivers", "ETA", "cost"]) for _ in range(12))
        d.text((120, 220 + line * 26), words, fill=(60, 60, 60))
    d.rounded_rectangle([120, 520, 360, 580], radius=10, fill=(rng.randrange(256), 90, 220))
    d.text((150, 542), "Start free trial", fill=(255, 255, 255))
    for col in range(3):
        x = 120 + col * 420
        d.rectangle([x, 640, x + 380, 860], outline=(200, 200, 200), width=2)
        d.text((x + 20, 660), f"Feature {col + 1}", fill=(20, 20, 20))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def visitor_request(image_url: str, step: int, preset: str, image_first: bool) -> dict:
    scanpath = (
        f"Step {step}. Your eyes went: headline 600 ms, hero copy 900 ms, nav 'Pricing' 300 ms, "
        "button 'Start free trial' 400 ms, feature cards 700 ms."
    )
    text = {"type": "text", "text": f"{scanpath}\nReact as yourself. Reply with JSON only."}
    image = {"type": "image_url", "image_url": {"url": image_url}}
    if image_first:
        messages = [{"role": "user", "content": [image, {"type": "text", "text": PERSONA}, text]}]
    else:
        messages = [{"role": "system", "content": PERSONA}, {"role": "user", "content": [text, image]}]
    return {
        "model": SERVED_NAME,
        "messages": messages,
        "max_tokens": 400 if preset == "crowd" else 1500,
        "temperature": 1.0,
        "response_format": {"type": "json_schema", "json_schema": {"name": "visit", "schema": VISITOR_SCHEMA}},
        "chat_template_kwargs": EFFORT[preset],
        "stream": True,
        "stream_options": {"include_usage": True},
    }


def page_tree(n_nodes: int) -> str:
    rng = random.Random(7)
    nodes = []
    for i in range(n_nodes):
        kind = rng.choice(["h2", "p", "p", "li", "button", "img", "section"])
        text = " ".join(rng.choice(["fleet", "tracking", "realtime", "Xero", "integration", "drivers", "ETA", "cost", "save", "hours", "teams", "simple", "dashboard"]) for _ in range(rng.randrange(4, 40)))
        nodes.append({"id": f"n{i}", "tag": kind, "text": text, "parent": f"n{max(0, i // 5)}"})
    return json.dumps(nodes)


def rewrite_request() -> dict:
    tree = page_tree(700)
    findings = "\n".join(
        f"- {k} of 100 visitors left at viewport {v}: '{r}'"
        for k, v, r in [(31, 1, "no price"), (22, 2, "jargon"), (9, 3, "no Xero proof"), (14, 1, "CTA unclear")]
    )
    return {
        "model": SERVED_NAME,
        "messages": [
            {"role": "system", "content": "You edit landing pages. Change as little as possible. Output edit ops as JSON."},
            {"role": "user", "content": f"Page tree:\n{tree}\n\nCrowd findings:\n{findings}\n\nPropose 10-30 ops."},
        ],
        "max_tokens": 32000,
        "temperature": 1.0,
        "response_format": {"type": "json_schema", "json_schema": {"name": "rewrite", "schema": REWRITE_SCHEMA}},
        "chat_template_kwargs": EFFORT["rewrite"],
        "stream": True,
        "stream_options": {"include_usage": True},
    }


async def one_call(client, url: str, body: dict) -> dict:
    t0 = time.perf_counter()
    ttft = None
    usage = {}
    content = ""
    async with client.stream("POST", f"{url}/v1/chat/completions", json=body) as resp:
        if resp.status_code != 200:
            return {"error": f"{resp.status_code} {(await resp.aread())[:500]!r}", "latency": time.perf_counter() - t0}
        async for line in resp.aiter_lines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[6:])
            if chunk.get("usage"):
                usage = chunk["usage"]
            for choice in chunk.get("choices", []):
                delta = choice.get("delta", {})
                piece = (delta.get("content") or "") + (delta.get("reasoning_content") or delta.get("reasoning") or "")
                if piece and ttft is None:
                    ttft = time.perf_counter() - t0
                content += delta.get("content") or ""
    try:
        json.loads(content)
        valid = True
    except ValueError:
        valid = False
    return {"latency": time.perf_counter() - t0, "ttft": ttft, "usage": usage, "valid_json": valid, "sample": content[:300]}


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p / 100 * len(xs)))], 2) if xs else None


def summarize(name: str, results: list[dict], wall: float, concurrency: int) -> dict:
    ok = [r for r in results if "error" not in r]
    prompt = sum(r["usage"].get("prompt_tokens", 0) for r in ok)
    completion = sum(r["usage"].get("completion_tokens", 0) for r in ok)
    cached = sum((r["usage"].get("prompt_tokens_details") or {}).get("cached_tokens") or 0 for r in ok)
    lat = [r["latency"] for r in ok]
    ttft = [r["ttft"] for r in ok if r["ttft"] is not None]
    return {
        "name": name,
        "requests": len(results),
        "errors": [r["error"] for r in results if "error" in r][:3],
        "error_count": len(results) - len(ok),
        "valid_json": sum(r["valid_json"] for r in ok),
        "concurrency": concurrency,
        "wall_s": round(wall, 1),
        "prompt_tokens": prompt,
        "cached_prompt_tokens": cached,
        "completion_tokens": completion,
        "mean_prompt_tokens": round(prompt / max(1, len(ok))),
        "mean_completion_tokens": round(completion / max(1, len(ok))),
        "requests_per_s": round(len(ok) / wall, 2),
        "prompt_tok_per_s": round(prompt / wall),
        "completion_tok_per_s": round(completion / wall),
        "latency_p50": pct(lat, 50),
        "latency_p90": pct(lat, 90),
        "latency_max": pct(lat, 100),
        "ttft_p50": pct(ttft, 50),
        "ttft_p90": pct(ttft, 90),
        "mean_latency": round(statistics.mean(lat), 2) if lat else None,
        "sample": ok[0]["sample"] if ok else None,
    }


async def run_batch(client, url, bodies, concurrency):
    sem = asyncio.Semaphore(concurrency)

    async def guarded(body):
        async with sem:
            return await one_call(client, url, body)

    t0 = time.perf_counter()
    results = await asyncio.gather(*(guarded(b) for b in bodies))
    return results, time.perf_counter() - t0


@app.function(image=client_image, timeout=75 * 60, cpu=4, memory=8 * 1024)
async def drive(url: str) -> dict:
    import httpx

    out = {"image_tokens_1440x900": image_tokens(*VIEWPORT)}
    async with httpx.AsyncClient(timeout=httpx.Timeout(3600.0), limits=httpx.Limits(max_connections=300)) as client:
        t0 = time.perf_counter()
        while True:
            try:
                if (await client.get(f"{url}/health", timeout=30)).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if time.perf_counter() - t0 > 60 * 60:
                raise TimeoutError("server not healthy after 60 min")
            await asyncio.sleep(5)
        out["cold_start_s"] = round(time.perf_counter() - t0, 1)
        print(f"healthy after {out['cold_start_s']}s")

        warm = await one_call(client, url, visitor_request(screenshot(0), 1, "crowd", False))
        out["warmup"] = warm
        print("warmup", warm)

        shots = {i: screenshot(i) for i in range(1, 9)}
        unique = [visitor_request(screenshot(1000 + i), 1, "crowd", False) for i in range(100)]
        res, wall = await run_batch(client, url, unique, 100)
        out["a1_unique_100"] = summarize("a1 100 at once, unique screenshots", res, wall, 100)
        print(out["a1_unique_100"])

        shared = [visitor_request(shots[1 + i % 8], 1 + i % 8, "crowd", True) for i in range(400)]
        res, wall = await run_batch(client, url, shared, 100)
        out["a2_shared_400"] = summarize("a2 400 at concurrency 100, 8 shared viewports, image first", res, wall, 100)
        print(out["a2_shared_400"])

        think = [visitor_request(screenshot(2000 + i), 1, "crowd_think", False) for i in range(100)]
        res, wall = await run_batch(client, url, think, 100)
        out["a3_think_100"] = summarize("a3 100 at once, thinking effort 10", res, wall, 100)
        print(out["a3_think_100"])

        res, wall = await run_batch(client, url, [rewrite_request()], 1)
        out["b_rewrite"] = summarize("b one rewrite, effort 75, json_schema", res, wall, 1)
        print(out["b_rewrite"])
    return out


@app.local_entrypoint()
def main():
    url = Server().serve.get_web_url()
    print("server", url)
    started = time.time()
    out = drive.remote(url)
    out["client_wall_s"] = round(time.time() - started, 1)
    path = Path(__file__).with_name("results.json")
    path.write_text(json.dumps(out, indent=2))
    print(f"wrote {path}")
