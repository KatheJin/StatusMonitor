"""Time-aligned, per-session windows. Only completed comparable samples enter a baseline."""
from collections import Counter
from contextlib import closing
import json
import math
from statistics import median
from time import time

from desktop.monitor import connect
from reporting.network_assessment import baseline, phase

FIELDS = ("cpu", "available_memory", "rx", "tx", "disk_read", "disk_write", "read_latency",
          "write_latency", "rtt", "dns_ms", "tcp_ms", "tls_ms", "first_byte_ms", "elapsed_ms")


def metrics(row):
    return {key: row.get(key) for key in FIELDS}


def middle(values):
    valid = [v for v in values if v is not None]
    return round(median(valid), 3) if valid else None


def pressure(row):
    return [k for k, minimum in (("cpu", 85), ("read_latency", 20), ("write_latency", 20))
            if row.get(k) is not None and row[k] >= minimum] + (
            ["available_memory"] if row.get("available_memory") is not None and row["available_memory"] <= 512*1024**2 else [])


def failure(row):
    if row.get("dns") in ("name_not_found", "resolver_timeout", "resolver_failure", "dns_failure"):
        return "dns_issue"
    return phase(row)


def unpack(record):
    at, raw = record
    v = json.loads(raw)
    return dict(v["values"], **v["network"], at=at, ended=v["ended"],
                interfaces=v["interfaces"], truncated=v.get("truncated", False))


def compare(rows):
    return dict(samples=len(rows), errors=sum(failure(r) not in ("responded", "unmeasured") for r in rows),
                **{k: middle(r.get(k) for r in rows) for k in ("cpu", "available_memory", "rtt", "elapsed_ms")})


def ranges(rows, step):
    groups = []
    for row in rows:
        codes = row["issues"]
        if not codes:
            continue
        if groups and groups[-1]["issues"] == codes and row["at"] - groups[-1]["last"] <= step * 1.5:
            groups[-1].update(last=row["at"], count=groups[-1]["count"] + 1)
        else:
            groups.append(dict(first=row["at"], last=row["at"], issues=codes, count=1))
    return groups


def analyze(session, rows, before, after, lo, hi, events, history):
    step, scope = session["cadence"], session["scope"]
    center = baseline("path", history[0][0] if history else 0, {"path": dict(enumerate(history))})
    gaps, deltas = [], []
    prev = None
    issues = Counter()
    overlap = 0
    for row in rows:
        net = failure(row)
        flags = pressure(row)
        if net not in ("responded", "unmeasured"):
            flags.append(net)
        if (net == "responded" and center["limit_ms"] is not None and row.get("elapsed_ms") is not None
                and row["elapsed_ms"] > center["limit_ms"]):
            flags.append("latency_rise")
        if row.get("echo") in ("timeout", "unreachable"):
            flags.append("echo_missed")
        if prev and row["at"] - prev["at"] > 1.5 * step:
            gaps.append([prev["at"] + step, row["at"]])
        elif prev and row.get("rtt") is not None and prev.get("rtt") is not None:
            change = abs(row["rtt"] - prev["rtt"])
            deltas.append(change)
            if change > max(50, min(row["rtt"], prev["rtt"]) * .5):
                flags.append("rtt_jump")
        if len(flags) > len(pressure(row)) and pressure(row):
            overlap += 1
        row["issues"] = flags
        issues.update(flags)
        prev = row
    if rows:
        if rows[0]["at"] - lo > step:
            gaps.insert(0, [lo, rows[0]["at"]])
        if hi - rows[-1]["at"] > 1.5 * step:
            gaps.append([rows[-1]["at"] + step, hi])
    elif hi > lo:
        gaps.append([lo, hi])
    expected = max(1, math.ceil((hi - lo) / step - .05))
    echo = Counter(r.get("echo") for r in rows)
    attempts = sum(echo[k] for k in ("reply", "timeout", "unreachable"))
    ok = sum(failure(r) == "responded" for r in rows)
    http_errors = sum(failure(r) not in ("unmeasured", "responded") for r in rows)
    # An unavailable local echo API is never counted as a timeout.
    missing = sum(1 for r in rows if
                  (scope in ("gateway", "public", "loopback") and r.get("echo") not in ("reply","timeout","unreachable"))
                  or (scope in ("public", "loopback") and failure(r) == "unmeasured"))
    if not rows:
        verdict = "noData"
    elif http_errors:
        verdict = "mixed" if ok else "failedPath"
    elif scope == "host":
        measured = any(r.get(k) is not None for r in rows for k in ("cpu", "available_memory", "read_latency", "write_latency"))
        verdict = "pressure" if issues else "hostOnly" if measured else "limited"
    elif issues["echo_missed"]:
        verdict = "echoOnly"
    elif issues["rtt_jump"]:
        verdict = "rtt_jump"
    elif issues["latency_rise"]:
        verdict = "slower"
    elif missing or gaps or len(rows) < max(3, expected) or any(e[1] == "gap" for e in events):
        verdict = "limited"
    else:
        verdict = "observed"
    anomalies = ranges(rows, step)
    # Downsample for rendering only. The analysis above always uses raw rows.
    stride = max(1, math.ceil(len(rows) / 240))
    chart = []
    for i in range(0, len(rows), stride):
        batch = rows[i:i+stride]
        chart.append(dict(at=batch[0]["at"], alert=any(r["issues"] for r in batch),
                          **{k: middle(r.get(k) for r in batch) if all(r.get(k) is not None for r in batch)
                             else None for k in FIELDS}))
    return dict(start=lo, end=hi, cards={}, verdict=verdict, scope=scope, samples=len(rows), expected=expected,
                first=rows[0]["at"] if rows else None, last=rows[-1]["at"] if rows else None,
                gaps=gaps[:100], gap_count=len(gaps), events=events[:100], overlap=overlap,
                coverage=min(100, round(len(rows) * 100 / expected, 1)), missing=missing,
                denied=sum(r.get("echo_reason") == "permission" for r in rows),
                attempts=attempts, replied=echo["reply"], unanswered=round(100*(1-echo["reply"]/attempts), 1) if attempts else None,
                jitter=middle(deltas), pairs=len(deltas), ok=ok, errors=http_errors, issues=dict(issues),
                baseline={k: center[k] for k in ("median_ms", "limit_ms", "n")},
                anomalies=anomalies[:100], anomaly_count=len(anomalies), chart=chart,
                medians={k: middle(r.get(k) for r in rows) for k in FIELDS},
                valid={k: sum(r.get(k) is not None for r in rows) for k in FIELDS},
                latest=rows[-1] if rows else None, comparison=[compare(x) for x in (before, rows, after)])


