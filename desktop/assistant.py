"""Codex entry point. History access is always resolved from live desktop grants."""
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta
import math
import os
import re
import secrets
import sys
from time import monotonic, sleep

from desktop.assistant_config import BUILD, VERSION, Link, presence, signal
from desktop.history_read import Archive, Unavailable, require
from desktop.history_share import Store, bind
from desktop.history_stdio import ALIAS, schema, serve_history, tools

PERIODS = ["today", "yesterday", "yesterday_evening", "last_7_days", "last_week",
           "same_day_last_week", "date", "all"]
START, STATUS, STOP, RESULT = ("start_monitoring", "get_monitoring_status", "stop_monitoring",
                               "get_monitoring_result")
TASK = dict(task_id=dict(type="string", pattern="^[0-9a-f]{32}$"))
CONNECTION = "get_connection_status"
COMPARE = "compare_monitoring_result"
RECOVERY = {
    "desktop_closed": f"Open the registered Status Monitor {VERSION} desktop, then check the connection again.",
    "different_version": "Another copy is open. Let existing monitoring finish, exit that copy yourself, "
                         f"then open the registered {VERSION} copy.",
    "control_unavailable": f"Wait for {VERSION} to finish starting. If still unavailable, check Settings, "
                           "reconnect in this copy and start a new Codex chat.",
    "approval_timeout": "No approval received. Confirm in the app or allow one background check first.",
    "approval_expired": "Background permission ended or the route changed. Ask the owner to authorize again.",
    "already_monitoring": "Keep the existing check running. Do not start or stop it.",
    "busy": "Another request owns the current check or result. Wait for it to expire.",
    "connection_changed": "This chat uses an earlier connection. Open a new Codex chat. If needed, choose "
                          "Connect AI in the intended copy, then restart Codex.",
    "declined": "The owner declined. Stop without retrying.",
    "route_unavailable": "Check the local network connection and authorize again when it is stable.",
    "consumed": "The approved plan could not start safely. No automatic retry. Check the route and disk.",
    "result_timeout": "The result was not available in time. Report the timeout without starting again.",
    "result_unavailable": "The check did not return usable measurements. Do not infer a result.",
    "check_failed": "This check was interrupted. Do not report measurements for it.",
}


def local(stamp):
    return datetime.fromtimestamp(stamp).astimezone().isoformat(timespec="seconds")


def bounds(args, now):
    require(not set(args)-{"period", "date"} and args.get("period") in PERIODS, "invalid")
    period = args["period"]
    require(("date" in args) == (period == "date"), "invalid")
    today = datetime.fromtimestamp(now).date()
    day = timedelta(days=1)
    monday = today - timedelta(days=today.weekday())
    if period == "all":
        return None
    if period == "date":
        try:
            picked = date.fromisoformat(args["date"])
            require(picked.isoformat() == args["date"] and 1971 <= picked.year <= 2100, "invalid")
        except (ValueError, TypeError):
            raise Unavailable("invalid") from None
    else:
        picked = {"today": today, "yesterday": today-day, "yesterday_evening": today-day,
                  "last_7_days": today-6*day, "last_week": monday-7*day,
                  "same_day_last_week": today-7*day}[period]
    end = {"last_week": monday, "last_7_days": today+day}.get(period, picked+day)
    # Resolve each local boundary independently. A calendar day can be 23 or 25 hours.
    return (datetime.combine(picked, time(18 if period == "yesterday_evening" else 0)).timestamp(),
            datetime.combine(end, time()).timestamp())


def find(rows, args, now):
    span = bounds(args, now)
    matches = []
    for row in sorted(rows, key=lambda x: x["start"], reverse=True):
        a, b, grain = row["start"], row["end"], row["grain_s"]
        lo, hi = (max(a, span[0]), min(b, span[1])) if span else (a, b)
        if hi <= lo:
            continue
        start = math.ceil((lo-a)/grain)*grain
        end = (math.ceil if hi == b else math.floor)((hi-a)/grain)*grain
        if end <= start:
            continue
        matches.append(dict(alias=row["alias"], local_start=local(a+start),
                            local_end=local(min(b, a+end)), start=start, end=end,
                            full=start == 0 and a+end >= b, grain_s=grain,
                            compare=row["compare"], roles=row["roles"]))
    return dict(local_now=local(now), period=args["period"],
                requested_local=[local(t) for t in span] if span else None,
                windows=matches, shared_count=len(rows),
                coverage="shared_windows_only" if matches else "insufficient_shared_history")


