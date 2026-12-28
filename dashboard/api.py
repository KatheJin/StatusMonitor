"""Loopback snapshot reads and optional, single-request entries in a private approval journal."""
from datetime import datetime
from pathlib import Path
import sqlite3
from threading import BoundedSemaphore, Lock
from time import monotonic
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


def with_reference_status(report, references):
    if "assessment" in report:
        report["assessment"]["independent_reference"] = {
            key: references.get(key, {}).get("state", "not_configured") for key in ("pilot", "pair", "study")}
    return report


def create_app(workspace, *, port=8765, dist=None, journal=None, diagnostic_model=None, network=None,
               network_references=None, network_product=None):
    from dashboard.diagnostic_journal import Changed
    live = False
    if workspace is not None:
        from dashboard.live import Live
        from dashboard.diagnostic_evidence import MODEL, Selection, prepare
        live = isinstance(workspace, Live)
    elif network is None:
        raise ValueError("The desktop workspace requires network history.")
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    if network_product is not None and network is None:
        raise ValueError("Network product requires the separate network workspace.")
    if network is not None and (live or journal is not None):
        raise ValueError("Active probes require a separate development dashboard.")
    if journal is not None and not live:
        raise ValueError("Only the production snapshot supports a diagnostic journal.")
    budget_lock = Lock()
    tokens, updated = 30., monotonic()

    def allow_read():
        nonlocal tokens, updated
        with budget_lock:
            now = monotonic()
            tokens = min(30., tokens+(now-updated)*2)
            updated = now
            if tokens<1:
                return False
            tokens -= 1
            return True
    slots = BoundedSemaphore(3)
    origins = {f"http://{h}:{port}" for h in ("127.0.0.1","localhost")}
    allowed = {"workspace":set(),"knowledge":{"lang","q"},
               "summary":{"monitor","revision","start","end","as_of"},
               "timeline":{"monitor","revision","start","end","cursor","limit","as_of"},
               "diagnosis":{"monitor","revision","start","end","lang","mode","as_of"}}
    selection_keys = {"monitor","revision","start","end","as_of","event"}
    if network is not None and hasattr(network, "monitor"):
        allowed["network-quality"] = {"key","start","end","day","begin","finish","single"}
        allowed["network-live"] = set()
        allowed["network-evidence"] = {"key", "start", "end"}

        allowed["network-history-compare"] = {
            "key", "start", "end", "mode", "keys", "role", "days", "hour", "control",
            "zone", "descriptive", "offset", "duration", "margin"}

        @app.get(BASE + "/network-history-compare")
        def history_compare(key: str, start: float, end: float, mode: str, keys: str = "",
                            role: str = "ref1", days: int = 7, hour: int = 19, control: int = 18,
                            zone: str = "local", descriptive: bool = False, offset: int = 0,
                            duration: int = 1, margin: int = 60):
            from desktop.history_compare import desktop_analysis
            return desktop_analysis(network.monitor.path, key=key, start=start, end=end, mode=mode,
                                    keys=keys, role=role, days=days, hour=hour, control=control,
                                    zone=zone, descriptive=descriptive, offset=offset,
                                    duration=duration, margin=margin)

        @app.get(BASE + "/network-evidence")
        def desktop_evidence(key: str, start: float, end: float):
            from desktop.history_read import review
            return review(network.monitor.path, key, start, end)

        @app.get(BASE + "/network-live")
        def desktop_live():
            from desktop.quality_store import current
            return current(network.monitor)

        @app.get(BASE + "/network-quality")
        def desktop_quality(key: str, start: float | None = None, end: float | None = None, day: str = "all",
                            begin: int = 0, finish: int = 24, single: bool = False):
            from desktop.quality_store import history
            return history(network.monitor,key,start,end,day,begin,finish,single)

        allowed["network-series"] = {"key", "span", "start", "end"}
        @app.get(BASE + "/network-series")
        def desktop_series(key: str = "", span: int = 900, start: float | None = None, end: float | None = None):
            from desktop.timeline import series
            return series(network.monitor, key, span, start, end)
    if network is not None:
        allowed.update({"network-start": {"path"}, "network-history": set(), "network-run": {"id"},
                        "network-reference": set(), "network-ai-preview":{"id","model","language"},
                        "network-ai-approve":{"id","model","ticket","language"}, "network-ai-result":{"ticket"},
                        "network-advice":{"id","provider","model"},
                        "network-simulate":{"id","provider","model","digest","scenario"}})
    if live:
        allowed.update({"ai-preview":selection_keys, "ai-approve":selection_keys | {"ticket"},
                        "ai-history":set(), "ai-result":{"ticket","lang"}})

    def error(code, reason):
        return JSONResponse({"version":VERSION,"error":reason},status_code=code)

    @app.middleware("http")
    async def boundary(req: Request, call_next):
        origin = "http://"+req.headers.get("host","")
        if (not req.client or req.client.host not in {"127.0.0.1","::1"} or
            origin not in origins or req.headers.get("origin") not in {None,origin}
            or req.headers.get("sec-fetch-site")=="cross-site"):
            return error(403,"local_only")
        approve = req.method=="POST" and req.url.path==BASE+"/ai-approve" and live and journal is not None
        if approve and (req.headers.get("origin")!=origin or req.headers.get("x-dashboard-approval")!="one-request"
                        or req.headers.get("content-length")!="0" or "transfer-encoding" in req.headers):
            return error(403,"confirmation_required")
        start = network is not None and req.method == "POST" and req.url.path == BASE+"/network-start"
        if start and (req.headers.get("origin") != origin or req.headers.get("x-network-action") != "start-once"
                      or req.headers.get("content-length") != "0" or "transfer-encoding" in req.headers):
            return error(403,"confirmation_required")
        simulate = network is not None and req.method == "POST" and req.url.path == BASE+"/network-simulate"
        if simulate and (req.headers.get("origin") != origin or req.headers.get("x-network-action") != "simulate-only"
                         or req.headers.get("content-length") != "0" or "transfer-encoding" in req.headers):
            return error(403,"confirmation_required")
        product_approval = network_product is not None and req.method=="POST" and req.url.path==BASE+"/network-ai-approve"
        if product_approval and (req.headers.get("origin") != origin or req.headers.get("x-network-action") != "approve-one"
                                 or req.headers.get("content-length") != "0" or "transfer-encoding" in req.headers):
            return error(403,"confirmation_required")
        if req.method not in {"GET","HEAD"} and not (approve or start or simulate or product_approval):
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
        if api and (((live or network is not None) and not allow_read()) or not slots.acquire(blocking=False)):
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

    @app.exception_handler(Changed)
    async def changed(_,exc):
        return error(409,"preview_changed")

    @app.exception_handler(LookupError)
    async def absent(_,exc):
        return error(404,"scope_unavailable")

    def current(as_of=None):
        ws = workspace.current() if live else workspace
        if as_of is not None and as_of != ws.snapshot.as_of.isoformat():
            raise HTTPException(409,"snapshot_changed")
        return ws

    def envelope(ws,payload):
        return dict(version=VERSION,source=ws.snapshot.source,as_of=ws.snapshot.as_of.isoformat(),data=payload)

    @app.get(BASE+"/workspace")
    def meta():
        try:
            ws = current()
        except (OSError,sqlite3.Error,ValueError):
            if not live:
                raise
            return dict(version=VERSION,source="production",as_of=None,data=dict(monitors=[],start=None,end=None,
                        host_enabled=False,read_only=True,bridge=workspace.freshness(),diagnostic_journal=journal is not None))
        s = ws.snapshot
        return envelope(ws,dict(monitors=s.monitors,start=s.start.isoformat(),end=s.end.isoformat(),
                             host_enabled=s.host_enabled or ws.host is not None,read_only=True,active_network=network is not None,
                             bridge=workspace.freshness(s) if live else None, diagnostic_journal=journal is not None))

    def selected(monitor:int,revision:int,start:str,end:str,as_of:str,event:str):
        return prepare(workspace,Selection(monitor,revision,start,end,as_of,event),diagnostic_model or MODEL).preview

    if network is not None:
        from dashboard.network_runs import Busy
        from reporting import network_advice
        from reporting.grounded import encoded
        from hashlib import sha256
        import asyncio
        import hmac
        from dashboard.network_product import prepare as product_plan
        from reporting.network_plan import MODELS

        @app.get(BASE+"/network-ai-preview")
        def product_preview(id:str,model:str=MODELS[0],language:str|None=None):
            preview, local, _ = product_plan(network,id,model,language)
            wire = encoded(preview["body"]) if preview["body"] is not None else None
            previous = None
            if language and network_product and not id.startswith("series."):
                legacy, _, _ = product_plan(network,id,model)
                previous = network_product.saved(legacy["ticket"])
            return dict(preview=preview, wire=wire.decode() if wire else None, previous=previous,
                        sources=dict(facts=local["bundle"]["facts"], references=local["local_refs"],
                                     times=local.get("times", {}),
                                     missing=local["bundle"]["missing"], cards=local["cards"],
                                     included=list(local["bundle"]["knowledge"]) if wire else []),
                        body_sha256=sha256(wire).hexdigest() if wire else None,
                        enabled=network_product is not None, configured=bool(network_product and network_product.configured()),
                        saved=network_product.saved(preview["ticket"]) if network_product else None)

        @app.post(BASE+"/network-ai-approve")
        def product_approve(id:str,model:str,ticket:str,language:str|None=None):
            if not network_product:
                raise HTTPException(403,"disabled")
            preview, _, _ = product_plan(network,id,model,language)
            return network_product.approve(preview,ticket)

        @app.get(BASE+"/network-ai-result")
        def product_result(ticket:str):
            import re
            if not re.fullmatch("[0-9a-f]{64}",ticket):
                raise ValueError("Invalid ticket")
            row = network_product.saved(ticket) if network_product else None
            if row is None:
                raise LookupError("Unknown ticket")
            return row

        @app.post(BASE+"/network-start", status_code=202)
        def network_start(path: str = "standard"):
            try:
                return {"id": network.start(path)}
            except Busy:
                raise HTTPException(429, "run_limit") from None

        app.get(BASE+"/network-history")(network.history)

        @app.get(BASE+"/network-reference")
        def network_reference():
            from dashboard.network_reference import load_references
            return network_references if network_references is not None else load_references()

        @app.get(BASE+"/network-run")
        def network_report(id: str):
            if len(id) != 32 or any(c not in "0123456789abcdef" for c in id):
                raise ValueError("Invalid run identity")
            report = network.report(id)
            return with_reference_status(report, network_reference())

        def advice_inputs(id, provider, model):
            if network_advice.EXAMPLES.get(provider) != model:
                raise ValueError("Unknown browser preview profile")
            profile = network_advice.Profile(provider, model)
            a = network_report(id).get("assessment")
            if not a:
                raise HTTPException(409, "run_unfinished")
            p = network_advice.prepare(a)
            binding = sha256(encoded([id,a])).hexdigest()
            return p, network_advice.preview(p, profile, binding)

        @app.get(BASE+"/network-advice")
        def advice_preview(id:str, provider:str="openai", model:str=network_advice.MODEL):
            p, preview = advice_inputs(id,provider,model)
            procedures={k: network_advice.CHECKS[k].text() for k in p["bundle"]["procedures"]}
            return dict(preview=preview, origin=p["bundle"]["evidence_origin"], cards=p["cards"], retrieval=p["retrieval"], references=p["local_refs"], procedures=procedures,
                        findings=p["bundle"]["findings"], context_cards=p["context_cards"])

        @app.post(BASE+"/network-simulate")
        def advice_simulation(id:str, digest:str, provider:str="openai", model:str=network_advice.MODEL, scenario:str="standard"):
            if scenario not in {"standard","mixed","unavailable"} or len(digest)!=64 or not digest.isascii():
                raise ValueError("Invalid simulation")
            p, preview = advice_inputs(id,provider,model)
            if not preview["digest"] or not hmac.compare_digest(preview["digest"],digest):
                raise Changed("Preview changed")
            return asyncio.run(network_advice.simulate(p,preview,scenario=scenario))

    if workspace is None:
        if dist:
            app.mount("/", StaticFiles(directory=Path(dist), html=True), name="desktop")
        return app

    if live:
        app.get(BASE+"/ai-preview")(selected)

        @app.post(BASE+"/ai-approve")
        def approve_preview(monitor:int,revision:int,start:str,end:str,as_of:str,event:str,ticket:str):
            if journal is None:
                raise HTTPException(403,"disabled")
            preview = selected(monitor,revision,start,end,as_of,event)
            if not preview["max_requests"] or ticket != preview["ticket"]:
                raise Changed("Approval differs from preview.")
            row = journal.approve(preview)
            return dict(ticket=ticket,status=row["status"])

        @app.get(BASE+"/ai-history")
        def history():
            return journal.recent() if journal is not None else []

        @app.get(BASE+"/ai-result")
        def saved(ticket:str,lang:LANG="zh-CN"):
            if journal is None:
                raise HTTPException(403,"disabled")
            row = journal.get(ticket)
            result = row["result"]
            if result and "views" in result:
                result = {**{k:v for k,v in result.items() if k!="views"}, **result["views"][lang]}
            return dict(ticket=ticket,status=row["status"],selection=row["preview"]["selection"],result=result)

    @app.get(BASE+"/summary")
    def series(monitor:int,revision:int,start:datetime,end:datetime,as_of:str|None=None):
        ws = current(as_of)
        return envelope(ws,ws.overview(Scope(monitor,revision,start,end)))

    @app.get(BASE+"/timeline")
    def timeline(monitor:int,revision:int,start:datetime,end:datetime,cursor:str="",limit:int=15,as_of:str|None=None):
        if not 1<=limit<=50:
            raise ValueError("Invalid page")
        ws = current(as_of)
        return envelope(ws,ws.timeline(Scope(monitor,revision,start,end),cursor,limit))

    @app.get(BASE+"/diagnosis")
    def diagnosis(monitor:int,revision:int,start:datetime,end:datetime,lang:LANG="zh-CN",
                  mode:Literal["offline","mock"]="offline",as_of:str|None=None):
        import asyncio
        ws = current(as_of)
        result = asyncio.run(ws.diagnosis(Scope(monitor,revision,start,end),lang,mode))
        if live:
            from reporting.presentation import format_view
            bridge = workspace.freshness(ws.snapshot)
            result["report"]["dashboard_refresh"] = bridge
            notes = {"zh-CN":("快照已过期。","最近一次刷新失败，报告使用上次完整快照。"),
                     "ja-JP":("スナップショットは古くなっています。","直近の更新に失敗したため、前回の完全なスナップショットを使用しました。"),
                     "en-US":("The snapshot is stale.","Publication failed. This report uses the last complete snapshot.")}
            for warn,line in zip((bridge["freshness"]=="stale",bridge["refresh_result"]=="failed"),notes[lang]):
                if warn:
                    result["view"]["introduction"].append(line)
            result["markdown"] = format_view(result["view"],True)
        return envelope(ws,result)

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
        return envelope(current(),results)

    if dist:
        app.mount("/",StaticFiles(directory=Path(dist),html=True),name="dashboard")
    return app
