"""Offline SQL/CLI regression tests. All fixture rows live in an in-memory database."""
from contextlib import contextmanager
import json
import math
import random
import sqlite3

import psycopg
import pytest

from ml import profile
from ml import profile_db as sql


class FixtureQueries(sql.Queries):
    # SQLite fixtures represent UTC instants as integer microseconds.
    timestamp = "checked_at"
    infinity = "1e999"


class Fixture:
    def __init__(self, db, version):
        self.db = db
        self.current = version == sql.CURRENT
        self.rolled_back = False
        db.executescript("""
            ATTACH DATABASE ':memory:' AS public;
            CREATE TABLE public.alembic_version(version_num VARCHAR);
            CREATE TABLE public.monitors(id INTEGER PRIMARY KEY, name VARCHAR, url TEXT, is_active BOOLEAN, created_at TIMESTAMPTZ);
            CREATE TABLE public.check_results(id INTEGER PRIMARY KEY, monitor_id INTEGER, checked_at TIMESTAMPTZ,
                is_up BOOLEAN, status_code INTEGER, error TEXT, response_time_ms DOUBLE PRECISION);
        """)
        db.execute("INSERT INTO public.alembic_version VALUES (?)", (version,))
        if self.current:
            db.executescript("""
                ALTER TABLE public.monitors ADD COLUMN config_revision INTEGER;
                ALTER TABLE public.check_results ADD COLUMN source VARCHAR;
                ALTER TABLE public.check_results ADD COLUMN config_revision INTEGER;
                ALTER TABLE public.check_results ADD COLUMN check_url TEXT;
            """)

    def monitors(self, *ids):
        self.db.executemany("INSERT INTO public.monitors(id) VALUES (?)", [(i,) for i in ids])

    def check(self, minute, monitor=1, source="automatic", rev=1, ok=True, ms=100.,
              error=None, status=200, check_id=None, us_offset=0):
        values = [check_id, monitor, minute * profile.MINUTE + us_offset, ok, status, error, ms]
        if self.current:
            values += [source, rev, "https://fixture.invalid/private"]
        placeholders = ",".join("?" for _ in values)
        self.db.execute(f"INSERT INTO public.check_results VALUES ({placeholders})", values)

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN")
        try:
            yield self.db
        finally:
            self.db.rollback()
            self.rolled_back = True

    def run(self, read=None):
        def schema(db):
            # SQLite keeps microseconds/booleans as integers regardless of these declared types.
            # Translate declarations only in the fixture. Production reads PostgreSQL's type catalog.
            pg_types = {"INTEGER": "int4", "VARCHAR": "varchar", "TEXT": "text", "BOOLEAN": "bool",
                        "TIMESTAMPTZ": "timestamptz", "DOUBLE PRECISION": "float8"}
            columns = {t: {r["name"]: pg_types.get(r["type"]) for r in db.execute(f"PRAGMA public.table_info({t})")}
                       for t in ("monitors", "check_results")}
            versions = [r[0] for r in db.execute("SELECT version_num FROM public.alembic_version")]
            return versions, columns

        return profile.assess(self.transaction, schema, lambda db: {"fixture": True},
                              read or (lambda db, query: db.execute(query)), FixtureQueries)


@pytest.fixture
def database():
    connections = []

    def make(version=sql.CURRENT):
        db = sqlite3.connect(":memory:", isolation_level=None)
        connections.append(db)
        db.row_factory = sqlite3.Row
        return Fixture(db, version)

    yield make
    for db in connections:
        db.close()


@pytest.mark.parametrize("version", [sql.OLD, sql.CURRENT])
def test_empty_snapshot(database, version):
    f = database(version)
    report = f.run()
    assert report["status"] == "empty" and not report["incomplete_sections"]
    assert report["alembic_versions"] == [version]
    assert report["sections"]["history"]["checks"] == 0
    assert report["sections"]["history"]["up_pct_of_checks"] is None
    assert report["sections"]["latency_ms"] == {"up": None, "down": None}
    assert not report["sections"]["sampling"] and f.rolled_back


def test_old_schema_retains_unknown_provenance(database):
    f = database(sql.OLD)
    f.monitors(1, 2)
    for minute in range(11):
        f.check(minute)
    report = f.run()
    summary, ready = (report["sections"][s] for s in ("history", "readiness"))
    assert report["status"] == "data_available_but_insufficient"
    assert summary["monitor_ids_without_history"] == [2]
    assert summary["monitors_with_history"] == summary["monitors_without_history"] == 1
    assert summary["source_counts"] is None and summary["revision_counts"] is None
    assert "check_url" not in summary["missing"]
    assert summary["up"] == 11 and summary["down_pct_of_checks"] == 0
    assert ready["temporal_windows"] == 2 and ready["formal_windows"] is None


