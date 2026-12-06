import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from modal_app.gateway import sign
from modal_app.publish.patch import Site
from modal_app.publish.server import JobFiles, create_app
from modal_app.schema import PageImproved, PageTree, Report, RewriteOutput

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "fixtures" / "capture" / "buildingasecondbrain"
OPS = RewriteOutput.model_validate_json((ROOT / "tests" / "rewrite" / "data" / "basb_ops.json").read_text()).ops
SECRET = "s3cret"
JOB = "0123456789abcdef0123"
UNFINISHED = "fedcba9876543210fedc"


def job_files(improved: bool) -> JobFiles:
    report = Report(id=JOB, url="https://www.buildingasecondbrain.com/")
    if improved:
        report = report.model_copy(update={"improved": PageImproved(ops=OPS, fold="f", full="f", preview="f")})
    return JobFiles(
        report=report,
        snapshot_html=(FIXTURE / "snapshot.html").read_text(),
        tree=PageTree.model_validate_json((FIXTURE / "tree.json").read_text()),
    )


class Harness:
    def __init__(self):
        self.sites: dict = {}
        self.now = time.time()
        jobs = {JOB: job_files(True), UNFINISHED: job_files(False)}
        self.client = TestClient(
            create_app(sites=self.sites, load_job=jobs.get, secret=SECRET, clock=lambda: self.now)
        )

    def request(self, method, path, body=None, secret=SECRET):
        data = b"" if body is None else json.dumps(body).encode()
        ts = str(int(self.now))
        headers = {"x-autoglance-timestamp": ts, "x-autoglance-signature": sign(secret, ts, method, path, data)}
        return self.client.request(method, path, content=data, headers=headers)

    def site(self) -> Site:
        return Site.model_validate_json(self.sites["acme-shop"])


def test_publish_then_serve_the_script():
    h = Harness()
    r = h.request("PUT", "/sites/acme-shop/pages", {"path": "/", "job_id": JOB, "op_ids": ["o1", "o6"]})
    assert r.status_code == 200, r.text
    assert r.json() == {"site_id": "acme-shop", "path": "/", "op_ids": ["o1", "o6"], "anchors": 2,
                        "script": "/embed/acme-shop.js"}
    assert h.site().hosts == ["www.buildingasecondbrain.com"]

    js = h.client.get("/embed/acme-shop.js")
    assert js.status_code == 200
    assert js.headers["content-type"].startswith("text/javascript")
    assert '"site_id":"acme-shop"' in js.text and '"op_ids":["o1","o6"]' in js.text


def test_republishing_a_path_replaces_it_and_keeps_the_others():
    h = Harness()
    h.request("PUT", "/sites/acme-shop/pages", {"path": "/", "job_id": JOB, "hosts": ["acme.com"]})
    h.request("PUT", "/sites/acme-shop/pages", {"path": "/blog/*", "job_id": JOB, "op_ids": ["o3"]})
    h.request("PUT", "/sites/acme-shop/pages", {"path": "/", "job_id": JOB, "op_ids": ["o1"]})
    site = h.site()
    assert site.hosts == ["acme.com"], "hosts stay unless the request names new ones"
    assert [(p.path, p.patch.op_ids) for p in site.pages] == [("/blog/*", ["o3"]), ("/", ["o1"])]

    assert h.request("DELETE", "/sites/acme-shop/pages?path=/blog/*").status_code == 204
    assert [p.path for p in h.site().pages] == ["/"]
    assert h.request("DELETE", "/sites/acme-shop/pages?path=/blog/*").status_code == 404


def test_unknown_site_gets_a_script_that_does_nothing():
    js = Harness().client.get("/embed/nobody-here.js")
    assert js.status_code == 200 and '"pages":[]' in js.text
    assert Harness().client.get("/embed/../etc.js").status_code == 404


def test_writes_and_reads_need_a_signature():
    h = Harness()
    assert h.client.put("/sites/acme-shop/pages", json={"path": "/", "job_id": JOB}).status_code == 401
    assert h.request("PUT", "/sites/acme-shop/pages", {"path": "/", "job_id": JOB}, secret="nope").status_code == 401
    assert h.client.get("/sites/acme-shop").status_code == 401
    h.request("PUT", "/sites/acme-shop/pages", {"path": "/", "job_id": JOB})
    assert h.request("GET", "/sites/acme-shop").json()["site_id"] == "acme-shop"


def test_bad_requests():
    h = Harness()
    put = lambda body, site="acme-shop": h.request("PUT", f"/sites/{site}/pages", body)
    assert put({"path": "/", "job_id": JOB}, site="A!").status_code == 400
    assert put({"path": "pricing", "job_id": JOB}).status_code == 400
    assert put({"path": "/", "job_id": "nope"}).status_code == 400
    assert put({"path": "/", "job_id": JOB, "op_ids": "o1"}).status_code == 400
    assert put({"path": "/", "job_id": JOB, "hosts": ["https://x.com"]}).status_code == 400
    assert put({"path": "/", "job_id": JOB, "op_ids": ["o42"]}).status_code == 422
    assert put({"path": "/", "job_id": UNFINISHED}).status_code == 409
    assert put({"path": "/", "job_id": "ffffffffffffffffffff"}).status_code == 409
    assert h.sites == {}
