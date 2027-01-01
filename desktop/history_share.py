"""Opt-in history grants in private desktop preferences. No sampling or report authority."""
from contextlib import closing
import json
import re
import secrets
import sqlite3
from collections import deque
from threading import Lock
from time import monotonic, sleep

from desktop.history_read import Archive, Budget, Unavailable, digest, errors, local_file, require, selected_slots
from reporting.evidence_query import ROLES

NAME = "history-grants-v1"
MAX_WINDOWS = 32
GRANT_MINUTES = (5, 15, 60, 360, 720, 1440)
MAX_GRANT_SECONDS = max(GRANT_MINUTES) * 60


def json_text(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"), ensure_ascii=True)


def load(db):
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 128*1024)
    require(db.execute("PRAGMA application_id").fetchone()[0] == 0x534D4E44)
    require(db.execute("PRAGMA user_version").fetchone()[0] == 1)
    kind = db.execute("SELECT type FROM sqlite_schema WHERE name='desktop_preferences'").fetchone()
    require(kind is not None and kind[0] == "table")
    value = db.execute("SELECT value FROM desktop_preferences WHERE name=?", (NAME,)).fetchone()
    if value is None:
        return []
    items = json.loads(value[0])
    require(type(items) is list and len(items) <= MAX_WINDOWS)
    for item in items:
        require(type(item) is dict and set(item) == {"key", "snapshot", "start", "end", "fields",
                "roles", "grain", "generation", "alias", "expires", "compare"})
        require(type(item["compare"]) is bool and type(item["expires"]) is int
                and re.fullmatch("s[0-9]{8}", item["alias"])
                and re.fullmatch("[0-9a-f]{64}", item["snapshot"]))
        require(type(item["fields"]) is list and type(item["roles"]) is list
                and type(item["generation"]) is int and item["generation"] > 0)
    require(len({item["alias"] for item in items}) == len(items))
    return items


def change(runs, items):
    """Only called by the native owner. A clear works even for a malformed or expired list."""
    with runs.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if items:
            require(len(items) <= MAX_WINDOWS)
            db.execute("INSERT OR REPLACE INTO desktop_preferences VALUES (?,?)",
                       (NAME, json_text(items)))
        else:
            db.execute("DELETE FROM desktop_preferences WHERE name=?", (NAME,))


def bind(archive, item, budget=None):
    require(item["expires"] > archive.now())
    view = archive.select(item["key"], start=item["start"], end=item["end"],
                          roles=tuple(item["roles"]), finest=item["grain"],
                          fields=tuple(item["fields"]), generation=item["generation"],
                          alias=item["alias"], expires=item["expires"], budget=budget, pinned=True)
    require(view.seal == item["snapshot"], "selection_changed")
    return view


def describe(item, selected):
    return dict(alias=item["alias"], start=selected.start, end=selected.end,
                grain_s=item["grain"], roles=item["roles"], fields=item["fields"],
                compare=item["compare"], expires=item["expires"], zone="UTC")


