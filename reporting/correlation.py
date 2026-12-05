"""Time-local diagnostic hypotheses. Operator-declared routes restrict path comparisons."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import timedelta
import math
import re

from reporting.evidence import GAP_SECONDS, SLOW_MS
from reporting.signals import OUTCOMES, moment

MAX_EVENTS = 128
LABEL = {
    "network_contention": "可能存在网络带宽竞争",
    "host_contention": "可能存在宿主机资源竞争",
    "external_path": "可能存在路径故障",
    "target_path": "需排查目标端点的访问路径",
    "target_failure": "可能存在目标服务侧故障",
    "sampling_interruption": "观测到采样中断",
    "insufficient": "证据不足，无法确定原因",
}
NEXT = {
    "network_contention": "核对目标实际路由、独立对照路径的延迟及同一网卡的队列或丢包。",
    "host_contention": "对齐目标处理耗时与进程 CPU、磁盘排队或分页证据。",
    "external_path": "比较同路径的独立端点、DNS 和目标侧日志。",
    "target_path": "在 Monitoring Worker 的网络位置复核失败阶段，并比较独立端点。",
    "target_failure": "检查目标及其代理的请求日志，并比较独立路径。",
    "sampling_interruption": "核对电源日志、Worker 运行记录与数据库写入时段。",
    "insufficient": "在相同 UTC 区间补采目标日志与独立对照路径。",
}
LIMIT = "时间相近只能建立候选关联；单次观测不能确认根因。"
PATH_UNKNOWN = "缺少同路径的独立对照，无法区分外部路径故障与目标服务故障。"


def anchors(scope, rows, authorization, incidents):
    """Bound timeline size independently of exact full-period aggregate counts."""
    events = []
    counts = Counter()

    def emit(kind, source, start, end, key, value, unit, boundary=None):
        counts[kind] += 1
        if len(events) < MAX_EVENTS:
            events.append(dict(id=f"{kind}-{key}", source=source, scope=f"monitor-{scope.monitor}-r{scope.revision}",
                               event_at=start.isoformat(), end_at=end.isoformat(), metric=kind,
                               value=value, unit=unit, interval_s=(end-start).total_seconds(),
                               quality="ok", reason=None, **({"boundary":boundary} if boundary else {})))

    prev = scope.start
    saw_check = False
    for row in rows:
        at, key = row["checked_at"], row["id"]
        gap = (at-prev).total_seconds()
        if gap > GAP_SECONDS:
            emit("gap", "checks", prev, at, key, gap, "s", None if saw_check else "left")
        ms = row["response_time_ms"]
        if not row["is_up"]:
            code = row["status_code"]
            if code is not None and 100 <= code <= 599:
                emit("http_error", "checks", at, at, key, code, "status")
            else:
                emit("transport_error", "checks", at, at, key, row["error_category"] or "unknown", "category")
        elif ms is not None and math.isfinite(ms) and ms >= SLOW_MS:
            emit("slow_success", "checks", at, at, key, ms, "ms")
        if (authorization and key >= authorization["first_id"]
                and (authorization["last_id"] is None or key <= authorization["last_id"])
                and row["prediction"] == "anomaly"):
            emit("shadow_anomaly", "shadow", at, at, key, 1, "decision")
        saw_check = True
        prev = at
    gap = (scope.end-prev).total_seconds()
    if gap > GAP_SECONDS:
        emit("gap", "checks", prev, scope.end, "end", gap, "s", "right" if saw_check else "both")
    for item in incidents:
        at = max(scope.start, item["opened_at"])
        end = min(scope.end, item["ended"] or scope.end)
        emit("incident", "incidents", at, end, item["id"], 1, "incident")
    if incidents and "total" in incidents[0]:
        counts["incident"] = incidents[0]["total"]
    return dict(events=events, counts=dict(counts), omitted=sum(counts.values())-len(events))


def correlate(evidence, signals, route="unknown", adapter=None, capture_status="not_requested"):
    if (route not in {"local", "external", "isolated", "unknown"}
            or (adapter is not None and (route != "external" or not re.fullmatch(r"nic-[a-f0-9]{12}",adapter)))):
        raise ValueError("Invalid route binding.")
    scope = evidence["scope"]
    start, end, snapshot = (moment(scope[k]) for k in ("start", "end", "snapshot_at"))
    series = defaultdict(list)
    refs = {}
    relevant = []
    for item in signals:
        at = moment(item.event_at)
        if start <= at < end and moment(item.observed_at) <= snapshot:
            relevant.append(item)
            series[item.metric, item.scope].append((at, item))
    for items in series.values():
        items.sort(key=lambda pair: pair[0])
    def ref(item):
        refs[item.id] = asdict(item)
        return item.id

    # Path comparisons can stand on their own during a healthy HTTP period.
    # Their IDs must still resolve in the same evidence index as event references.
    for item in relevant:
        if item.source == "network_probe":
            ref(item)

    summaries = {"host": {}, "network": {}}
    for (metric, component), items in sorted(series.items()):
        if items[0][1].source not in {"windows", "power_log", "control","docker_stats"}:
            continue
        group = "network" if component.startswith("nic-") or metric in {"control_reachable","physical_adapters"} else "host"
        valid = [v for _, v in items if v.quality == "ok"]
        entry = dict(quality_counts=dict(Counter(v.quality for _, v in items)), unit=items[0][1].unit,
                     last_evidence=ref(items[-1][1]))
        if valid:
            peak = max(valid, key=lambda v: v.value)
            entry.update(maximum=peak.value, maximum_evidence=ref(peak))
        summaries[group][f"{component}/{metric}"] = entry

    timeline = []
    source = evidence.get("anchors", {"events": [], "counts": {}, "omitted": 0})
    for event in sorted(source["events"], key=lambda e: (e["event_at"], e["id"])):
        eid, kind = event["id"], event["metric"]
        refs[eid] = dict(**event, observed_at=scope["snapshot_at"])
        at, through = moment(event["event_at"]), moment(event["end_at"])
        nearby, offsets = {}, {}
        power = []
        excluded = []
        for (metric, component), items in series.items():
            if metric in {"suspend", "resume", "unclean_boot"}:
                if kind == "gap":
                    lo = bisect_left(items, at, key=lambda pair: pair[0])
                    hi = bisect_right(items, through, key=lambda pair: pair[0])
                    power.extend(v for _, v in items[lo:hi] if v.quality == "ok")
                continue
            # For intervals, resource samples at an edge cannot describe the whole interval.
            if kind in {"gap", "incident"}:
                if items[0][1].source == "prometheus":
                    lo = bisect_left(items, at, key=lambda pair: pair[0])
                    hi = bisect_right(items, through, key=lambda pair: pair[0])
                    if lo < hi:
                        stamp, item = items[hi-1]
                        nearby[metric, component] = item
                        offsets[ref(item)] = (through-stamp).total_seconds()
                continue
            pos = bisect_right(items, at, key=lambda pair: pair[0])
            if pos == 0:
                continue
            stamp, item = items[pos-1]
            age = (at-stamp).total_seconds()
            ttl = 30 if item.source in {"prometheus","network_probe"} else min(30, max(5, 2 * item.interval_s))
            if age > ttl or item.quality != "ok":
                excluded.append(dict(evidence=ref(item),reason=item.reason or "outside_alignment",age_s=age))
                continue
            nearby[metric, component] = item
            offsets[ref(item)] = age
        aligned = [ref(v) for v in nearby.values()]
        candidates = []
        def candidate(code, support=(), contrary=(), missing=()):
            candidates.append(dict(code=code, title=LABEL[code], supporting=[eid, *map(ref, support)],
                                   contradictory=list(map(ref, contrary)), missing=list(missing),
                                   alignment=("within_gap" if power and code=="sampling_interruption" else
                                              "prior_sample" if support or contrary else "event_only"),
                                   next_check=NEXT[code], limitation=LIMIT))
        if kind == "gap":
            candidate("sampling_interruption", power, missing=["缺少独立的 Worker 与写入端记录，空档原因未知。"])
        if kind in {"slow_success", "http_error", "transport_error"}:
            hot = []
            for metric, component, threshold in (("cpu","host",85), ("read_latency","disk-total",20),
                                                 ("write_latency","disk-total",20)):
                v = nearby.get((metric, component))
                if v and v.value >= threshold:
                    hot.append(v)
            for v in hot:
                extra = [p for (m,_),p in nearby.items() if kind=="slow_success" and
                         ((v.metric=="cpu" and m=="process_cpu" and p.value>=80) or
                          (v.metric!="cpu" and m in {"process_read","process_write"} and p.value>0))]
                candidate("host_contention", [v,*extra[:2]], missing=["进程 I/O 包括多类设备，实际磁盘归属仍需核实。"]
                          if extra else ["缺少进程归属与排队证据。"])
            if adapter:
                link = nearby.get(("link_up", adapter))
                for direction in ("rx", "tx"):
                    rate = nearby.get((direction, adapter))
                    capacity = nearby.get((direction+"_capacity", adapter))
                    discarded=nearby.get((direction+"_discards",adapter))
                    pressure=(rate and capacity and (not link or link.value == 1)
                            and rate.event_at == capacity.event_at and capacity.value > 0
                            and rate.value*8 >= .8*capacity.value)
                    if kind=="slow_success" and discarded and discarded.value>0:
                        candidate("network_contention", [discarded,*([rate,capacity] if pressure else [])],
                                  missing=["丢弃并不能确定队列深度、流量来源或请求延迟的原因。"])
                    elif pressure:
                        candidate("network_contention", [rate, capacity], missing=["链路速率为协商值，缺少队列或丢包证据。"])
            control = nearby.get(("control_reachable", {"external":"external-control",
                                                       "isolated":"isolated-control"}.get(route)))
            observed_pair = False
            if kind=="transport_error":
                failures={"dns_failure","tcp_failure","tls_failure","request_timeout"}
                for (metric,component),probe in nearby.items():
                    if metric!="target_probe_result" or OUTCOMES[probe.value] not in failures:
                        continue
                    peer=nearby.get(("control_probe_result",component))
                    if peer and abs((moment(peer.event_at)-moment(probe.event_at)).total_seconds())>10:
                        peer=None
                    # A working control narrows the next investigation. A failing
                    # control weighs against a target-only explanation.
                    support=[probe]
                    against=[]
                    if peer and OUTCOMES[peer.value]=="http_ok":
                        support.append(peer)
                        observed_pair = True
                    elif peer and OUTCOMES[peer.value] in failures:
                        against.append(peer)
                        observed_pair = True
                    candidate("target_path",support,against,["独立探针的失败阶段仍需在原检查路径复核。"])
            if kind == "transport_error" and control and control.value == 0:
                candidate("external_path", [control], missing=["目标和对照的共同路径范围仍需核验。"])
            if kind == "http_error" or (kind == "transport_error" and control and control.value == 1):
                support = [control] if control and control.value == 1 else []
                contrary = [control] if control and control.value == 0 else []
                if kind=="http_error":
                    for (metric,component),probe in nearby.items():
                        if metric!="target_probe_result":
                            continue
                        outcome=OUTCOMES[probe.value]
                        status=nearby.get(("target_probe_http_status",component))
                        if (outcome=="http_status_error" and status and status.event_at==probe.event_at
                                and status.value==event["value"]):
                            support.append(status)
                        elif outcome=="http_ok":
                            contrary.append(probe)
                        peer=nearby.get(("control_probe_result",component))
                        if peer and abs((moment(peer.event_at)-moment(probe.event_at)).total_seconds())<=10:
                            if OUTCOMES[peer.value]=="http_ok":
                                support.append(peer)
                            elif OUTCOMES[peer.value]!="http_redirect":
                                contrary.append(peer)
                candidate("target_failure", support, contrary, ["缺少应用与中间代理日志。"])
            if kind == "transport_error" and not control and not observed_pair:
                candidate("insufficient", missing=[PATH_UNKNOWN if route != "local" else
                                                   "缺少本地路径与目标侧观测；本地 HTTP 未测试外部路径。"])
        if not candidates:
            candidate("insufficient", missing=["缺少能区分候选原因的独立观测。"])
        timeline.append(dict(anchor=eid, at=event["event_at"], kind=kind, aligned=aligned,
                             age_seconds=offsets, excluded=excluded, candidates=candidates,
                             **({"boundary":event["boundary"]} if event.get("boundary") else {})))
    # Join predictions to their exact check even for identical timestamps. Incidents use overlap only.
    for event in timeline:
        e = refs[event["anchor"]]
        event["related"] = []
        for other in source["events"]:
            if other["id"] == e["id"]:
                continue
            same_check = ({e["source"],other["source"]} == {"checks","shadow"} and e["metric"] != "gap"
                          and other["metric"] != "gap" and e["id"].split("-",1)[1] == other["id"].split("-",1)[1])
            if e["interval_s"] > 0:
                reaches_start = e["end_at"] > other["event_at"]
            else:
                reaches_start = e["event_at"] >= other["event_at"]
            overlaps = (other["metric"] == "incident" and e["metric"] != "incident"
                        and reaches_start and e["event_at"] < other["end_at"])
            if same_check or overlaps:
                event["related"].append(other["id"])
    return dict(version="monitor-correlation-v1", route=route, capture_status=capture_status,
                summary=summaries, timeline=timeline, evidence=refs, counts=source["counts"],
                timeline_omitted=source["omitted"], observations_in_period=len(relevant))
