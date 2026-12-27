"""Mergeable minute distributions. No interpolation across a missing observation."""
from collections import Counter, deque
from math import ceil

from desktop.quality_diagnosis import Findings, describe_minute
from desktop.quality_schedule import ECHOES, NO_REPLY, VALID, lanes

HOST = ("cpu", "available_memory", "read_latency", "write_latency", "rx", "tx", "links")


def bad(row):
    return row["status"] in NO_REPLY or bool(row.get("spike"))


def numeric(values):
    return [x for x in values if x is not None]


def direction(states):
    if None in states.values():
        return "uncertain"
    gateway, a, b = (states[k] for k in ECHOES[:3])
    if gateway and a and b:
        return "local"
    if not gateway and a and b:
        return "shared"
    if not gateway and not a and not b:
        return "target" if states.get("custom") else "clear"
    return "mixed"


def hist(values):
    return list(Counter(values).items())


def quantile(counts, fraction):
    n = sum(counts.values())
    if n:
        pos = (n - 1) * fraction
        total = 0
        lower = None
        for value, count in sorted(counts.items()):
            total += count
            if lower is None and total > int(pos):
                lower = value
            if total > ceil(pos):
                return round(lower + (value - lower) * (pos - int(pos)), 2)


def runs(items, step):
    groups = []
    for slot, at in items:
        if groups and groups[-1][1] + step == slot:
            groups[-1][1::2] = [slot, at]
        else:
            groups.append([slot, slot, at, at])
    return groups


def summarize(rows, spec, origin, lo, hi):
    """[lo, hi) in scheduled seconds. Actual wall times accompany all event boundaries."""
    rates = lanes(spec)
    index = {k: {} for k in rates}
    for r in rows:
        if lo <= r["slot"] < hi:
            index[r["role"]][r["slot"]] = r
    result = {}
    flags = {}
    incident = set()
    for role, step in rates.items():
        table = index[role]
        slots = range(ceil(lo / step)*step, ceil(hi), step)
        states = Counter(r["status"] for r in table.values())
        summary = result[role] = dict(n=len(slots), counts=dict(states),
            gaps=runs(((i, origin+i) for i in slots if i not in table), step))
        if not table:
            continue
        ordered = sorted(table.values(), key=lambda r:r["slot"])
        last = ordered[-1]
        summary["last"] = [last["at"], last["status"], last.get("rtt"), last.get("baseline"), bad(last)]
        if role == "web":
            summary.update(dns=sum(r.get("dns") == "resolved" for r in ordered),
                           ok=sum(r.get("ok") is True for r in ordered))
            continue
        if role == "host":
            continue
        flags[role] = {s:bad(r) if r["status"] in VALID else None for s,r in table.items()}
        for s,r in table.items():
            if bad(r) or r["status"]=="offline":
                incident.update(range(s, s+step))
        replies = {s:r["rtt"] for s,r in table.items() if r["status"] == "reply"}
        failed = [r for r in ordered if r["status"] in NO_REPLY]
        high = [r for r in ordered if r.get("spike")]
        events = runs(((r["slot"], r["at"]) for r in ordered if bad(r) or r["status"]=="offline"), step)
        def good(s):
            return table[s]["at"] if flags[role].get(s) is False else None
        summary.update(rtt=hist(replies.values()), spikes=len(high),
            raised=sum(r["rtt"] for r in high),
            delta=hist(abs(v-replies[s-step]) for s,v in replies.items() if s-step in replies),
            streaks=runs(((r["slot"],r["at"]) for r in failed),step),
            events=[e+[good(e[0]-step),good(e[1]+step)] for e in events],
            first=[ordered[0]["slot"],good(ordered[0]["slot"]),replies.get(ordered[0]["slot"])],
            tail=[last["slot"],good(last["slot"]),replies.get(last["slot"])])
    echoes = [r for r in rates if r in ECHOES]
    votes = Counter()
    for i in range(ceil(lo/spec["cadence"])*spec["cadence"],ceil(hi),spec["cadence"]):
        votes[direction({r:flags.get(r,{}).get(i) for r in echoes})] += 1
    groups = {"normal":[], "during":[], "unknown":[]}
    for s,r in index["host"].items():
        if r["status"] != "host":
            continue
        values = dict(r["values"])
        values["links"] = sum(x["up"] for x in r["interfaces"]) if r["interfaces"] else None
        # A counter covers the preceding interval. Include overlap with brief failures.
        start = max(lo, s - (r.get("interval") or 0))
        overlap = any(start <= i <= s for i in incident)
        observed = all(flags.get(k,{}).get(s-s%rates[k]) is False for k in echoes)
        groups["during" if overlap else "normal" if observed else "unknown"].append(values)
    host = {}
    for group, samples in groups.items():
        if samples:
            host[group] = {k:[len(v),round(sum(v),2),min(v),max(v)] for k in HOST
                           if (v:=numeric(x.get(k) for x in samples))}
    return dict(roles=result, votes=dict(votes), host=host, diagnostic=describe_minute(index),
                incidents=runs(((i,origin+i) for i in sorted(incident) if i < hi),1))


