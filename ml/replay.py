"""Read-only feature replay summary. Run python -m ml.replay from the repository root."""
from collections import Counter
import json
import sys

import psycopg
from pydantic import ValidationError

from ml import profile_db as sql
from ml.features import FEATURE_VERSION, Check, FeatureVector, Scope, replay


def observations(rows):
    for row in rows:
        yield Check(id=row["id"], monitor_id=row["monitor_id"], us=row["us"],
                    source=row.get("source"), config_revision=row.get("config_revision"),
                    is_up=row["is_up"], status_code=row["status_code"],
                    response_time_ms=row["response_time_ms"], error_category=row["error_category"])


def summarize(rows, scope: Scope):
    statuses = Counter()
    defined = dict.fromkeys(FeatureVector._fields, 0)
    by_monitor = {}
    for result in replay(observations(rows), scope=scope):
        statuses[result.status] += 1
        counts = by_monitor.setdefault(result.monitor_id, {"anchors": 0, "covered": 0})
        counts["anchors"] += 1
        if result.values is not None:
            counts["covered"] += 1
            for name, value in zip(FeatureVector._fields, result.values):
                defined[name] += value is not None
    covered = sum(m["covered"] for m in by_monitor.values())
    return dict(feature_version=FEATURE_VERSION, feature_order=FeatureVector._fields, scope=scope,
                anchors=sum(statuses.values()), status_counts=dict(statuses), covered=covered,
                formal_covered=covered if scope == "formal" else None, defined_values=defined,
                monitors=by_monitor)


def main():
    try:
        with sql.snapshot() as db:
            snapshot = sql.metadata(db)
            versions, columns = sql.schema(db)
            version = sql.known_revision(versions)
            sql.validate_schema(version, columns)
            scope = "legacy_diagnostic" if version == sql.OLD else "formal"
            summary = summarize(sql.stream(db, sql.Queries(version).checks()), scope)
        report = dict(status="completed", snapshot=snapshot, revision=version, **summary)
    except (psycopg.Error, ValidationError, ValueError, OverflowError) as exc:
        # Do not publish partial counts, raw database errors or settings.
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        return 2
    print(json.dumps(report, indent=2, default=str, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
