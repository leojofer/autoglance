"""Run one URL through the deployed gateway and summarise its events.

    uv run modal run -m spikes.llm.live_job --url https://www.buildingasecondbrain.com/

Signs requests inside Modal with the gateway secret, follows the SSE stream to
the end, and prints how many events of each type carried `simulated: true`.
"""

import json
import time

import modal

from modal_app.app import gateway_secret, web_image

app = modal.App("autoglance-live-job")
GATEWAY = "https://jofer-leopold--autoglance-gateway.us-east.modal.run"


@app.function(image=web_image, secrets=[gateway_secret], timeout=900)
def run(url: str) -> dict:
    import os

    import httpx

    from modal_app.gateway import sign

    secret = os.environ["AUTOGLANCE_GATEWAY_SECRET"]

    def headers(method: str, path: str, body: bytes) -> dict:
        ts = str(int(time.time()))
        return {"x-autoglance-timestamp": ts, "x-autoglance-signature": sign(secret, ts, method, path, body),
                "content-type": "application/json"}

    body = json.dumps({"url": url}).encode()
    r = httpx.post(f"{GATEWAY}/jobs", content=body, headers=headers("POST", "/jobs", body), timeout=60)
    r.raise_for_status()
    job_id = r.json()["id"]
    path = f"/jobs/{job_id}/events"
    t0 = time.perf_counter()
    events = []
    with httpx.stream("GET", f"{GATEWAY}{path}", headers=headers("GET", path, b""), timeout=900) as s:
        for line in s.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    by_type: dict[str, dict] = {}
    for e in events:
        ev = e.get("event", e)
        t = ev.get("type", "?")
        row = by_type.setdefault(t, {"n": 0, "simulated": 0})
        row["n"] += 1
        row["simulated"] += bool(ev.get("simulated"))
    samples = [e.get("event", e) for e in events if (e.get("event", e)).get("type") in ("crowd.visit", "rewrite.ops")]
    return {"job_id": job_id, "wall_s": round(time.perf_counter() - t0, 1), "events": len(events), "by_type": by_type,
            "samples": json.dumps(samples[:2])[:1500]}


@app.local_entrypoint()
def main(url: str = "https://www.buildingasecondbrain.com/"):
    print(json.dumps(run.remote(url), indent=2))