def extend(groups, episode, step, key):
    start, end, left, right, *extra = episode
    if groups and groups[-1]["session"] == key and groups[-1]["end"] + step == start:
        groups[-1].update(end=end, last=right, recovery=extra[1] if extra else None)
    else:
        groups.append(dict(session=key,start=start,end=end,first=left,last=right,
                           previous=extra[0] if extra else None,recovery=extra[1] if extra else None))


class Totals:
    def __init__(self, spec):
        self.rates = lanes(spec)
        self.findings = Findings(spec)
        self.spec = spec
        self.roles = {k:dict(n=0,counts=Counter(),rtt=Counter(),delta=Counter(),spikes=0,
                            raised=0,ok=0,dns=0,events=deque(maxlen=100),gaps=deque(maxlen=100),
                            streaks=deque(maxlen=1),longest=0,tail=None,last=None)
                      for k in lanes(spec)}
        self.votes = Counter()
        self.host = {}
        self.incidents = self.short = self.length = 0
        self.duration = 0
        self.latest = None

    def add(self, summary, key, at=None):
        self.findings.add(summary,key,at)
        for k,n in summary["votes"].items():
            self.votes[k] += n
        for group, data in summary["host"].items():
            totals = self.host.setdefault(group,{})
            for k,(n,total,low,high) in data.items():
                if k in totals:
                    a,b,c,d = totals[k]
                    n,total,low,high = a+n,b+total,min(low,c),max(high,d)
                totals[k] = [n,total,low,high]
        for start,end,at,_ in summary["incidents"]:
            if not self.latest or self.latest[:2] != [key,start-1]:
                self.incidents += 1
                self.latest = [key,end,at]
                self.length = 0
            if 0 < self.length <= 3:
                self.short -= 1
            self.length += end-start+1
            if self.length <= 3:
                self.short += 1
            self.latest[1] = end
            self.duration += end-start+1
        for role, step in self.rates.items():
            a, b = self.roles[role], summary["roles"][role]
            for k,n in b["counts"].items():
                a["counts"][k] += n
            for k in ("n","ok","dns","spikes","raised"):
                a[k] += b.get(k,0)
            for k in ("delta","rtt"):
                hist = a[k]
                for value,n in b.get(k,()):
                    hist[value] += n
            if "last" in b:
                a["last"] = b["last"]
            if "first" in b:
                first, good, rtt = b["first"]
                if a["tail"] and a["tail"][:2] == [key,first-step]:
                    _,_,prev,prior = a["tail"]
                    if prior is not None and rtt is not None:
                        a["delta"][abs(rtt-prior)] += 1
                    if good is not None and a["events"] and a["events"][-1]["end"] == first-step and a["events"][-1]["session"] == key:
                        a["events"][-1]["recovery"] = good
                    if prev is not None and b["events"] and b["events"][0][0] == first:
                        b["events"][0][4] = prev
                a["tail"] = [key,*b["tail"]]
            for k in ("events","gaps","streaks"):
                for episode in b.get(k,()):
                    extend(a[k],episode,step,key)
                    if k == "streaks":
                        streak = a[k][-1]
                        a["longest"] = max(a["longest"],1+(streak["end"]-streak["start"])//step)

    def finish(self):
        output = {}
        unsuitable = False
        for role,a in self.roles.items():
            counts, rtt = a["counts"], a["rtt"]
            missing = max(0,a["n"]-sum(counts.values()))
            valid = sum(counts[k] for k in VALID) if role in ECHOES else counts["host"] if role=="host" else counts["dns"]+counts["https"]
            missed = valid-counts["reply"] if role in ECHOES else 0
            muted = missed >= 20 and not rtt
            unsuitable |= muted
            normal = counts["reply"]-a["spikes"]
            output[role] = dict(counts=counts,expected=a["n"],valid=valid,missing=missing,
                unavailable=sum(counts.values())-valid,
                coverage=round(valid/a["n"],4) if a["n"] else None,unsuitable=muted,
                median=quantile(rtt,.5),p95=quantile(rtt,.95),maximum=max(rtt,default=None),
                jitter=quantile(a["delta"],.5),spikes=a["spikes"],streak=a["longest"],
                normalMean=round((sum(x*n for x,n in rtt.items())-a["raised"])/normal,2) if normal else None,
                spikeMean=round(a["raised"]/a["spikes"],2) if a["spikes"] else None,
                noReply=round(missed/valid,5) if valid and role in ECHOES else None,
                last=a["last"],events=list(a["events"]),gaps=list(a["gaps"]),
                https=a["ok"]/counts["https"] if counts["https"] else None,resolved=a["dns"])
        host = {g:{k:dict(n=n,avg=round(total/n,2),low=low,high=high) for k,(n,total,low,high) in data.items()}
                for g,data in self.host.items()}
        return dict(roles=output,host=host,findings=self.findings.finish(quantile),shortIntervals=self.short,votes={"uncertain":sum(self.votes.values())}
                    if unsuitable or self.spec.get("rehearsal") else self.votes, incidents=self.incidents,
                    duration=self.duration,latest=self.latest[2] if self.latest else None)