def catalog():
    discovery = schema("find_sessions", "Start here for local dates. Newest shared windows first. "
                       "yesterday_evening starts at 18:00, last_week is Monday to Sunday. "
                       "Use period=date plus YYYY-MM-DD for a specific date. Pass returned start/end "
                       "as offsets to summaries, history or incidents. Never infer stability from absence.",
                       {"period": {"enum": PERIODS}, "date": {"type": "string", "maxLength": 10}},
                       ("period",))
    status = schema(CONNECTION, "Check this MCP connection before a fresh test. Shows shared history, "
                    "actual control availability, version conflicts and approval separately. No probes.", {}, ())
    start = schema(START, "Only on explicit user request. Check get_connection_status first. Ask the "
                   "registered desktop for ONE standard 60-second check. Consumes one background grant "
                   "or waits for local approval. Read progress with get_monitoring_status and always "
                   "collect measurements with get_monitoring_result. On failure report it and stop.",
                   {"request_id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$"}}, ("request_id",))
    start["annotations"].update(readOnlyHint=False, openWorldHint=True)
    stop = schema(STOP, "Stop only this connection's own check at the user's request.", TASK, ("task_id",))
    stop["annotations"].update(readOnlyHint=False, destructiveHint=True)
    history = tools()
    summary = next(item for item in history if item["name"] == "get_session_summary")
    summary["description"] += (" With approved full roles and second-level data, simultaneous counts "
                               "matched unanswered rounds up to six hours per request. Offsets are from "
                               "shared start. Use get_incidents with margin for local context. Unknown "
                               "does not mean zero. For longer windows, sections=true returns 15-minute summaries "
                               "instead of one total. Max six hours. Use only alias, optional start/end "
                               "and sections. Inspect gaps or affected offsets with history or incidents.")
    summary["inputSchema"]["properties"]["sections"] = {"type": "boolean"}
    compare = schema(COMPARE, "After get_monitoring_result, compare this completed check to a whole "
                     "shared window with compare=true. Matched roles only, durations can differ.",
                     dict(alias=ALIAS, **TASK), ("alias", "task_id"))
    return [status, discovery, *history, compare, start, schema(STATUS, "Progress only. To wait for measurements "
            "call get_monitoring_result.", TASK, ("task_id",)),
            stop, schema(RESULT, "Wait for this check to finish (up to 70 seconds) and return its "
                         "measured summary. No access to other tasks. Stopped runs are partial.",
                         TASK, ("task_id",))]


def exchange(channel, message):
    from desktop import control_pipe as pipe
    for _ in range(6):
        try:
            with pipe.client(channel) as (handle, verify):
                verify()
                pipe.send(handle, message)
                response = pipe.receive(handle, verify)
                # DisconnectNamedPipe drops unread bytes. Confirm delivery before
                # the listener detaches this short-lived, authenticated peer.
                pipe.send(handle, {"received": True})
                return response
        except OSError:
            sleep(.08)
    try:
        reason = pipe.desktop_state(os.getenv("STATUS_MONITOR_PRACTICE") == "1")
    except OSError:
        reason = "control_unavailable"
    raise Unavailable(reason)


class Survey(Store):
    """Keep the same budget, snapshot, rate limits and post-read checks as ordinary summaries."""

    joint_details = True

    def query(self, name, args, items, budget):
        if name == COMPARE:
            require(set(args) == {"alias"}, "invalid")
            require(any(i["alias"] == args["alias"] and i["compare"] for i in items))
            return super().query("get_session_summary", args, items, budget)
        if name != "get_session_summary" or "sections" not in args:
            return super().query(name, args, items, budget)
        args = args.copy()
        split = args.pop("sections")
        require(type(split) is bool, "invalid")
        if not split:
            return super().query(name, args, items, budget)
        require(set(args) <= {"alias", "start", "end"}, "invalid")
        item = next((i for i in items if i["alias"] == args.get("alias")), None)
        require(item)
        view = bind(self.archive, item, budget)
        size = item["end"] - item["start"]
        lo, hi = args.get("start", 0), args.get("end", size)
        require(type(lo) is type(hi) is int and 0 <= lo < hi <= size, "invalid")
        require(hi-lo <= 21600, "narrow_window")
        require(lo % item["grain"] == hi % item["grain"] == 0, "missing_granularity")
        sections = []
        for begin in range(lo, hi, 900):
            end = min(begin+900, hi)
            row = self.archive.read(view, "summary", start=begin, end=end, budget=budget, joint_details=True)
            roles = {name: {k: v for k, v in r.items() if k in (
                "expected", "valid", "missing", "unavailable", "noReply", "p95", "maximum")}
                for name, r in row["roles"].items()}
            section = dict(start=begin, end=end, roles=roles, sources=row["sources"])
            joint = row.get("simultaneous")
            if joint:
                section.update(joint_rounds=joint["rounds"], joint_state=joint["state"])
            sections.append(section)
        return dict(alias=item["alias"], scanned=[lo, hi], sections=sections,
                    rehearsal=view.rehearsal, units="ms", limits=["icmp_only", "cause_unknown"])


