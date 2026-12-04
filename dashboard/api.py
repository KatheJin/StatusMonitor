"""Same-origin, read-only HTTP boundary for a local dashboard."""
from datetime import datetime
from pathlib import Path
import sqlite3
from threading import BoundedSemaphore
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from reporting.evidence import Scope
from reporting.retrieval import Index
from dashboard.data import VERSION

LANG = Literal["zh-CN","ja-JP","en-US"]
BASE = "/api/dashboard/v1"


def create_app(workspace, *, port=8765, dist=None):
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    slots = BoundedSemaphore(3)
    origins = {f"http://{h}:{port}" for h in ("127.0.0.1","localhost")}
    allowed = {"workspace":set(),"knowledge":{"lang","q"},
               "summary":{"monitor","revision","start","end"},
               "timeline":{"monitor","revision","start","end","cursor","limit"},
               "diagnosis":{"monitor","revision","start","end","lang","mode"}}

    def error(code, reason):
        return JSONResponse({"version":VERSION,"error":reason},status_code=code)

    @app.middleware("http")
    async def boundary(req: Request, call_next):
        origin = "http://"+req.headers.get("host","")
        if (not req.client or req.client.host not in {"127.0.0.1","::1"} or
            origin not in origins or req.headers.get("origin") not in {None,origin}
            or req.headers.get("sec-fetch-site")=="cross-site"):
            return error(403,"local_only")
        if req.method not in {"GET","HEAD"}:
            return error(405,"read_only")
        if len(req.scope["query_string"])>1024:
            return error(400,"invalid_query")
        api = req.url.path.startswith(BASE+"/")
        if api:
            name = req.url.path.removeprefix(BASE+"/")
            if name not in allowed:
                return error(404,"unknown_route")
            if req.headers.get("x-dashboard-client")!=VERSION:
                return error(403,"client_required")
            if (set(req.query_params)-allowed[name] or
                len(req.query_params.multi_items())!=len(req.query_params)):
                return error(400,"invalid_query")
        if api and not slots.acquire(blocking=False):
            return error(429,"busy")
        try:
            res = await call_next(req)
        finally:
            if api:
                slots.release()
        res.headers.update({"Cache-Control":"no-store","Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff",
                            "X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})
        return res

    @app.exception_handler(RequestValidationError)
    async def invalid(_,exc):
        return error(422,"invalid_query")

    @app.exception_handler(OSError)
    @app.exception_handler(sqlite3.Error)
    async def unavailable(_,exc):
        return error(503,"snapshot_unavailable")

    @app.exception_handler(ValueError)
    async def bad_scope(_,exc):
        return error(422,"invalid_scope")

    @app.exception_handler(LookupError)
    async def absent(_,exc):
        return error(404,"scope_unavailable")

    def envelope(payload):
        return dict(version=VERSION,source=workspace.snapshot.source,as_of=workspace.snapshot.as_of.isoformat(),data=payload)

    @app.get(BASE+"/workspace")
    def meta():
        s = workspace.snapshot
        return envelope(dict(monitors=s.monitors,start=s.start.isoformat(),end=s.end.isoformat(),
                             host_enabled=workspace.host is not None,read_only=True))

    @app.get(BASE+"/summary")
    def series(monitor:int,revision:int,start:datetime,end:datetime):
        return envelope(workspace.overview(Scope(monitor,revision,start,end)))

    @app.get(BASE+"/timeline")
    def timeline(monitor:int,revision:int,start:datetime,end:datetime,cursor:str="",limit:int=15):
        if not 1<=limit<=50:
            raise ValueError("Invalid page")
        return envelope(workspace.timeline(Scope(monitor,revision,start,end),cursor,limit))

    @app.get(BASE+"/diagnosis")
    def diagnosis(monitor:int,revision:int,start:datetime,end:datetime,lang:LANG="zh-CN",
                  mode:Literal["offline","mock"]="offline"):
        import asyncio
        return envelope(asyncio.run(workspace.diagnosis(Scope(monitor,revision,start,end),lang,mode)))

    @app.get(BASE+"/knowledge")
    def knowledge(lang:LANG="zh-CN",q:str=""):
        if len(q)>80:
            raise ValueError("Query too long")
        try:
            items=Index.load().sections.values()
        except (ValueError,OSError):
            raise HTTPException(503,"knowledge_unavailable") from None
        results = []
        for s in items:
            text = (s.citation, s.scope, *s.tags, *s.triggers, s.guidance[lang], s.requirements[lang], s.limitations[lang])
            if all(term in " ".join(text).casefold() for term in q.casefold().split()):
                results.append(dict(id=s.citation,document=s.document,scope=s.scope,review="approved",
                                    guidance=s.guidance[lang],requirements=s.requirements[lang],
                                    limitations=s.limitations[lang],sources=s.sources))
        return envelope(results)

    if dist:
        app.mount("/",StaticFiles(directory=Path(dist),html=True),name="dashboard")
    return app
