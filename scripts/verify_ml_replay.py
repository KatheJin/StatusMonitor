"""Run separately: python -m pytest -q scripts/verify_ml_replay.py (configured PostgreSQL)."""
from collections import Counter, defaultdict
from contextlib import contextmanager

import psycopg
import pytest
from pydantic import ValidationError

from ml import profile_db as sql
from ml.features import extract_at, replay
from ml.replay import observations

@contextmanager
def readonly_snapshot():
    try:
        with sql.snapshot() as db:
            yield db
    except (psycopg.Error, ValidationError) as error:
        pytest.fail(f"Read-only PostgreSQL verification failed ({type(error).__name__}).", pytrace=False)


def test_committed_history_batch_matches_id_order():
    with readonly_snapshot() as db:
        metadata = sql.metadata(db)
        assert (metadata["read_only"], metadata["isolation"]) == ("on", "repeatable read")
        versions, columns = sql.schema(db)
        version = sql.known_revision(versions)
        sql.validate_schema(version, columns)
        scope = "formal" if version == sql.CURRENT else "legacy_diagnostic"
        # Limit verification memory. The prefix in event-time order includes all earlier
        # eligible members of each selected anchor within this monitor.
        query = sql.Queries(version).checks() + " LIMIT 2000"
        rows = list(observations(sql.stream(db, query)))
    if not rows:
        pytest.skip("No committed checks to replay.")
    batch = {result.check_id: result for result in replay(rows, scope=scope)}
    assert len(batch) == len(rows)
    previous = defaultdict(list)
    for row in sorted(rows, key=lambda item: item.id):
        assert batch[row.id] == extract_at(row, previous[row.monitor_id], scope=scope)
        previous[row.monitor_id].append(row)


def test_current_projection_with_inline_postgres_fixture():
    # Use the current reader SQL even on an old physical schema. Everything exists
    # only for this SELECT, including the synthetic timestamps and provenance.
    fixture = """(SELECT i AS id, 1 AS monitor_id,
        timestamptz '2026-01-01 00:00:00+00' + i * interval '1 minute' AS checked_at,
        i <> 13 AS is_up, CASE WHEN i <> 13 THEN 200 END AS status_code,
        25::float8 AS response_time_ms, CASE WHEN i = 13 THEN 'timeout' END AS error,
        CASE i WHEN 10 THEN 'manual' WHEN 14 THEN 'legacy' ELSE 'automatic' END::varchar AS source,
        CASE i WHEN 11 THEN 2 WHEN 14 THEN 0 ELSE 1 END AS config_revision, NULL::text AS check_url
        FROM generate_series(1,14) AS g(i)) AS fixture"""
    query = sql.Queries(sql.CURRENT).checks().replace("public.check_results", fixture)
    with readonly_snapshot() as db:
        rows = list(observations(sql.stream(db, query)))
    results = {r.check_id: r for r in replay(rows)}
    assert len(results) == 14
    assert Counter(r.status for r in results.values()) == {
        "ineligible": 2, "insufficient_data": 10, "complete": 2,
    }
    assert results[10].status == results[14].status == "ineligible"
    assert results[11].quality.covered_minutes == 1
    assert results[12].quality.covered_minutes == 10
    assert results[13].values == (25, 0, 1/11, 0, 1/11)