def test_only_legacy_even_with_good_coverage(database):
    f = database()
    f.monitors(1)
    for minute in range(11):
        f.check(minute, source="legacy", rev=0)
    report = f.run()
    assert report["sections"]["history"]["source_counts"] == {"legacy": 11}
    ready = report["sections"]["readiness"]
    assert ready["temporal_windows"] == 2 and ready["formal_windows"] == 0
    assert ready["configuration_eligible_positive_revision"] == 0
    assert ready["formal_pct_of_formal_anchors"] is None


def test_manual_and_cross_revision_do_not_complete_formal_windows(database):
    f = database()
    f.monitors(1, 2)
    for minute in range(9):
        f.check(minute)
        f.check(minute, monitor=2, rev=2)
    f.check(9, source="manual")
    f.check(10, rev=2)
    f.check(10, monitor=2, rev=1)
    f.check(11, monitor=2, rev=2)
    report = f.run()
    assert report["status"] == "candidates_available"
    ready = report["sections"]["readiness"]
    assert ready["source_eligible_automatic"] == 21
    assert ready["configuration_eligible_positive_revision"] == 22
    assert ready["temporal_windows"] == 4 and ready["formal_windows"] == 1
    assert ready["evaluation_readiness"].startswith("unverified")
    series = {(r["scope"], r["monitor_id"], r["revision"]): r for r in report["sections"]["sampling"]}
    assert series["revision", 1, 1]["windows"] == 1
    assert series["automatic", 1, 1]["windows"] == 0
    assert series["automatic", 2, 2]["windows"] == 1
    history = report["sections"]["history"]
    assert history["checks"] == sum(history["revision_counts"].values()) == sum(history["source_counts"].values())


def test_quality_and_subsecond_interval_quantiles(database):
    f = database()
    f.monitors(1)
    for minute, offset, ms in [(0, 0, 20), (0, 500000, 40), (2, 500000, None), (8, 0, -1)]:
        f.check(minute, us_offset=offset, ms=ms)
    f.check(9, ok=False, status=None, error="timeout", ms=10)
    f.check(1441, ok=False, status=None, error="private URL or credentials", ms=math.inf)
    report = f.run()
    summary = report["sections"]["history"]
    assert summary["checks"] == 6 and summary["utc_dates"] == 2
    assert summary["missing"]["status_code"] == 2 and summary["missing"]["response_time_ms"] == 1
    assert summary["error_category_counts"] == {"none": 4, "timeout": 1, "other": 1}
    assert summary["invalid_nonnull_latency"] == 2
    assert all(d["pct_of_all_down"] == 50 for d in summary["failures_by_utc_date"].values())
    latency = report["sections"]["latency_ms"]
    assert latency["up"]["p50"] == 30 and latency["up"]["p95"] == pytest.approx(39)
    assert latency["down"]["n"] == 1 and latency["down"]["p99"] == 10
    raw = next(s for s in report["sections"]["sampling"] if s["scope"] == "raw")
    assert raw["dense_lt30s"] == 1 and raw["gaps_gt120s"] == raw["gaps_gt300s"] == 2
    assert raw["longest_run_s"] == 120.5 and raw["interval_s"]["p50"] == 120
    assert raw["interval_s"]["max"] == 1432 * 60
    assert "private" not in json.dumps(report) and "fixture.invalid" not in profile.render(report)


def test_missing_provenance_invalid_values_and_no_eligible_window(database):
    f = database()
    f.monitors(1)
    f.check(0, source=None, rev=None)
    f.db.execute("UPDATE public.check_results SET check_url=NULL")
    f.check(1, source="unexpected/private", rev=-5)
    f.check(2, source="automatic", rev=0)
    report = f.run()
    summary = report["sections"]["history"]
    assert all(summary["missing"][k] == 1 for k in ("source", "config_revision", "check_url"))
    assert summary["source_counts"] == {"missing": 1, "other": 1, "automatic": 1}
    assert report["sections"]["readiness"]["formal_anchors"] == 0
    assert "unexpected/private" not in profile.render(report)


@pytest.mark.parametrize("offset, expected", [(0, 0), (1, 1)])
def test_left_window_edge_open_and_duplicate_minute(database, offset, expected):
    f = database()
    f.monitors(1)
    f.check(0, us_offset=offset)
    for minute in range(7, 15):
        f.check(minute)
        f.check(minute)
    f.check(15)
    ready = f.run()["sections"]["readiness"]
    assert ready["temporal_windows"] == ready["formal_windows"] == expected


