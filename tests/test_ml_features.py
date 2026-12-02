from contextlib import contextmanager
from dataclasses import replace
import json
import math
import random
import sys

import psycopg
import pytest

from ml import profile, profile_db, replay as replay_cli
from ml.features import FEATURE_VERSION, Check, FeatureVector, WindowQuality, extract_at, replay
from ml.window import MINUTE


def check(i, **changes):
    return replace(Check(i, 1, (i - 1) * MINUTE, "automatic", 1, True, 200, 100.0, None), **changes)


def test_contract_order_units_and_hand_calculated_anchor():
    rows = [check(i, response_time_ms=100 if i <= 5 else 300) for i in range(1, 9)]
    rows += [check(9, is_up=False, status_code=503, response_time_ms=2),
             check(10, is_up=False, status_code=None, error_category="timeout", response_time_ms=5000)]
    result = extract_at(rows[-1], reversed(rows))
    assert FEATURE_VERSION == result.version == "http-checks-v1"
    assert FeatureVector._fields == ("success_latency_p50_ms", "success_latency_p50_delta_5m_ms",
                                    "failure_fraction", "http_5xx_fraction", "timeout_fraction")
    assert result.scope == "formal" and result.status == "complete"
    assert result.quality == WindowQuality(10, 10, 60, 10, 8, 8, 3)
    assert tuple(result.values) == (100, 200, 0.2, 0.1, 0.1)
    assert extract_at(rows[-1], rows[:-1]) == result