def preview(archive, args):
    require(type(args) is dict and set(args) == {
        "key", "start", "end", "roles", "grain", "latency", "compare", "minutes"})
    require(type(args["minutes"]) is int and args["minutes"] in GRANT_MINUTES)
    require(type(args["roles"]) is list and type(args["grain"]) is int
            and args["grain"] in (1, 60))
    require(type(args["latency"]) is bool and type(args["compare"]) is bool)
    roles = tuple(args["roles"])
    require(roles and roles == tuple(r for r in ROLES if r in roles))
    fields = ["counts"]
    if args["latency"]:
        fields.append("latency")
    if args["grain"] == 1:
        fields.append("events")
        if roles == ROLES:
            fields.append("pairs")
    selected = selected_slots(archive, args["key"], args["start"], args["end"])
    lo, hi = selected.grant.start, selected.grant.end
    if args["grain"] == 60:
        lo, hi = ((lo+59)//60)*60, (int(selected.end-selected.origin)//60)*60
    require(lo < hi, "missing_granularity")
    pinned = archive.select(args["key"], start=lo, end=hi, finest=args["grain"], pinned=True)
    require(pinned.snapshot == selected.snapshot)
    item = dict(key=args["key"], snapshot=pinned.seal, start=lo, end=hi, fields=fields,
                roles=list(roles), grain=args["grain"], generation=secrets.randbits(120)+1,
                alias="s"+str(secrets.randbelow(90000000)+10000000),
                expires=int(archive.now())+args["minutes"]*60, compare=args["compare"])
    return item, describe(item, bind(archive, item))


def manage(runs, action, args):
    """Preview is bound to the currently open owner process, never accepted from a client."""
    if action == "historyRevoke":
        runs.pending_history = None
        change(runs, [])
        return {"enabled": False}
    if action == "historyCancel":
        pending = getattr(runs, "pending_history", None)
        require(pending and args == {"ticket": pending[0]})
        runs.pending_history = None
        return {"cancelled": True}
    archive = Archive(runs.monitor.path)
    if action == "historyPreview":
        runs.pending_history = None
        item, public = preview(archive, args)
        ticket = secrets.token_hex(16)
        runs.pending_history = (ticket, item, archive.now()+90)
        return {"ticket": ticket, "preview": public}
    if action == "historyEnable":
        pending = getattr(runs, "pending_history", None)
        runs.pending_history = None
        require(pending and args == {"ticket": pending[0]} and archive.now() < pending[2])
        item = pending[1]
        bind(archive, item)
        with runs.read_db() as db:
            previous = load(db)
        # Each window carries its own seal. Always revalidate on lookup, including list.
        keep = [i for i in previous if i["expires"] > archive.now()
                and (i["key"],i["start"],i["end"]) != (item["key"],item["start"],item["end"])]
        require(all(i["alias"] != item["alias"] for i in previous))
        change(runs, keep+[item])
        return {"enabled": True, "alias": item["alias"]}
    require(action == "historyStatus")
    return {"shared": Store(runs.path, archive).list()}


class Store:
    """Read-only side. Neither the profile nor a session key comes from the protocol."""

    def __init__(self, preferences, archive):
        self.file, self.archive = preferences, archive
        self.cursors = {}
        self.lock = Lock()
        self.hits = deque()

    def grants(self):
        with errors():
            stamp = local_file(self.file)
            with closing(sqlite3.connect(self.file.as_uri()+"?mode=ro", uri=True,
                                         timeout=.04)) as db:
                db.execute("PRAGMA query_only=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                data = load(db)
            require(stamp == local_file(self.file))
            now = self.archive.now()
            require(all(item["expires"] <= now + MAX_GRANT_SECONDS for item in data))
            return [item for item in data if item["expires"] > now]

    def list(self, budget=None):
        budget = budget or Budget()
        items = self.grants()
        with errors():
            stamp = local_file(self.archive.path) if items else None
            public = []
            for item in items:
                try:
                    public.append(describe(item, bind(self.archive, item, budget)))
                except Unavailable as exc:
                    if str(exc) != "selection_changed":
                        raise
            require(items == self.grants())
            if items:
                require(stamp == local_file(self.archive.path), "archive_busy")
            budget.check()
            return public

    def read(self, name, args, budget=None):
        budget = budget or Budget()
        require(self.lock.acquire(blocking=False), "archive_busy")
        try:
            now = monotonic()
            while self.hits and now-self.hits[0] >= 60:
                self.hits.popleft()
            require(len(self.hits) < 60, "rate_limited")
            self.hits.append(now)
            # A live writer can commit between binding a closed window and its
            # first SELECT. Restart only a read, with the same grants, budget
            # and rate-limit charge. Never retry a denial or a control action.
            with errors():
                items = self.grants()
                cursors = self.cursors.copy()
                delays = iter((.010, .025, .060))
                while True:
                    budget.check()
                    try:
                        return self._read(name, args, budget, items)
                    except Unavailable as exc:
                        self.cursors = cursors.copy()
                        delay = next(delays, None)
                        if str(exc) != "archive_busy" or delay is None:
                            raise
                        budget.check()
                        sleep(delay)
                        budget.check()
                        require(items == self.grants())
        finally:
            self.lock.release()

    def _read(self, name, args, budget, items):
        require(type(args) is dict and type(name) is str, "invalid")
        stamp = local_file(self.archive.path) if items else None
        if name == "list_sessions":
            require(not args, "invalid")
            result = {"sessions": self.list(budget)}
        else:
            result = self.query(name, args, items, budget)
        require(len(json_text(result)) <= 16*1024, "narrow_window")
        require(items == self.grants())
        if items and local_file(self.archive.path) != stamp:
            # A writer committed after a consistent scan. Rebind every participating
            # selection within the budget, including both sides of comparisons, or discard the result.
            if name == "list_sessions":
                require(result["sessions"] == self.list(budget))
            else:
                aliases = {args["alias"], *args.get("references", [])}
                if "reference" in args:
                    aliases.add(args["reference"])
                active = [item for item in items if item["alias"] in aliases]
                require(len(active) == len(aliases))
                for attempt in range(2):
                    stamp = local_file(self.archive.path)
                    for item in active:
                        require(bind(self.archive, item, budget).snapshot == stamp, "archive_busy")
                    require(items == self.grants())
                    if local_file(self.archive.path) == stamp:
                        break
                else:
                    raise Unavailable("archive_busy")
        budget.check()
        return result

    def query(self, name, args, items, budget):
        if name in ("get_baseline", "compare_sessions") or (
                name == "get_incidents" and "margin" in args):
            return self.analyze(name, args, items, budget)
        modes = {"get_monitoring_history": "history", "get_session_summary": "summary",
                 "get_incidents": "events"}
        require(name in modes, "unknown_tool")
        require(set(args) <= {"alias", "start", "end", "roles", "cursor"}, "invalid")
        alias = args.get("alias")
        require(type(alias) is str)
        item = next((i for i in items if i["alias"] == alias), None)
        require(item)
        chosen = bind(self.archive, item, budget)
        roles = args.get("roles", [])
        require(type(roles) is list and all(type(r) is str for r in roles), "invalid")
        lo, hi = args.get("start", 0), args.get("end", item["end"]-item["start"])
        require(type(lo) is type(hi) is int and 0 <= lo < hi <= item["end"]-item["start"])
        require(lo % item["grain"] == hi % item["grain"] == 0, "missing_granularity")
        require("events" in item["fields"] or item["grain"] == 60 or
                (lo == 0 and hi == item["end"]-item["start"]))
        binding = digest([name, item, lo, hi, roles])
        if "cursor" in args:
            token = args["cursor"]
            require(type(token) is str and token in self.cursors, "stale_cursor")
            signature, offset = self.cursors[token]
            require(binding == signature, "stale_cursor")
            lo = offset
        mode = modes[name]
        # Bound scans independently of output truncation. Summary never returns a prefix.
        if mode == "summary":
            require(hi-lo <= 86400, "narrow_window")
            top = hi
        else:
            top = min(hi, lo+(480 if mode == "history" else 900))
        result = self.archive.read(chosen, mode, start=lo, end=top, roles=tuple(roles),
                                   limit=32, budget=budget, joint_details=getattr(self, "joint_details", False))
        result["scanned"] = [lo, top]
        result["complete"] = top == hi and "cursor" not in args and not result["truncated"]
        if top < hi:
            if len(self.cursors) >= 32:
                del self.cursors[next(iter(self.cursors))]
            token = secrets.token_hex(16)
            self.cursors[token] = binding, top
            result["next"] = token
        return result

    def analyze(self, name, args, items, budget):
        from desktop.history_compare import around, contrast, daily

        def window(alias, comparison=True):
            require(type(alias) is str)
            item = next((i for i in items if i["alias"] == alias), None)
            require(item and (not comparison or item["compare"] is True))
            return bind(self.archive, item, budget)

        if name == "get_incidents":
            require(set(args) == {"alias", "start", "end", "margin"}, "invalid")
            return around(self.archive, window(args["alias"], False),
                          args["start"], args["end"], args["margin"], budget=budget)
        focus = window(args.get("alias"))
        role = args.get("role", "ref1")
        if name == "compare_sessions":
            require(not set(args)-{"alias", "reference", "role", "descriptive"}, "invalid")
            return contrast(self.archive, focus, window(args.get("reference")), role=role,
                            descriptive=args.get("descriptive", False), budget=budget)
        require(not set(args)-{"alias", "references", "role", "days", "hour", "control"}, "invalid")
        refs = args.get("references")
        require(type(refs) is list and 1 <= len(refs) <= MAX_WINDOWS and
                all(type(a) is str for a in refs) and len(set(refs)) == len(refs), "invalid")
        return daily(self.archive, focus, [window(a) for a in refs], role=role,
                     days=args.get("days", 7), hour=args.get("hour", 19),
                     control=args.get("control", 18), zone="UTC", budget=budget)
