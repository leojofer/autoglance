"""Publish ops to a site and serve its embed script.

    GET    /embed/{site}.js                    public: the site's script (empty config if unknown)
    GET    /sites/{site}                       signed: the site config
    PUT    /sites/{site}/pages                 signed: {"path", "job_id", "op_ids"?, "hosts"?}
    DELETE /sites/{site}/pages?path=/pricing   signed: stop changing that page

Signed requests use the gateway's scheme (gateway.py): the web Worker signs,
and owns who may publish to which site. A site is one `sites` entry, written
only here.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from modal_app.gateway import verify
from modal_app.joblog import Store
from modal_app.publish.patch import PageRule, PatchError, Site, build_patch, default_hosts, select_ops
from modal_app.publish.script import embed_script
from modal_app.schema import PageTree, Report

JOB_ID = re.compile(r"^[0-9a-f]{20}$")
SITE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}$")
MAX_PAGES = 50
SCRIPT_MAX_AGE_S = 60


@dataclass(frozen=True)
class JobFiles:
    report: Report
    snapshot_html: str
    tree: PageTree


LoadJob = Callable[[str], JobFiles | None]
"""A finished job's report, snapshot and tree, or None if it has none yet."""


def create_app(*, sites: Store, load_job: LoadJob, secret: str, clock: Callable[[], float] = time.time) -> FastAPI:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    async def signed(request: Request) -> bool:
        path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return verify(
            secret,
            clock(),
            request.headers.get("x-autoglance-timestamp"),
            request.headers.get("x-autoglance-signature"),
            request.method,
            path,
            await request.body(),
        )

    def load_site(site_id: str) -> Site | None:
        raw = sites.get(site_id)
        return Site.model_validate_json(raw) if raw else None

    @api.get("/embed/{name}")
    async def script(name: str) -> Response:
        site_id = name.removesuffix(".js")
        if not name.endswith(".js") or not SITE_ID.match(site_id):
            return Response(status_code=404)
        site = await asyncio.to_thread(load_site, site_id) or Site(site_id=site_id, hosts=[])
        return Response(
            embed_script(site),
            media_type="text/javascript; charset=utf-8",
            headers={
                "cache-control": f"public, max-age={SCRIPT_MAX_AGE_S}",
                "access-control-allow-origin": "*",
                "x-content-type-options": "nosniff",
            },
        )

    @api.get("/sites/{site_id}")
    async def get_site(site_id: str, request: Request) -> Response:
        if not await signed(request):
            return Response("Unauthorized", status_code=401)
        site = SITE_ID.match(site_id) and await asyncio.to_thread(load_site, site_id)
        if not site:
            return Response("Unknown site", status_code=404)
        return Response(site.model_dump_json(), media_type="application/json")

    @api.put("/sites/{site_id}/pages")
    async def put_page(site_id: str, request: Request) -> Response:
        if not await signed(request):
            return Response("Unauthorized", status_code=401)
        if not SITE_ID.match(site_id):
            return _bad("bad site id")
        try:
            body = json.loads(await request.body())
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return _bad("body must be a JSON object")
        job_id, path, op_ids, hosts = body.get("job_id"), body.get("path"), body.get("op_ids"), body.get("hosts")
        if not isinstance(job_id, str) or not JOB_ID.match(job_id):
            return _bad("job_id must be an analysis id")
        if op_ids is not None and not (isinstance(op_ids, list) and all(isinstance(i, str) for i in op_ids)):
            return _bad("op_ids must be a list of op ids")
        job = await asyncio.to_thread(load_job, job_id)
        if job is None or job.report.improved is None:
            return JSONResponse({"error": "that analysis has no improved page yet"}, status_code=409)
        try:
            ops = select_ops(job.report.improved.ops, op_ids)
            patch = await asyncio.to_thread(build_patch, job_id, job.snapshot_html, job.tree, ops)
            existing = await asyncio.to_thread(load_site, site_id)
            rule = PageRule(path=path, patch=patch)
            site = Site(
                site_id=site_id,
                hosts=hosts if hosts is not None else (existing.hosts if existing else default_hosts(patch.url)),
                pages=[*(r for r in (existing.pages if existing else []) if r.path != rule.path), rule],
            )
        except PatchError as e:
            return JSONResponse({"error": str(e)}, status_code=422)
        except ValidationError as e:
            return _bad(e.errors(include_url=False, include_context=False)[0]["msg"])
        if len(site.pages) > MAX_PAGES:
            return _bad(f"a site can change at most {MAX_PAGES} pages")
        await asyncio.to_thread(sites.__setitem__, site_id, site.model_dump_json())
        return JSONResponse(
            {"site_id": site_id, "path": rule.path, "op_ids": patch.op_ids, "anchors": len(patch.anchors),
             "script": f"/embed/{site_id}.js"},
            status_code=200,
        )

    @api.delete("/sites/{site_id}/pages")
    async def delete_page(site_id: str, request: Request, path: str = "") -> Response:
        if not await signed(request):
            return Response("Unauthorized", status_code=401)
        site = SITE_ID.match(site_id) and await asyncio.to_thread(load_site, site_id)
        if not site or not any(r.path == path for r in site.pages):
            return Response("Unknown page", status_code=404)
        kept = site.model_copy(update={"pages": [r for r in site.pages if r.path != path]})
        await asyncio.to_thread(sites.__setitem__, site_id, kept.model_dump_json())
        return Response(status_code=204)

    return api


def _bad(message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=400)
