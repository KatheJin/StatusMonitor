"""Reconcile a completed protected transcript with its own physical PostgreSQL database."""
import argparse
import hashlib
import json
from pathlib import Path

from ml.controlled_study import read_evidence
from ml.evaluate import utc_us
from scripts.ml_rehearsal import container_identity, inspect, mounted_volume, require, run


def verify(folder, expected_plan):
    receipt = hashlib.sha256((folder/"status.json").read_bytes()).hexdigest()
    plan, records, _ = read_evidence(folder, expected_plan, receipt)
    manifest = json.loads((folder/"run.json").read_text(encoding="utf-8"))
    project = plan["dataset_id"]
    db = manifest["db_container"]
    require(project.startswith("sm-rt-") and manifest["project"] == project, "Unexpected project.")
    mounted_volume(db, project, project+"_rehearsal_data")
    require(container_identity(db) == [manifest["cluster"], "ml_rehearsal"], "Unexpected cluster.")
    capture = project+"-capture-1"
    labels = inspect(capture, "Config.Labels")
    state = inspect(capture, "State")
    require(labels.get("com.docker.compose.project") == project and labels.get("com.docker.compose.service") == "capture"
            and inspect(capture, "Image") == manifest["image"] and state["Status"] == "exited"
            and state["ExitCode"] == 0 and not state["OOMKilled"], "Capture has not exited successfully.")
    query = """SELECT json_build_object('id',c.id,'monitor_id',c.monitor_id,'source',source,
        'config_revision',c.config_revision,'checked_at',checked_at,'status_code',status_code,
        'is_up',is_up,'response_time_ms',response_time_ms,'error_category',error,
        'snapshot_matches',check_url=m.url) FROM check_results c JOIN monitors m ON m.id=c.monitor_id
        ORDER BY c.id LIMIT 1001"""
    output = run(["docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=5000",
                  db, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "ml_rehearsal", "-d", "ml_rehearsal",
                  "-c", query], label="verify captured PostgreSQL rows")
    db_rows = [json.loads(line) for line in output.splitlines()]
    require(len(db_rows) == len(records) < 1001, "PostgreSQL count mismatch.")
    for saved, observed in zip(db_rows, records):
        require(saved.pop("snapshot_matches") is True, "Unexpected target snapshot.")
        captured = {k:v for k,v in observed.items() if k not in ("dataset_id", "observed_utc")}
        saved["checked_at"] = utc_us(saved["checked_at"])
        captured["checked_at"] = utc_us(captured["checked_at"])
        require(saved == captured, "PostgreSQL content mismatch.")
    return dict(status="verified", checks=len(records), capture_exit=0, original_snapshot_matches=len(records),
                capture_sha256=receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--plan-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.folder, args.plan_sha256)))


if __name__ == "__main__":
    main()
