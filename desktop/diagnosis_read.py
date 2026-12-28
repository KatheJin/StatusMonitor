"""Private adapter from quality-window/2 to bounded, run-local observations."""
from datetime import datetime, timezone
from math import ceil
from time import monotonic

from desktop.history_read import Budget, Unavailable, digest, reference_for, require
from desktop.quality_schedule import VALID, NO_REPLY
from reporting.agent.local import Reading
from reporting.agent.tools import Stop
from reporting.agent.types import Signal
from reporting.evidence_query import Counts, Data, Event, Pair, Query, ROLES, valid_data, valid_pair


class Joint:
    """Consume Silences.record's actual matches. Do not infer slots from span or wall time."""
    def __init__(self):
        self.counts = dict(rounds=0, reply=0, timeout=0, unreachable=0, unknown=0)
        self.slots = []

    def sample(self, slot, gateway, length):
        self.counts["rounds"] += 1
        self.counts[gateway if gateway in VALID else "unknown"] += 1
        self.slots.append((slot, length, gateway))

    def periods(self, w, counts, events, step, origin):
        failures = {(e.role, e.slot): e.status for e in events}
        simultaneous = {e.slot for e in events if e.role == "ref1" and ("ref2", e.slot) in failures}
        require(simultaneous == {s for s, _, _ in self.slots})
        groups = []
        for slot, length, status in self.slots:
            if status in NO_REPLY:
                require(failures.get(("gateway", slot)) == status)
            else:
                require(("gateway", slot) not in failures)
            if length == 1:
                groups.append([])
            groups[-1].append((slot, status))
            require(len(groups[-1]) == length)
        result = []
        for group in groups:
            first, last = group[0][0], group[-1][0]
            replies = sum(v == "reply" for _, v in group)
            unknown = sum(v not in VALID for _, v in group)
            n = len(group)
            pair = Pair(first, last, replies, n, last-first, n*step, unknown_gateway=unknown)
            require(valid_pair(pair, counts, w, step))
            require(all(s == first+i*step for i, (s, _) in enumerate(group)))
            result.append(dict(first=origin+first, last=origin+last, rounds=n, reply=replies,
                               unknown=unknown, span=pair.span_s, nominal=pair.nominal_s))
        return result


def counts_from(value, w, selected):
    rows = value["roles"]
    require(set(rows) == set(w.roles))
    counts = []
    for role in w.roles:
        lane = rows[role]
        values = lane["counts"]
        require(set(values) == set(VALID))
        c = Counts(role, **values, unavailable=lane["unavailable"], missing=lane["missing"], observer="o1")
        step = 1 if role == "gateway" else selected.cadence
        require(c.planned == lane["expected"] == ceil(w.end/step)-ceil(w.start/step)
                and c.valid == lane["valid"])
        counts.append(c)
    data = Data(tuple(counts))
    require(valid_data(data, w, Query("summary", w.alias), selected.grant))
    return data.counts


def events_from(value, w, counts, selected):
    events = []
    for row in value["detail"]:
        # Archive detail slots and observed offsets both start at this read's left edge.
        offset = row["slot"]
        observed = row["observed_ms"]
        require(type(offset) is int and row["status"] in NO_REPLY)
        require(observed is None or type(observed) is int and 0 <= observed < (value["end"]-value["start"])*1000)
        slot = w.start+offset
        require(row["role"] == "gateway" or slot % selected.cadence == 0)
        events.append(Event(row["role"], slot, None if observed is None else w.start*1000+observed,
                            row["status"]))
    require(valid_data(Data(events=tuple(events)), w, Query("events", w.alias, limit=32), selected.grant))
    require(len({(e.role, e.slot) for e in events}) == len(events))
    for c in counts:
        for status in NO_REPLY:
            require(sum(e.role == c.role and e.status == status for e in events) == getattr(c, status))
    return events


def limitation(value, counts, w):
    sources = value["sources"]
    if w.roles != ROLES:
        return "roles"
    if sources["missing"]:
        return "missing_block"
    if sources["excluded"]:
        return "boundary"
    if w.end-w.start > 3600:
        return "narrow"
    if value["resolution"] != "raw":
        return value["resolution"]
    if not any(c.valid for c in counts):
        return "empty"
    if any(c.planned and c.missing == c.planned for c in counts):
        return "roles"
    if not value["pairing"] or any(not c.valid or c.planned != c.valid for c in counts[1:]):
        return "incomplete"
    if value["truncated"]:
        return "truncated"
    return ""


