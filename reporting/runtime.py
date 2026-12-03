"""Optional loopback Prometheus and timestamped operator evidence; no Docker access."""
from datetime import datetime
import math

import httpx

from reporting.evidence import utc

JOBS={"statusmonitor-api","statusmonitor-worker","statusmonitor-ai"}
METRICS={"up","statusmonitor_ai_model_ready","statusmonitor_ai_backlog"}
QUERY='{__name__=~"up|statusmonitor_ai_model_ready|statusmonitor_ai_backlog",job=~"statusmonitor-api|statusmonitor-worker|statusmonitor-ai"}[60s]'


def parse_metrics(data, at):
    if data["status"]!="success" or data["data"]["resultType"]!="matrix":
        raise ValueError("Unexpected response.")
    found={}
    for series in data["data"]["result"]:
        name=series["metric"]["__name__"]
        job=series["metric"]["job"]
        if job not in JOBS or name not in METRICS or (name!="up" and job!="statusmonitor-ai"):
            continue
        stamp,raw=series["values"][-1]
        value=float(raw)
        if not math.isfinite(value) or not 0<=at.timestamp()-stamp<=60:
            continue
        if (name=="statusmonitor_ai_backlog" and (value<0 or not value.is_integer())) or (
                name!="statusmonitor_ai_backlog" and value not in (0,1)):
            continue
        key=job+"/"+name
        if key in found:
            raise ValueError("Ambiguous runtime series.")
        found[key]=dict(value=int(value),observed_at=datetime.fromtimestamp(stamp,at.tzinfo).isoformat())
    return found


def prometheus(at):
    try:
        with httpx.Client(trust_env=False,timeout=2.0,follow_redirects=False) as client:
            data=client.get("http://127.0.0.1:9090/api/v1/query",params={"query":QUERY,"time":at.timestamp()})
            data.raise_for_status()
            samples=parse_metrics(data.json(),at)
        return dict(status="observed" if samples else "no_recent_samples",samples=samples)
    except (httpx.HTTPError,ValueError,KeyError,IndexError,TypeError,OverflowError):
        return dict(status="unavailable",samples={})


def observation(at, enable_prometheus=False, detector_state=None, detector_at=None):
    if (detector_state is None)!=(detector_at is None):
        raise ValueError("A detector observation needs both state and time.")
    detector=dict(state="unknown")
    if detector_at is not None:
        if detector_state not in ("running","stopped") or not 0<=(at-utc(detector_at)).total_seconds()<=120:
            raise ValueError("Invalid or stale detector observation.")
        detector=dict(state=detector_state,observed_at=utc(detector_at).isoformat(),source="operator")
    return dict(at=at.isoformat(),detector=detector,
                prometheus=prometheus(at) if enable_prometheus else dict(status="not_requested",samples={}))