def test_equal_timestamps_and_later_id_with_earlier_time(database):
    f = database()
    f.monitors(1)
    for minute in range(8):
        f.check(minute, check_id=minute+1)
    f.check(8, check_id=11)
    f.check(9, check_id=9)
    f.check(9, check_id=12)
    # ID 9 cannot see ID 11, even though 11 has an earlier timestamp. Only ID 12 qualifies.
    ready = f.run()["sections"]["readiness"]
    assert ready["formal_windows"] == ready["temporal_windows"] == 1


def test_window_matches_reference_for_disordered_ids_dense_minutes_and_gaps():
    rng = random.Random(741)
    points = sorted((rng.randrange(60) * profile.MINUTE + rng.randrange(3), i) for i in range(300))
    window = profile.MinuteWindow()
    for us, check_id in points:
        minutes = {t // profile.MINUTE for t, i in points
                   if us - 15*profile.MINUTE < t <= us and i <= check_id}
        assert window.eligible(us, check_id) == (len(minutes) >= 10)


@pytest.mark.parametrize("version", ["a01_remediation", "unrecognized"])
def test_unsupported_version(database, version):
    report = database(version).run()
    assert report["status"] == "unsupported_schema" and "history" in report["incomplete_sections"]
    assert version not in json.dumps(report)


@pytest.mark.parametrize("version", [sql.OLD, sql.CURRENT])
def test_version_column_mismatch(database, version):
    f = database(version)
    if f.current:
        f.db.execute("ALTER TABLE public.check_results DROP COLUMN check_url")
    else:
        f.db.execute("ALTER TABLE public.check_results ADD COLUMN source TEXT")
    report = f.run()
    assert report["status"] == "unsupported_schema" and "check_results" in report["diagnostic"]


def test_unavailable_cli(monkeypatch, capsys):
    def unavailable():
        raise psycopg.OperationalError("credential or URL goes here")
    report = profile.assess(unavailable)
    assert report["status"] == "database_unavailable" and not report["sections"]
    monkeypatch.setattr(profile, "assess", lambda: report)
    assert profile.main(["--json"]) == 2
    output = capsys.readouterr().out
    assert json.loads(output)["status"] == "database_unavailable" and "credential" not in output


def test_timeout_aborts_snapshot_and_marks_incomplete_sections(database):
    f = database()
    calls_after_failure = []

    def read(db, query):
        assert not calls_after_failure
        if "WITH ranked" in query:
            calls_after_failure.append(True)
            raise psycopg.errors.QueryCanceled("sensitive statement")
        return db.execute(query)

    report = f.run(read)
    assert report["status"] == "partial" and f.rolled_back
    assert "history" in report["sections"]
    assert report["incomplete_sections"] == ["latency_ms", "sampling", "readiness"]
    assert "sensitive" not in profile.render(report)


def test_reconciliation_failure_is_not_published_as_complete(database):
    f = database()
    f.monitors(1)
    f.check(0, source="manual")  # Exercise raw count reconciliation independently of formal groups.

    def read(db, query):
        if "ORDER BY scope,monitor_id,revision,us,id" in query:
            return iter(())  # Simulate a defective series reader omitting an anchor.
        return db.execute(query)

    report = f.run(read)
    assert report["status"] == "partial" and report["incomplete_sections"] == ["readiness"]
    assert report["sections"]["history"]["checks"] == 1


def test_all_invalid_durations_do_not_produce_quantiles(database):
    f = database()
    f.monitors(1)
    f.check(0, ms=-math.inf)
    f.check(1, ms=math.inf)
    report = f.run()
    assert report["sections"]["history"]["invalid_nonnull_latency"] == 2
    assert report["sections"]["latency_ms"] == {"up": None, "down": None}
    assert not report["incomplete_sections"]


def assert_failed_cli(report, monkeypatch, capsys, marker="private-marker"):
    monkeypatch.setattr(profile, "assess", lambda: report)
    for args in ([], ["--json"]):
        assert profile.main(args) == 2
        captured = capsys.readouterr()
        assert marker not in captured.out and captured.err == ""
        if args:
            parsed = json.loads(captured.out)
            assert parsed["status"] == report["status"]
            assert "readiness" in parsed["incomplete_sections"]
        else:
            assert report["status"] in captured.out