class Reader:
    def __init__(self, archive, selected, budget, cancelled, deadline):
        self.archive = archive
        self.selected = selected
        self.origin = datetime.fromtimestamp(selected.origin, timezone.utc).isoformat()
        self.budget = budget
        self.deadline = deadline
        self.cancelled = cancelled
        self.facts = {}
        self.focus = None

    def observe(self, authority, call, w, wait):
        s = self.selected
        g = s.grant
        if authority is not s.authority or not authority.valid():
            raise Stop("rejected", "authorization_unavailable")
        if call.name == "window":
            # Narrow only to a period actually located by the last detail read.
            if not self.facts or self.focus != (w.start, w.end):
                raise Stop("rejected", "unverified_window")
        elif (call.name == "summary") != (not self.facts):
            raise Stop("rejected", "query_order")
        deadline = min(self.deadline, monotonic()+self.budget.step_ms/1000)
        read_budget = Budget(deadline, self.cancelled)
        joint = Joint()
        kind = "events" if call.name == "events" else "summary"
        try:
            self.archive.check(s)
            pairable = w.roles == ROLES and w.grain == 1 and w.end-w.start <= 3600
            raw = self.archive.read(s, kind, start=w.start-g.start, end=w.end-g.start,
                                    roles=w.roles, limit=32, budget=read_budget,
                                    joint_sample=joint.sample if pairable else None)
            wait(0)
            self.archive.check(s)
            payload = {k: v for k, v in raw.items() if k != "reference"}
            require(raw["reference"] == reference_for(g, kind, payload))
            entry = self.project(w, kind, raw, joint)
        except Unavailable as exc:
            if str(exc) == "read_timeout":
                raise Stop("timeout", "step_timeout") from None
            raise Stop("tool_error", "archive_changed") from None
        ref = digest((g.generation, raw["reference"], entry))
        entry["id"] = ref
        entry["query"] = call.name
        if kind == "events":
            prior = next(iter(self.facts.values()))
            require(prior["roles"] == entry["roles"])
            if not entry["limit"]:
                require(prior["joint"] == entry["joint"])
        self.facts[ref] = entry
        signal = Signal(ref, w.alias, w.start, w.end, "selection", "read")
        limit = entry["limit"]
        lane = entry["roles"].get("gateway", {})
        evidence = entry["joint"] or {}
        return Reading(call.call_id, call.name, entry["source"], signal, (limit,) if limit else (),
                       joint=evidence.get("rounds"), unknown=evidence.get("unknown", 0),
                       gateway_losses=lane.get("timeout", 0)+lane.get("unreachable", 0), focus=self.focus)

    def project(self, w, kind, value, joint):
        s = self.selected
        sources = value["sources"]
        require(set(sources) == {"raw", "minute", "missing", "excluded"}
                and all(type(n) is int and n >= 0 for n in sources.values())
                and sum(sources.values()) == ceil(w.end/60)-w.start//60)
        resolution = ("mixed" if sources["raw"] and sources["minute"] else "raw" if sources["raw"]
                      else "minute" if sources["minute"] else "none")
        require(value["resolution"] == resolution and type(value["detail"]) is list
                and (kind == "events" or not value["detail"]))
        require(value["version"] == "quality-window/2" and value["alias"] == w.alias
                and value["observer"] == "local" and value["zone"] == "UTC"
                and value["source"] == "saved-icmp" and value["rehearsal"] is s.rehearsal
                and value["grain_s"] == w.grain and value["cadence_s"] == s.cadence
                and value["start"] == s.origin+w.start and value["end"] == min(s.stop, s.origin+w.end)
                and type(value["truncated"]) is bool and type(value["pairing"]) is bool)
        counts = counts_from(value, w, s)
        reason = limitation(value, counts, w)
        source = "synthetic" if s.synthetic else "loopback" if s.rehearsal else "saved-icmp"
        roles = {c.role: dict(planned=c.planned, reply=c.reply, timeout=c.timeout, unreachable=c.unreachable,
                              missing=c.missing, unavailable=c.unavailable) for c in counts}
        result = dict(source=source, start=value["start"], end=value["end"], roles=roles, zone="UTC",
                      cadence=s.cadence, units=dict(roles="samples", joint="rounds", time="s"),
                      limit=reason, joint=None, groups=[], gateway_events=[])
        self.focus = None
        if reason:
            return result
        matched = joint.counts
        require(all(matched[k] <= getattr(counts[0], k) for k in VALID) and
                matched["unknown"] <= counts[0].missing+counts[0].unavailable and
                matched["rounds"] <= min(c.timeout+c.unreachable for c in counts[1:]))
        require((value["pair"] is None) == (matched["rounds"] == 0))
        if matched["rounds"]:
            peak = value["pair"]
            longest = max(length for _, length, _ in joint.slots)
            require(peak["rounds"] == longest and peak["span_s"] == (longest-1)*s.cadence
                    and peak["nominal_s"] == longest*s.cadence and peak["outage_s"] is None)
        result["joint"] = matched
        if kind == "events":
            events = events_from(value, w, counts, s)
            result["groups"] = joint.periods(w, counts, events, s.cadence, s.origin)
            result["gateway_events"] = [dict(at=s.origin+e.slot, status=e.status) for e in events
                                        if e.role == "gateway"]
            if matched["unknown"] and len(result["groups"]) == 1:
                a, b = joint.slots[0][0], joint.slots[-1][0]+1
                if (a, b) != (w.start, w.end):
                    self.focus = (a, b)
        return result
