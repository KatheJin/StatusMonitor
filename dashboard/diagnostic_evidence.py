"""A single selected event from the trusted production projection. No network access."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import re

from dashboard.live import Live
from reporting import grounded, rag
from reporting.evidence import Scope
from reporting.openai_provider import OUTPUT_TOKENS, RATES, URL, approval, body_for

MODEL = "gpt-5.4-mini-2026-03-17"
LANGUAGES = ("zh-CN", "ja-JP", "en-US")
EVENT = re.compile(r"(?:http_error|transport_error|slow_success|gap|shadow_anomaly|incident)-(?:[0-9]{1,12}|end)")


class Changed(ValueError):
    """Another generation or a different local knowledge version now applies."""


@dataclass(frozen=True)
class Selection:
    monitor: int
    revision: int
    start: str
    end: str
    as_of: str
    event: str

    def scope(self):
        s = Scope(self.monitor, self.revision, datetime.fromisoformat(self.start), datetime.fromisoformat(self.end))
        if ((s.monitor, s.revision) != (9, 1) or s.end-s.start > timedelta(hours=24)
                or not EVENT.fullmatch(self.event)):
            raise ValueError("Unsupported selection.")
        return s


@dataclass
class Prepared:
    identity: tuple
    report: dict
    packet: grounded.Packet
    context: rag.Context
    preview: dict
    body: bytes


def prepare(live, selection, model):
    if not isinstance(live, Live) or model not in RATES:
        raise ValueError("Unsupported source or model.")
    scope = selection.scope()
    ws = live.current()
    snap = ws.snapshot
    state = live.freshness(snap)
    if (snap.source != "production" or selection.as_of != snap.as_of.isoformat()
            or state["freshness"] != "fresh" or state["refresh_result"] != "published"):
        raise Changed("Snapshot changed or unavailable.")
    report = ws.collect(scope)[0]
    corr = report["correlation"]
    events = [e for e in corr["timeline"] if e["anchor"] == selection.event]
    if len(events) != 1:
        raise LookupError("Choose an observed event.")
    event = events[0]
    # Keep all competing hypotheses and counterevidence of this event. Aggregates
    # describe the selected period; other events do not become model inputs.
    focus = {**report, "correlation": {**corr, "timeline": [event], "timeline_omitted": 0}}
    packet = grounded.packet(focus)
    context = rag.retrieve(packet.data)
    body = (body_for(grounded.encoded(packet.data), model, with_rag=True, expected_choices=context.choices)
            if context.choices else b"")
    scope_key = dict(monitor=9, revision=1, start=scope.start.isoformat(), end=scope.end.isoformat(),
                     as_of=snap.as_of.isoformat(), event=selection.event)
    knowledge = {k: v.digest for k, v in sorted(context.cards.items())}
    generation = sha256(grounded.encoded(snap.identity)).hexdigest()
    provenance = ["production-dashboard-v1", generation, scope_key, model, rag.PROMPT, rag.OUTPUT_CONTRACT,
                  grounded.VERSION, knowledge, sorted(packet.local_refs.items()), URL]
    count = int(bool(body))
    if live.current().snapshot.identity != snap.identity:
        raise Changed("Snapshot changed during preparation.")
    preview = dict(selection=scope_key, generation=generation, model=model, prompt=rag.PROMPT, contract=rag.OUTPUT_CONTRACT,
                   knowledge=knowledge, url=URL, method="POST", max_requests=count, max_output_tokens=OUTPUT_TOKENS,
                   body_utf8=body.decode(), body_bytes=len(body), sha256=sha256(body).hexdigest(),
                   ticket=approval(body, provenance, count), status="preview" if body else "abstained",
                   reason=None if body else context.status)
    return Prepared(snap.identity, focus, packet, context, preview, body)