@pytest.mark.parametrize("fault", ["missing", "extra", "count", "swapped_monitor", "swapped_revision"])
def test_formal_counts_match_history_by_monitor_and_revision(database, monkeypatch, capsys, fault):
    f = database()
    f.monitors(1, 2)
    for minute in range(10):
        f.check(minute)
    f.check(0, monitor=2)
    f.check(11, rev=0)
    f.check(12, rev=2)
    assert f.run()["sections"]["readiness"]["formal_windows"] == 1

    def faulty_series(db, query):
        # Apply the same fault to sampling and interval reads. The history pass stays independent.
        rule = "config_revision > 0 AND source='automatic'"
        if fault == "missing":
            query = query.replace(rule, rule + " AND monitor_id <> 1")
        elif fault == "extra":
            query = query.replace(rule, "config_revision >= 0 AND source='automatic'")
        elif fault == "count":
            query = query.replace(rule, rule + " AND id <> 1")
        elif fault == "swapped_monitor":
            query = query.replace("'automatic' AS scope, monitor_id,",
                                  "'automatic' AS scope, 3-monitor_id AS monitor_id,")
        else:
            query = query.replace("'automatic' AS scope, monitor_id, config_revision AS revision",
                                  "'automatic' AS scope, monitor_id, 3-config_revision AS revision")
        return db.execute(query)

    report = f.run(faulty_series)
    assert report["status"] == "partial"
    assert "readiness" not in report["sections"] and "readiness" in report["incomplete_sections"]
    assert "sampling" not in report["sections"]
    assert_failed_cli(report, monkeypatch, capsys)


def test_unmatched_interval_group_is_not_ignored(database, monkeypatch, capsys):
    f = database()
    f.monitors(1)
    f.check(0, rev=0)
    f.check(1, rev=0)

    def read(db, query):
        if "lag(us)" in query:
            query = query.replace("config_revision > 0 AND source", "config_revision >= 0 AND source")
        return db.execute(query)

    report = f.run(read)
    assert report["status"] == "partial" and report["incomplete_sections"] == ["sampling", "readiness"]
    assert_failed_cli(report, monkeypatch, capsys)


@pytest.mark.parametrize("version,table,field,wrong_type", [
    (sql.OLD, "check_results", "status_code", "TEXT"),
    (sql.OLD, "monitors", "id", "TEXT"),
    (sql.CURRENT, "check_results", "id", "TEXT"),
    (sql.CURRENT, "check_results", "monitor_id", "TEXT"),
    (sql.CURRENT, "check_results", "is_up", "INTEGER"),
    (sql.CURRENT, "check_results", "checked_at", "INTEGER"),
    (sql.CURRENT, "check_results", "response_time_ms", "TEXT"),
    (sql.CURRENT, "check_results", "source", "BLOB"),
    (sql.CURRENT, "check_results", "config_revision", "TEXT"),
    (sql.CURRENT, "monitors", "config_revision", "TEXT"),
])
def test_type_drift_rejected_before_history(database, monkeypatch, capsys, version, table, field, wrong_type):
    f = database(version)
    f.monitors(1)
    f.check(0)
    f.db.execute(f"ALTER TABLE public.{table} RENAME COLUMN {field} TO original_{field}")
    f.db.execute(f"ALTER TABLE public.{table} ADD COLUMN {field} {wrong_type}")
    f.db.execute(f"UPDATE public.{table} SET {field}='private-marker'")
    report = f.run(lambda *_: pytest.fail("Attempt to read data before validating column types"))
    assert report["status"] == "unsupported_schema" and "history" not in report["sections"]
    assert f"{table}.{field}" in report["diagnostic"]
    assert_failed_cli(report, monkeypatch, capsys)


@pytest.mark.parametrize("versions", [
    [], [None], ["https://private-marker.invalid"], [b"private-marker"],
    [sql.OLD, "private-marker"], [sql.OLD, sql.CURRENT],
])
def test_abnormal_version_metadata_is_redacted(database, monkeypatch, capsys, versions):
    f = database()
    f.db.execute("DELETE FROM public.alembic_version")
    f.db.executemany("INSERT INTO public.alembic_version VALUES (?)", [(v,) for v in versions])
    report = f.run()
    assert report["status"] == "unsupported_schema"
    assert "alembic_versions" not in report
    assert_failed_cli(report, monkeypatch, capsys)


@pytest.mark.parametrize("driver_overflow", [False, True])
def test_time_overflow_returns_structured_failure(database, monkeypatch, capsys, driver_overflow):
    f = database(sql.OLD)
    f.monitors(1)
    # 10000-01-01 UTC is outside Python datetime's range.
    f.check(0, us_offset=253402300800000000)

    def read(db, query):
        if driver_overflow and "AS error_category" in query:
            raise OverflowError("private-marker")
        return db.execute(query)

    report = f.run(read)
    assert f.rolled_back and report["status"] == "partial"
    assert report["diagnostic"]["type"] == "OverflowError"
    assert "history" in report["incomplete_sections"] and "history" not in report["sections"]
    assert_failed_cli(report, monkeypatch, capsys)