@pytest.mark.parametrize("offset,covered", [(0, False), (1, True)])
def test_open_left_boundary_ties_and_duplicate_minutes(offset, covered):
    rows = [check(1, us=offset)]
    rows.extend(check(i, us=(7 + (i-2)//2)*MINUTE) for i in range(2, 18))
    rows.append(check(18, us=15*MINUTE))
    r = list(replay(rows))[-1]
    assert (r.status == "complete") == covered
    assert r.quality.covered_minutes == 9 + int(covered)
    assert r.quality.checks == 17 + int(covered)
    assert (r.values is None) == (not covered)
    coverage = profile.MinuteWindow()
    assert [coverage.eligible(s.us, s.id) for s in rows] == [
        item.values is not None for item in replay(rows)]


def test_gap_is_quality_evidence_and_restart_after_empty_lookback():
    rows = [check(i) for i in range(1, 10)] + [check(10, us=14*MINUTE), check(11, us=29*MINUTE)]
    *_, before, after = replay(rows)
    assert before.status == "complete" and before.quality.max_gap_seconds == 360
    assert after.status == "insufficient_data" and after.reason == "minute_coverage"
    assert after.quality == WindowQuality(1, 1, None, 1, 1, 1, 1) and after.values is None


@pytest.mark.parametrize("source,rev", [(None, None), ("legacy", 0), ("manual", 1), ("other", 1),
                                       ("automatic", None), ("automatic", 0), ("automatic", -1)])
def test_formal_provenance_required(source, rev):
    anchor = check(10, source=source, config_revision=rev)
    r = extract_at(anchor, (check(i) for i in range(1, 10)))
    assert r.status == "ineligible" and r.values is None and r.quality is None


@pytest.mark.parametrize("source,rev", [(None, None), ("legacy", 0)])
def test_legacy_diagnostic_requires_explicit_scope_and_matching_provenance(source, rev):
    rows = [check(i, source=source, config_revision=rev) for i in range(1, 11)]
    r = extract_at(rows[-1], rows, scope="legacy_diagnostic")
    assert r.scope == "legacy_diagnostic" and r.status == "complete"
    assert all(item.status == "ineligible" for item in replay(rows))
    assert extract_at(check(11), rows, scope="legacy_diagnostic").status == "ineligible"
    other = (None, None) if source == "legacy" else ("legacy", 0)
    rows[0] = replace(rows[0], source=other[0], config_revision=other[1])
    assert extract_at(rows[-1], rows, scope="legacy_diagnostic").quality.covered_minutes == 9


def test_cross_revision_source_and_monitor_do_not_fill_or_change_window():
    rows = [check(i) for i in range(1, 10)]
    extras = [check(10, monitor_id=2), check(11, source="manual"),
              check(12, config_revision=2), check(13, source="legacy", config_revision=0)]
    anchor = check(14, us=8*MINUTE)
    result = extract_at(anchor, rows)
    extras = [replace(r, us=-MINUTE, response_time_ms=5000) for r in extras]
    assert extract_at(anchor, [*rows, *extras]) == result
    assert result.status == "insufficient_data"


def test_full_fifteen_minute_failure_window_and_missing_values():
    rows = [check(i, is_up=False, status_code=503, response_time_ms=3) for i in range(1, 16)]
    r = extract_at(rows[-1], rows)
    assert r.status == "partial_features" and r.values == (None, None, 1.0, 1.0, 0)
    rows[0] = check(1, is_up=None, status_code=None, response_time_ms=None)
    r = extract_at(rows[-1], rows)
    assert r.quality.known_outcomes == 14
    assert r.values == (None, None, None, 14/15, 0)


@pytest.mark.parametrize("invalid", [None, -1., math.nan, math.inf, -math.inf])
def test_invalid_success_latencies_and_exact_short_boundary(invalid):
    # Minute 4 is exactly 5 minutes before the anchor. Only the long median may use it.
    rows = [check(i, response_time_ms=invalid) for i in range(1, 11)]
    rows[4] = check(5, response_time_ms=0.)
    r = extract_at(rows[-1], rows)
    assert r.quality == WindowQuality(10, 10, 60, 10, 10, 1, 0)
    assert r.status == "partial_features" and r.values == (0, None, 0, 0, 0)


def test_even_median_stays_finite_at_float_limits():
    high = sys.float_info.max
    low = math.nextafter(high, 0.)
    rows = [check(i, response_time_ms=low if i <= 5 else high) for i in range(1, 11)]
    r = extract_at(rows[-1], rows)
    midpoint = low/2 + high/2
    assert r.values[:2] == (midpoint, high - midpoint)


def test_even_median_rounds_subnormal_pair_correctly():
    tiny = math.ulp(0.0)
    rows = [check(i, response_time_ms=tiny if i <= 5 else 2*tiny) for i in range(1, 11)]
    assert extract_at(rows[-1], rows).values.success_latency_p50_ms == 2*tiny


@pytest.mark.parametrize("changes", [
    {"is_up": 1}, {"config_revision": True}, {"us": 2.5}, {"id": True}, {"monitor_id": None},
    {"status_code": "503"}, {"response_time_ms": False},
])
def test_malformed_input_cannot_change_provenance_or_fractions(changes):
    with pytest.raises(ValueError):
        check(1, **changes)


def test_future_ids_backdated_and_future_times_with_smaller_ids_never_contribute():
    rows = [check(i, response_time_ms=i) for i in range(1, 10)]
    anchor = check(12, us=9*MINUTE, response_time_ms=10)
    future = [check(13, us=2*MINUTE), check(14, us=anchor.us), check(10, us=anchor.us+1)]
    future = [replace(r, is_up=False, status_code=None, error_category="timeout") for r in future]
    expected = extract_at(anchor, rows)
    assert expected.values == (5.5, 2.5, 0., 0., 0.)
    assert extract_at(anchor, rows + future) == expected
    offline = replay(sorted([*rows, anchor, *future], key=lambda r: (r.us, r.id)))
    assert next(r for r in offline if r.check_id == anchor.id) == expected


def test_incremental_id_order_matches_replay_and_independent_oracle_per_anchor():
    rng = random.Random(312)
    rows = [check(i, monitor_id=rng.choice((1, 2)), us=rng.randrange(33)*MINUTE + rng.randrange(2),
                  config_revision=rng.choice((1, 2)), source=rng.choice(("automatic", "automatic", "manual")),
                  response_time_ms=i, is_up=(i % 5 != 0), status_code=503 if i % 5 == 0 else 200)
            for i in range(1, 401)]
    batch = {r.check_id: r for r in replay(sorted(rows, key=lambda c: (c.monitor_id, c.us, c.id)))}
    previous = []
    complete = 0
    for anchor in rows:
        single = extract_at(anchor, reversed(previous))
        assert single == batch[anchor.id]
        previous.append(anchor)
        if anchor.source == "manual":
            assert single.status == "ineligible"
            continue
        ref = [c for c in rows if c.monitor_id == anchor.monitor_id and c.source == "automatic"
               and c.config_revision == anchor.config_revision and c.id <= anchor.id
               and anchor.us-15*MINUTE < c.us <= anchor.us]
        assert single.quality.checks == len(ref)
        assert single.quality.covered_minutes == len({c.us//MINUTE for c in ref})
        if single.quality.covered_minutes < 10:
            assert single.values is None
        else:
            complete += 1
            assert single.values.http_5xx_fraction == sum(c.status_code == 503 for c in ref)/len(ref)
    assert complete > 0


def test_dense_checks_count_as_attempts_and_non_timeout_errors_stay_distinct():
    rows = [check(i) for i in range(1, 11)]
    rows += [check(11, us=rows[-1].us, status_code=404, is_up=False),
             check(12, us=rows[-1].us, status_code=None, is_up=False, error_category="ConnectError")]
    r = extract_at(rows[-1], rows)
    assert (r.quality.checks, r.quality.covered_minutes) == (12, 10)
    assert r.values == (100, 0, 2/12, 0, 0)


def test_as_of_context_depends_on_visible_commits():
    # An imported/backfilled lower ID may become visible only in a later snapshot.
    # Reproducing the original point-in-time result requires its original input set.
    context = [check(i) for i in range(1, 9)]
    late, anchor = check(9), check(10)
    before = extract_at(anchor, context)
    after = extract_at(anchor, [*context, late])
    assert before.status == "insufficient_data" and after.status == "complete"


def test_input_order_duplicates_and_missing_timestamp():
    with pytest.raises(ValueError, match="ascending"):
        list(replay([check(2), check(1)]))
    with pytest.raises(ValueError, match="monitor order"):
        list(replay([check(1, monitor_id=2), check(2)]))
    with pytest.raises(ValueError, match="Duplicate"):
        extract_at(check(2), [check(1), check(1)])
    assert extract_at(check(1, us=None), []).reason == "missing_timestamp"
    assert list(replay([check(1, us=None)]))[0].values is None


def as_row(c):
    return dict(id=c.id, monitor_id=c.monitor_id, us=c.us, source=c.source, config_revision=c.config_revision,
                is_up=c.is_up, status_code=c.status_code, response_time_ms=c.response_time_ms,
                error_category=c.error_category)


@pytest.mark.parametrize("current", [True, False])
def test_readonly_replay_mode_summary(current, monkeypatch, capsys):
    revision = profile_db.CURRENT if current else profile_db.OLD
    rows = [as_row(check(i)) for i in range(1, 11)]
    if not current:
        for row in rows:
            del row["source"], row["config_revision"]
    @contextmanager
    def snapshot():
        yield object()
    monkeypatch.setattr(profile_db, "snapshot", snapshot)
    monkeypatch.setattr(profile_db, "metadata", lambda db: {"read_only": "on"})
    monkeypatch.setattr(profile_db, "schema", lambda db: ([revision], {}))
    monkeypatch.setattr(profile_db, "validate_schema", lambda v, cols: None)
    monkeypatch.setattr(profile_db, "stream", lambda db, query: iter(rows))
    assert replay_cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["scope"] == ("formal" if current else "legacy_diagnostic")
    assert report["covered"] == 1 and report["formal_covered"] == (1 if current else None)
    assert report["defined_values"] == dict.fromkeys(FeatureVector._fields, 1)


@pytest.mark.parametrize("failure", ["connect", "fetch", "close"])
def test_failed_replay_does_not_publish_partial_features(failure, monkeypatch, capsys):
    def fail():
        raise psycopg.OperationalError("private fixture message")

    @contextmanager
    def snapshot():
        if failure == "connect":
            fail()
        yield object()
        if failure == "close":
            fail()

    def stream(db, query):
        for i in range(1, 12):
            yield as_row(check(i))
        if failure == "fetch":
            fail()

    monkeypatch.setattr(profile_db, "snapshot", snapshot)
    monkeypatch.setattr(profile_db, "metadata", lambda db: {})
    monkeypatch.setattr(profile_db, "schema", lambda db: ([profile_db.CURRENT], {}))
    monkeypatch.setattr(profile_db, "validate_schema", lambda v, cols: None)
    monkeypatch.setattr(profile_db, "stream", stream)
    assert replay_cli.main() == 2
    report = json.loads(capsys.readouterr().out)
    assert report == {"status": "failed", "error_type": "OperationalError"}
