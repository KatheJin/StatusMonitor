"""Read only explicitly shared Windows diagnostics. No collector, sender or writer is constructed."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import stat
from time import monotonic

from dashboard.network_runs import APP_ID, Runs
from reporting import network_advice as advice
from reporting.local_network import local_file
from reporting.network_assessment import assess, endpoints
from reporting.network_path import STAGES

RUN_ID = re.compile(r"[0-9a-f]{32}")
MAX_RUNS = 8
ROW_BYTES = 128 * 1024
RESULT_BYTES = 16 * 1024
SECONDS = 3
MODES = {"lab", "gateway", "internet-once", "vpn-once", "path-once"}
STATES = {"running", "completed", "incomplete", "interrupted"}


class ReadError(ValueError):
    """Only these application-defined codes may cross the protocol."""


def utc(value):
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        at = datetime.fromisoformat(value)
        if at.tzinfo is not None:
            return at.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        pass
    return None


def metadata(row):
    mode = row["profile"].partition("/")[0]
    return dict(run_id=row["id"], source="active-network-v1", started_utc=utc(row["started"]),
                profile=mode if mode in MODES else "unknown",
                observer=row["observer"] if row["observer"] in {"windows", "docker", "host", "synthetic"} else "unknown",
                state=row["state"] if row["state"] in STATES else "unknown")


def bounded_json(value):
    result = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if len(result.encode("utf-8")) > RESULT_BYTES:
        raise ReadError("result_too_large")
    return result


def saved_record(row):
    run = Runs.record(row)
    stages = run["evidence"]
    # Bound work in the existing rule engine before it compares endpoint pairs.
    if (any(len(stages.get(path, {}).get("samples", ())) > 2 for path in ("system", "http", "socks5h"))
            or len(stages.get("resources", {}).get("observations", ())) > 64):
        raise ReadError("result_too_large")
    return run


def project(run, history, view, language):
    assessment = assess(run, history)
    catalog = assessment["evidence"]
    aliases = {ref: f"E{i}" for i, ref in enumerate(catalog, 1)}
    result = dict(assessment_version=assessment["version"], origin=assessment["origin"],
                  root_cause=assessment["root_cause"], missing=assessment["missing"])
    if view == "assessment":
        findings = [{**f, "supporting": [aliases[r] for r in f["supporting"]],
                     "contrary": [aliases[r] for r in f["contrary"]]} for f in assessment["findings"]]
        return dict(result, summary=assessment["summary"], next_check=assessment["next_check"],
                    layers=assessment["layers"], findings=findings,
                    baselines=[{k: b[k] for k in ("state", "n", "minimum", "median_ms", "limit_ms", "current_ms")}
                               | {"anchor": aliases[b["anchor"]]} for b in assessment["baselines"]])
    if view == "evidence":
        facts, scopes = {}, {}
        methods = {run["id"] + "/" + loc: row.get("method") for loc, _, row, _ in endpoints(run)}
        for ref, row in catalog.items():
            scope = scopes.setdefault(row["scope"], f"S{len(scopes) + 1}")
            fact = advice.project_fact(row, scope)
            if row["metric"] not in advice.METRICS and row["metric"] not in STAGES:
                # Configuration, route identifiers and unreviewed metrics are withheld.
                fact.update(metric="withheld", value=None, unit="withheld")
            fact["utc"] = utc(row["utc"])
            if ref in methods:
                fact["method"] = "HEAD" if methods[ref] == "HEAD" else None
            facts[aliases[ref]] = fact
        return dict(result, evidence=facts)
    prepared = advice.prepare(assessment)
    checks = []
    for finding in prepared["bundle"]["findings"].values():
        def refs(role):
            return [aliases[prepared["local_refs"][key]] for key in finding[role]]
        checks.append(dict(rule=finding["rule"], candidate=finding["candidate"],
                           supporting=refs("supporting"), contrary=refs("contrary"),
                           options=[dict(check=key, guidance=advice.CHECKS[key].text()[language],
                                         citation=citation or None) for key, citation in finding["tests"].items()],
                           related_knowledge=finding["knowledge"]))
    knowledge = {cite: {"guidance": card["guidance"][language], "limitation": card["limitations"][language],
                        "sha256": card["digest"]} for cite, card in prepared["cards"].items()}
    return dict(result, source_advice=advice.VERSION, retrieval=prepared["retrieval"], checks=checks, knowledge=knowledge,
                context_knowledge=prepared["context_cards"], next_check=assessment["next_check"])


class SharedHistory:
    def __init__(self, directory, ids):
        if not Path(directory).is_absolute() or not 1 <= len(ids) <= MAX_RUNS or len(set(ids)) != len(ids):
            raise ReadError("invalid_grant")
        if any(not RUN_ID.fullmatch(key) for key in ids):
            raise ReadError("invalid_grant")
        self.file = Path(directory) / "network.db"
        self.ids = tuple(ids)

    def database(self):
        path = local_file(self.file)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 32 * 1024 * 1024:
            raise ReadError("archive_unavailable")
        # This writer uses rollback journals. Refuse WAL before SQLite could create a shared-memory sidecar.
        with path.open("rb") as stream:
            header = stream.read(100)
        if (header[:16] != b"SQLite format 3\0" or header[18:20] != b"\x01\x01"
                or int.from_bytes(header[68:72], "big") != APP_ID):
            raise ReadError("archive_unavailable")
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = Path(str(path) + suffix)
            try:
                sidecar.lstat()  # Do not follow a redirected sidecar to check its existence.
            except FileNotFoundError:
                continue
            raise ReadError("archive_busy")
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.25)

    def read(self, name, args, stop, deadline):
        if type(args) is not dict:
            raise ReadError("invalid_arguments")
        listing = name == "list_network_runs"
        if listing:
            limit = args.get("limit", MAX_RUNS)
            if args.keys() - {"limit"} or type(limit) is not int or not 1 <= limit <= MAX_RUNS:
                raise ReadError("invalid_arguments")
        elif name == "read_network_run":
            key, view, language = args.get("run_id"), args.get("view"), args.get("language", "en-US")
            if (args.keys() - {"run_id", "view", "language"} or type(key) is not str or len(key) != 32
                    or not RUN_ID.fullmatch(key) or view not in ("assessment", "evidence", "advice")
                    or language not in ("en-US", "ja-JP", "zh-CN")):
                raise ReadError("invalid_arguments")
            if key not in self.ids:
                raise ReadError("run_unavailable")
        else:
            raise ReadError("unknown_tool")

        def expired():
            return stop.is_set() or monotonic() >= deadline

        marks = ",".join("?" for _ in self.ids)
        with closing(self.database()) as db:
            db.row_factory = sqlite3.Row
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, ROW_BYTES)
            db.set_progress_handler(expired, 100)
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            tables = db.execute("PRAGMA main.table_list('runs')").fetchall()
            if len(tables) != 1 or tables[0]["type"] != "table" or db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise ReadError("archive_unavailable")
            if listing:
                rows = db.execute(f"SELECT id,profile,observer,started,state FROM runs WHERE id COLLATE BINARY IN ({marks}) "
                                  "ORDER BY epoch DESC, id LIMIT ?", (*self.ids, limit))
                return bounded_json({"source": "active-network-v1", "runs": [metadata(r) for r in rows]})
            columns = "id,profile,observer,started,epoch,state,evidence"
            row = db.execute(f"SELECT {columns} FROM runs WHERE id COLLATE BINARY=?", (key,)).fetchone()
            if row is None:
                raise ReadError("run_unavailable")
            if row["state"] not in {"completed", "incomplete", "interrupted"}:
                raise ReadError("report_unfinished")
            run = saved_record(row)
            older = db.execute(f"SELECT {columns} FROM runs WHERE id COLLATE BINARY IN ({marks}) AND observer=? AND profile=? "
                               "AND state='completed' AND epoch<? ORDER BY epoch DESC",
                               (*self.ids, row["observer"], row["profile"], row["epoch"]))
            history = [saved_record(r) for r in older]
        if expired():
            raise ReadError("read_timeout")
        result = bounded_json(metadata(row) | project(run, history, view, language))
        if expired():
            raise ReadError("read_timeout")
        return result