def read(db, session, span=900, start=None, end=None):
    if span not in (60, 900, 3600, 86400) or (start is None) != (end is None):
        raise ValueError("range")
    finish = session["end"] if session["end"] is not None else time()
    if session["seconds"]:
        finish = min(finish, session["start"] + session["seconds"])
    if session["state"] == "interrupted" and session["end"] is None:
        last = db.execute("SELECT MAX(at) FROM points WHERE id=?", (session["id"],)).fetchone()[0]
        finish = min(finish, (last or session["start"]) + session["cadence"])
    if start is None:
        hi = max(session["start"], finish)
        lo = max(session["start"], hi - span)
    else:
        if not (0 < start < end <= 32503680000 and end - start <= 86400):
            raise ValueError("range")
        lo, hi = max(session["start"], start), min(finish, end)
        if hi <= lo:
            raise ValueError("outside_session")
    key = session["id"]
    def samples(left, right):
        return [unpack(r) for r in db.execute(
            "SELECT at,data FROM points WHERE id=? AND kind='sample' AND at>=? AND at<? ORDER BY at", (key, left, right))]
    rows = samples(lo, hi)
    width = min(hi - lo, 300)
    events = db.execute("SELECT at,kind FROM points WHERE id=? AND kind!='sample' AND at>=? AND at<? ORDER BY at",
                        (key, lo, hi)).fetchall()
    # Compare only earlier successes with matching scope, target, cadence and observed route.
    paths = {r["path"] for r in rows if "path" in r}
    pin = next(iter(paths)) if len(paths) == 1 else None
    for row in rows:
        row.pop("path", None)
    history = [(ms, utc, seq) for seq, utc, ms in db.execute(
        "SELECT seq,strftime('%Y-%m-%dT%H:%M:%fZ',at,'unixepoch'),json_extract(data,'$.network.elapsed_ms') "
        "FROM points WHERE id IN (SELECT id FROM sessions WHERE scope=? AND target=? AND cadence=?) "
        "AND kind='sample' AND at<? AND json_extract(data,'$.network.http_up')=1 "
        "AND json_extract(data,'$.network.path')=? "
        "AND json_extract(data,'$.network.elapsed_ms') IS NOT NULL ORDER BY at DESC LIMIT 120",
        (session["scope"], session["target"], session["cadence"], lo, pin))] if pin else []
    view = analyze(session, rows, samples(lo-width, lo), samples(hi, hi+width), lo, hi, events, history)
    return view, rows


def series(mon, key="", span=900, start=None, end=None):
    if mon is None:
        raise ValueError("monitoring_unavailable")
    with closing(connect(mon.path)) as db:
        db.execute("BEGIN")
        cursor = db.execute("SELECT * FROM sessions ORDER BY rowid DESC LIMIT 512")
        names = [c[0] for c in cursor.description]
        sessions = [dict(zip(names, r)) for r in cursor]
        result = dict(sessions=sessions, running=mon.running(), problem=mon.error, size=mon.path.stat().st_size)
        session = next((s for s in sessions if not key or s["id"] == key), None)
        if session:
            result["current"] = session
            if session["scope"]!="quality":
                result["view"], rows = read(db, session, span, start, end)
    if session and session["scope"]!="quality" and rows:
        from desktop.series_report import enrich
        enrich(session, result["view"], rows)
    return result
