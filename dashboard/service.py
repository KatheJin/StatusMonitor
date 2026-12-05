"""Local projections of existing reporting contracts. No network provider or collector."""
from functools import lru_cache
from itertools import groupby
from hashlib import sha256
from time import monotonic
import sqlite3

from reporting.correlation import anchors
from reporting.diagnostics import diagnostic
from reporting.evidence import summarize
from reporting.host_history import read_history
from reporting.knowledge import enrich, knowledge_section
from reporting.path_history import read_paths, comparisons
from reporting.presentation import format_view
from reporting.report import build
from reporting.runtime import observation
from reporting.views import project


class Workspace:
    def __init__(self, snapshot, host=None, paths=None):
        self.snapshot, self.host, self.paths = snapshot, host, paths or {}
        self.collect = lru_cache(maxsize=3)(self._collect)

    def _collect(self, scope):
        rows, auth, incidents, runtime_samples = self.snapshot.read(scope)
        asof = self.snapshot.as_of
        evidence = dict(scope=dict(monitor=scope.monitor, revision=scope.revision, start=scope.start.isoformat(),
                                   end=scope.end.isoformat(), timezone="UTC", snapshot_at=asof.isoformat()),
                        **summarize(scope, rows, auth), shadow_schema_present=self.snapshot.shadow_present,
                        anchors=anchors(scope, rows, auth, incidents),
                        incidents=dict(overlapping=incidents[0]["total"] if incidents else 0,
                                       first_20=[dict(id=i["id"], opened=i["opened_at"].isoformat(),
                                                 closed_in_or_before_period_end=i["ended"].isoformat() if i["ended"] else None)
                                                 for i in incidents]))
        samples = []
        host = dict(status="not_enabled")
        deadline = monotonic() + 4
        if self.snapshot.source=="production":
            from dashboard.live import read_host
            samples, host = read_host(self.snapshot,scope)
        elif self.host:
            try:
                samples, host = read_history(self.host, evidence, deadline=deadline)
            except (OSError, sqlite3.Error, ValueError, OverflowError):
                host = dict(status="invalid_or_unavailable")
        host_series = {}
        for (metric, component), group in groupby(sorted(samples, key=lambda s:(s.metric,s.scope,s.event_at)),
                                                  key=lambda s:(s.metric,s.scope)):
            points = list(group)
            host_series[f"{component}/{metric}"] = dict(metric=metric,scope=component,unit=points[0].unit,
                points=[dict(at=s.event_at,value=s.value,quality=s.quality,reason=s.reason) for s in points])
        paths = []
        for path in self.paths.get((scope.monitor,scope.revision), ()):
            try:
                extra, view = read_paths(path,evidence,deadline=deadline)
                if any(v.get("vantage")==view["vantage"] for v in paths):
                    raise ValueError("Duplicate vantage")
                samples.extend(extra)
            except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
                view = dict(status="unavailable_or_scope_mismatch")
            paths.append(view)
        runtime = observation(asof)
        if runtime_samples:
            runtime["prometheus"] = dict(status="observed",samples=runtime_samples)
        # This route is part of the synthetic overlap scenario only. A lab
        # import cannot inherit the synthetic interface attribution.
        from dashboard.demo import NIC
        fixture_route = self.snapshot.source == "demo" and scope.monitor == 1
        report = build(evidence,runtime,samples,"external" if fixture_route else "unknown",
                       NIC if fixture_route else None,capture_status=host["status"])
        report["correlation"].update(host_archive=host,path_archives=paths,path_comparisons=comparisons(paths))
        report["diagnostic_run"] = dict(mode="offline",origin="monitor",real_llm_report=False,
                                       fallback=False,external_requests=0,validation="not_applicable")
        series = [dict(id=r["id"],at=r["at"],up=r["is_up"],status=r["status_code"],ms=r["response_time_ms"],
                       prediction=r["prediction"],score=r["score"],threshold=r["threshold"]) for r in rows]
        return report,series,host_series

    def overview(self, scope):
        report,series,host_series = self.collect(scope)
        e = report["supporting_evidence"]
        corr = report["correlation"]
        events = sorted(corr["timeline"],key=lambda x:(x["at"],x["anchor"]),reverse=True)
        return dict(scope=e["scope"],checks=e["checks"],sampling=e["sampling"],latency=e["latency"],shadow=e["shadow"],
                    incidents=e["incidents"],runtime=e["runtime"],series=series,host=host_series,
                    host_archive=corr["host_archive"],paths=corr["path_archives"],comparisons=corr["path_comparisons"],
                    recent=events[:4],omitted=corr["timeline_omitted"])

    def timeline(self, scope, cursor, limit):
        corr = self.collect(scope)[0]["correlation"]
        events = sorted(corr["timeline"],key=lambda x:(x["at"],x["anchor"]),reverse=True)
        scope_key = sha256(f"{scope.monitor}/{scope.revision}/{scope.start}/{scope.end}/{self.snapshot.as_of}".encode()).hexdigest()[:20]
        def cursor_for(event):
            return "|".join((scope_key,event["at"],event["anchor"]))
        if cursor:
            mark = next((i for i,e in enumerate(events) if cursor_for(e)==cursor),None)
            if mark is None:
                raise ValueError("Invalid cursor")
            events = events[mark+1:]
        page = events[:limit]
        keys = {e["anchor"] for e in page}
        for e in page:
            keys.update(e["aligned"])
            keys.update(e["related"])
            for c in e["candidates"]:
                keys.update(c["supporting"] + c["contradictory"])
        return dict(items=page, evidence={k:corr["evidence"][k] for k in keys if k in corr["evidence"]},
                    next=cursor_for(page[-1]) if len(events)>limit else None,omitted=corr["timeline_omitted"])

    async def diagnosis(self, scope, lang, mode):
        if self.snapshot.source=="production" and mode!="offline":
            raise ValueError("Production reports require local deterministic diagnostics.")
        report = self.collect(scope)[0]
        if mode=="mock":
            report = await diagnostic(report,"mock","local-mock",["monitor",scope.monitor,scope.revision],with_rag=True)
        appendix = enrich(report)
        view = project(report,lang)
        origins = {"demo":{"zh-CN":"合成演示数据","ja-JP":"合成デモデータ","en-US":"Synthetic demo data"},
                   "lab":{"zh-CN":"隔离 PostgreSQL 快照","ja-JP":"分離 PostgreSQL スナップショット","en-US":"Isolated PostgreSQL snapshot"},
                   "production":{"zh-CN":"正式监控快照","ja-JP":"本番監視スナップショット","en-US":"Production monitoring snapshot"}}
        view["introduction"].insert(0, origins[self.snapshot.source][lang]+" · "+self.snapshot.as_of.isoformat())
        view["sections"].append(knowledge_section(appendix,lang))
        return dict(report={**report,"dashboard_source":self.snapshot.source,"knowledge":appendix,"presentation":view},
                    view=view,markdown=format_view(view,True))