class Assistant:
    version = VERSION
    instructions = ("Use only explicitly shared evidence. Find sessions by local dates without asking "
                    "for IDs. Check coverage, missing samples and counterexamples. Compare only approved "
                    "full windows; baseline hours are UTC. A missing reply is not proof of application "
                    "loss or cause. Rehearsals are demonstrations, never evidence of Internet quality. "
                    "Compare like roles and state both durations. A normal minute cannot establish long-term "
                    "improvement. Never infer round-level events from minute totals. Distinguish missing, "
                    "unavailable and unanswered. Never run a new check without the user's explicit request. "
                    "Check get_connection_status "
                    "before starting. Only use these MCP tools. Never use GUI, files, commands, screenshots or "
                    "alternate probes. Explain recovery in the user's language without internal codes. "
                    "Report any failure to the user, do not retry via another "
                    "method. Only get_monitoring_result returns evidence for a new check.")
    tools = staticmethod(catalog)

    def __init__(self, link, ticket, stack):
        self.link, self.ticket, self.stack = link, ticket, stack
        self.session = secrets.token_hex(16)
        self.completed = None
        self.store = Survey(link.home/"History"/"network.db", Archive(link.home/"Monitoring"/"series.db"))

    def check(self):
        require(self.link.valid(self.ticket), "connection_changed")

    def online(self):
        self.check()
        self.stack.enter_context(signal(self.ticket))
        self.stack.enter_context(signal(presence(self.ticket)))

    @staticmethod
    def failure(code):
        if code in RECOVERY:
            return dict(error=code, recovery=RECOVERY[code], fallback_allowed=False)

    def connection(self, budget):
        history = {"state": "unavailable"}
        if self.store.file.is_file():
            try:
                rows = self.store.read("list_sessions", {}, budget)["sessions"]
                history = dict(state="shared" if rows else "no_grants", shared_count=len(rows))
            except (Unavailable, OSError):
                pass
        try:
            live = exchange("Assistant." + self.ticket, dict(session=self.session, name=CONNECTION, args={}))
        except Unavailable as exc:
            live = dict(state=str(exc), ready=False, approval="unavailable", recovery=RECOVERY[str(exc)])
        return dict(server=BUILD, history=history, live=live, fallback_allowed=False)

    def compare(self, args, budget):
        require(set(args) == {"alias", "task_id"} and self.completed and
                args["task_id"] == self.completed, "invalid")
        # Never persist either side. Ask the task owner again in case the operator revoked.
        current = self.monitor(RESULT, {"task_id": self.completed}, budget)
        if current.get("state") != "complete" or "summary" not in current:
            return {"error": current.get("error", "result_unavailable")}
        live = current["summary"]
        prior = self.store.read(COMPARE, {"alias": args["alias"]}, budget)
        require(prior["rehearsal"] == live["rehearsal"] is False)
        rows = {}
        for role, old in prior["roles"].items():
            if role not in live["roles"]:
                continue
            new = live["roles"][role]
            fields = ("valid", "missing", "unavailable", "noReply", "expected", "median", "p95", "maximum")
            rows[role] = {k: dict(history=old[k], current=new[k]) for k in fields if k in old and k in new}
        require(rows)
        return dict(state="compared", roles=rows, history_s=prior["active_s"], current_s=live["active_s"],
                    units="ms", limits=["different_windows", "descriptive_only", "path_equivalence_unknown",
                                       "short_check_cannot_establish_improvement", "icmp_only", "cause_unknown"])

    def read(self, name, args, budget):
        self.check()
        if name == CONNECTION:
            require(not args, "invalid")
            value = self.connection(budget)
        elif name in (START, STATUS, STOP, RESULT):
            value = self.monitor(name, args, budget)
            if "error" in value:
                value.update(self.failure(value["error"]) or {})
            elif name == RESULT and value.get("state") == "complete" and "summary" in value:
                self.completed = args["task_id"]
        else:
            if not self.store.file.is_file():
                raise Unavailable("profile_unavailable")
            try:
                if name == COMPARE:
                    value = self.compare(args, budget)
                elif name == "find_sessions":
                    rows = self.store.read("list_sessions", {}, budget)["sessions"]
                    value = find(rows, args, self.store.archive.now())
                else:
                    value = self.store.read(name, args, budget)
            except Unavailable as exc:
                if str(exc) == "archive_unavailable":
                    raise Unavailable("history_unavailable") from None
                raise
        self.check()
        return value

    def monitor(self, name, args, budget):
        key, pattern = ("request_id", "[A-Za-z0-9_-]{1,64}") if name == START else ("task_id", "[0-9a-f]{32}")
        require(set(args) == {key} and type(args[key]) is str and re.fullmatch(pattern, args[key]), "invalid")
        end = monotonic() + (70 if name == RESULT else 48)
        message = dict(session=self.session, name=name, args=args)
        while True:
            self.check()
            require(not budget.cancelled(), "cancelled")
            result = exchange("Assistant." + self.ticket, message)
            waiting = ((name == START and result.get("state") == "awaiting_approval")
                       or (name == RESULT and result.get("state") in ("running", "draining", "stopping")))
            if not waiting:
                if result.get("state") == "failed":
                    result["error"] = "check_failed"
                return result
            if monotonic() >= end:
                return {"error": "approval_timeout" if name == START else "result_timeout"}
            sleep(.7)


def run():
    from desktop.features import root
    from desktop.activity import active
    link = Link(root(), practice=os.getenv("STATUS_MONITOR_PRACTICE") == "1")
    with ExitStack() as stack:
        server = Assistant(link, os.environ.get("STATUS_MONITOR_BINDING", ""), stack)
        server.check()
        stack.enter_context(active())
        return serve_history(server, sys.stdin.buffer, sys.stdout.buffer)
