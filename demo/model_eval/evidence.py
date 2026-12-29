"""The desktop verifier owns raw readings. Providers see frozen, relative hints only."""
from collections import Counter
from dataclasses import dataclass
from secrets import token_hex

from desktop.diagnosis_read import Reader
from desktop.history_read import require
from reporting.agent.local import Reading
from reporting.agent.types import Signal


@dataclass(frozen=True)
class Lane:
    role: str
    planned: int
    reply: int
    timeout: int
    unreachable: int
    missing: int
    unavailable: int


@dataclass(frozen=True)
class Hint(Reading):
    step: int = 0
    resolution: str = ""
    lanes: tuple = ()
    matched: Lane | None = None
    periods: tuple = ()
    gateway_seconds: tuple = ()


class ExperimentReader(Reader):
    slots = None

    def project(self, w, kind, value, joint):
        entry = super().project(w, kind, value, joint)
        self.resolution = value["resolution"]
        if not entry["limit"] and self.slots is None:
            self.slots = tuple(joint.slots)
        elif not entry["limit"] and kind == "events":
            require(self.slots == tuple(joint.slots))
        return entry

    def breakdown(self):
        # Split only the exact gateway samples in the validated intersection.
        counts = Counter(v for _, _, v in self.slots)
        joint = next(iter(self.facts.values()))["joint"]
        split = dict(planned=len(self.slots), reply=counts["reply"], timeout=counts["timeout"],
                     unreachable=counts["unreachable"], missing=counts["missing"],
                     unavailable=counts["offline"])
        require(sum(split.values()) == 2 * joint["rounds"] == 2 * len(self.slots))
        require(all(split[k] == joint[k] for k in ("reply", "timeout", "unreachable")))
        require(split["missing"] + split["unavailable"] == joint["unknown"])
        return split

    def observe(self, authority, call, w, wait):
        s = self.selected
        require(s.synthetic and not s.rehearsal and s.seal and authority is s.authority)
        self.archive.check(s)
        g = s.grant
        short = "r" + token_hex(6)
        require(short not in self.links)
        signal = Signal(short, "selection", w.start-g.start, w.end-g.start, "selection", "read")
        if call.name == "coverage":
            require(self.slots and (w.start, w.end) == (g.start, g.end))
            self.split = self.breakdown()
            hint = Hint(call.call_id, call.name, "derived", signal, (), step=s.cadence,
                        resolution="raw", joint=len(self.slots), matched=Lane("gateway", **self.split),
                        unknown=self.split["missing"] + self.split["unavailable"],
                        gateway_losses=self.split["timeout"] + self.split["unreachable"])
            link = "coverage"
        else:
            item = super().observe(authority, call, w, wait)
            link = item.signal.ref
            row = self.facts[link]
            base = s.origin + g.start
            hint = Hint(call.call_id, call.name, "synthetic", signal, item.limits,
                        joint=item.joint, unknown=item.unknown, gateway_losses=item.gateway_losses,
                        focus=tuple(t-g.start for t in item.focus) if item.focus else None,
                        step=s.cadence, resolution=self.resolution,
                        lanes=tuple(Lane(k, **v) for k, v in row["roles"].items()),
                        periods=tuple((p["first"]-base, p["last"]-base) for p in row["groups"]),
                        gateway_seconds=tuple(p["at"]-base for p in row["gateway_events"]))
        wait(0)
        self.archive.check(s)
        self.links[short] = link
        self.audit.append(dict(tool=call.name, source="derived" if call.name == "coverage" else "archive",
                               start=signal.start, end=signal.end, ref="e"+str(len(self.links)),
                               limitations=list(hint.limits)))
        return hint

    def answer(self, result, decision):
        """Resolve opaque references locally. Never display a partial or model-written answer."""
        rows = {}
        for claim in result.report.facts:
            key = self.links[claim.fact.ref]
            if key == "coverage":
                require(result.state == "success" and self.split == self.breakdown())
                rows["coverage"] = dict(matched=self.split, exceptions=[
                    dict(at=self.selected.origin + t, status=v) for t, _, v in self.slots if v != "reply"
                ])
            else:
                row = self.facts[key]
                require(key == row["id"] and row["source"] == "synthetic")
                rows[row["query"]] = public_row(row, result.state)
        if "coverage" in rows:
            require("events" in rows and not rows["events"]["limit"])
        return dict(facts=rows, limits=list(result.report.limits),
                    interpretation=decision["interpretation"], advice=decision["advice"])


def public_row(row, state):
    public = {k: v for k, v in row.items() if k != "id"}
    if state == "insufficient":
        public.update(joint=None, groups=[], gateway_events=[])
    return public
