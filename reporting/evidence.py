"""Bounded HTTP evidence for one Monitor and one recorded revision."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math


CADENCE = 60
GAP_SECONDS = 120
MAX_ROWS = 50_000
SLOW_MS = 500.0  # Descriptive per-request threshold, independent of the window scorer.


def utc(value):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp requires an explicit offset.")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Scope:
    monitor: int
    revision: int
    start: datetime
    end: datetime

    def __post_init__(self):
        if any(type(v) is not int or not 0 < v <= 2147483647 for v in (self.monitor,self.revision)):
            raise ValueError("Positive Monitor and revision required.")
        for name in ("start","end"):
            object.__setattr__(self,name,utc(getattr(self,name)))
        if not timedelta(0) < self.end-self.start <= timedelta(days=31):
            raise ValueError("Choose a nonempty interval of at most 31 days.")


def percentile(values, fraction):
    if not values:
        return None
    at=(len(values)-1)*fraction
    lo=math.floor(at)
    return values[lo]+(values[math.ceil(at)]-values[lo])*(at-lo)


def summarize(scope, rows, authorization):
    expected=math.ceil((scope.end-scope.start).total_seconds()/CADENCE)
    slots=set()
    statuses,errors,predictions=Counter(),Counter(),Counter()
    up=eligible=episodes=slow=0
    latencies=[]
    prev=scope.start
    gaps=[]
    last_anomaly=False
    def gap(a,b):
        seconds=(b-a).total_seconds()
        if seconds>GAP_SECONDS:
            gaps.append(dict(start=a.isoformat(),end=b.isoformat(),seconds=seconds))
    for row in rows:
        at=row["checked_at"]
        if not prev<=at<scope.end:
            raise ValueError("Snapshot rows outside ordered period.")
        gap(prev,at)
        slots.add(int((at-scope.start).total_seconds()//CADENCE))
        code=row["status_code"]
        statuses[str(code) if code is not None and 100<=code<=599 else ("absent" if code is None else "invalid")]+=1
        if row["error_category"] is not None:
            errors[row["error_category"]]+=1
        ms=row["response_time_ms"]
        if row["is_up"]:
            up+=1
            if ms is not None and math.isfinite(ms) and ms>=0:
                latencies.append(ms)
                slow+=int(ms>=SLOW_MS)
        allowed=authorization is not None and row["id"]>=authorization["first_id"] and (
            authorization["last_id"] is None or row["id"]<=authorization["last_id"])
        status=row["prediction"]
        if allowed:
            eligible+=1
            predictions[status or "unprocessed"]+=1
        anomalous=allowed and status=="anomaly"
        if anomalous and (not last_anomaly or (at-prev).total_seconds()>GAP_SECONDS):
            episodes+=1
        prev,last_anomaly=at,anomalous
    gap(prev,scope.end)
    latencies.sort()
    total=len(rows)
    scored=predictions["normal"]+predictions["anomaly"]
    return dict(checks=dict(automatic=total,up=up,down=total-up,availability=up/total if total else None,
                            http_status=dict(sorted(statuses.items())),errors=dict(sorted(errors.items()))),
                sampling=dict(expected_slots=expected,occupied_slots=len(slots),coverage=len(slots)/expected,
                              gaps_over_120s=len(gaps),longest_gap=max(gaps,key=lambda g:g["seconds"],default=None)),
                latency=dict(valid_successes=len(latencies),missing_or_invalid=up-len(latencies),
                             p50_ms=percentile(latencies,.50),p95_ms=percentile(latencies,.95),
                             p99_ms=percentile(latencies,.99),slow_ms=SLOW_MS,slow_successes=slow),
                shadow=dict(eligible=eligible,scored=scored,coverage=scored/eligible if eligible else None,
                            outside_scope=total-eligible,status_counts=dict(sorted(predictions.items())),
                            anomaly_episodes=episodes,authorization=authorization))


def collect(scope, connect=None, *, include_samples=False):
    from reporting.correlation import anchors
    if connect is None:
        from ml.profile_db import snapshot as connect

    with connect() as db:
        as_of=db.execute("SELECT transaction_timestamp() AS t").fetchone()["t"]
        if scope.end>as_of:
            raise ValueError("Report end is in the future.")
        if db.execute("SELECT version_num FROM public.alembic_version").fetchall()!=[{"version_num":"a02_incidents"}]:
            raise ValueError("Unsupported core schema.")
        if not db.execute("SELECT 1 FROM public.monitors WHERE id=%s",(scope.monitor,)).fetchone():
            raise ValueError("Unknown Monitor.")
        present=db.execute("SELECT to_regnamespace('shadow') IS NOT NULL AS present").fetchone()["present"]
        authorization=None
        if present:
            if db.execute("SELECT version_num FROM shadow.alembic_version").fetchall()!=[{"version_num":"s02_scope"}]:
                raise ValueError("Unsupported shadow schema.")
            authorization=db.execute("""SELECT first_id,last_id FROM shadow.authorization
                WHERE monitor_id=%s AND config_revision=%s""",(scope.monitor,scope.revision)).fetchone()
        join="""LEFT JOIN shadow.predictions p ON p.anchor_id=c.id AND p.monitor_id=c.monitor_id
                AND p.config_revision=c.config_revision AND p.feature_version='http-checks-v1'
                AND p.model_key='fixed:v1'""" if authorization else ""
        prediction="p.status" if authorization else "NULL::text"
        detail = ""
        if include_samples:
            detail = ",p.score,p.threshold" if authorization else ",NULL::float8 AS score,NULL::float8 AS threshold"
        rows=db.execute(f"""SELECT c.id,c.checked_at,c.is_up,c.status_code,c.response_time_ms,
            CASE WHEN c.error IS NULL THEN NULL WHEN c.error='timeout' THEN 'timeout'
                 WHEN c.error='ConnectError' THEN 'connection' ELSE 'other' END AS error_category,
            {prediction} AS prediction {detail} FROM public.check_results c {join}
            WHERE c.monitor_id=%s AND c.config_revision=%s AND c.source='automatic'
            AND c.checked_at>=%s AND c.checked_at<%s ORDER BY c.checked_at,c.id LIMIT %s""",
            (scope.monitor,scope.revision,scope.start,scope.end,MAX_ROWS+1)).fetchall()
        if len(rows)>MAX_ROWS:
            raise ValueError("Too many checks; request a shorter period.")
        incidents=db.execute("""SELECT id,opened_at,CASE WHEN closed_at<%s THEN closed_at END AS ended,
            count(*) OVER () AS total FROM public.incidents WHERE monitor_id=%s AND config_revision=%s
            AND opened_at<%s AND (closed_at IS NULL OR closed_at>%s) ORDER BY opened_at,id LIMIT 20""",
            (scope.end,scope.monitor,scope.revision,scope.end,scope.start)).fetchall()
    result = dict(scope=dict(monitor=scope.monitor,revision=scope.revision,start=scope.start.isoformat(),
                           end=scope.end.isoformat(),timezone="UTC",snapshot_at=as_of.isoformat()),
                **summarize(scope,rows,authorization),shadow_schema_present=present,
                anchors=anchors(scope,rows,authorization,incidents),
                incidents=dict(overlapping=incidents[0]["total"] if incidents else 0,
                               first_20=[dict(id=r["id"],opened=r["opened_at"].isoformat(),
                                              closed_in_or_before_period_end=r["ended"].isoformat() if r["ended"] else None)
                                         for r in incidents]))
    return (result, rows) if include_samples else result
