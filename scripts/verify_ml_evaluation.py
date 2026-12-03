"""Run a fresh local PostgreSQL and HTTP acceptance with a loopback-only fixture."""
import argparse
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from demo.incidents.fixture import local_experiment
from ml.evaluate import evaluate_files, read_study
from ml.features import FEATURE_VERSION
from scripts.ml_rehearsal import FIXTURE_DB, child, container_identity, inspect, mounted_volume, require, run


def measure(directory):
    from app.checker import run_check
    from app.database import SessionLocal
    from app.models import Monitor
    from ml import profile_db as sql
    from ml.replay import observations
    from ml.features import replay

    study_id = directory.name
    ledger_path = directory / "stimuli.jsonl"
    # Request counts set a virtual one-minute replay clock. Database timestamps are left untouched.
    phases = (("healthy",40), ("healthy",18), ("slow",8), ("healthy",4), ("intermittent",6),
              ("healthy",12), ("healthy",18), ("spike",1), ("healthy",3), ("timeout",1),
              ("healthy",3), ("intermittent",8), ("healthy",8))
    with local_experiment(ledger_path) as (experiment, url), SessionLocal() as session:
        monitor = Monitor(name="controlled local fixture", url=url)
        session.add(monitor)
        session.commit()
        monitor_id = monitor.id
        for mode, attempts in phases:
            experiment.switch(mode)
            for _ in range(attempts):
                run_check(monitor, session, source="automatic")

    with sql.snapshot() as db:
        checks = list(observations(sql.stream(db, sql.Queries(sql.CURRENT).checks())))
        real_covered = sum(r.values is not None for r in replay(checks))
    require(len(checks) == sum(n for _,n in phases) and all(
        r.monitor_id == monitor_id and r.config_revision == 1 and r.source == "automatic" for r in checks),
        "Unexpected committed sample cohort.")
    require(sum(r.status_code == 503 for r in checks) == 7 and sum(r.error_category == "timeout" for r in checks) == 1,
            "HTTP fixture outcomes disagree with configured stimuli.")
    require(all(r.is_up for r in checks[-8:]), "Fixture did not recover.")

    epoch = datetime(2020, 1, 1, tzinfo=timezone.utc)
    def stamp(i):
        return (epoch+timedelta(minutes=i)).isoformat()
    events = []
    pulse = []
    begins = {}
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if e["action"] in ("spike_start", "spike_end"):
            pulse.append(e)
        if e["action"] == "start":
            begins[e["phase"]] = e
        elif e["action"] == "end":
            start = begins.pop(e["phase"])
            if e["mode"] != "healthy":
                samples = checks[start["request_offset"]:e["request_offset"]]
                if e["mode"] in ("slow", "spike"):
                    delayed = samples[:1] if e["mode"] == "spike" else samples
                    require(all(c.status_code == 200 and c.response_time_ms >= 1000*e["delay_seconds"]
                                for c in delayed), "Configured pre-header delay was not measured.")
                events.append(dict(id=str(e["phase"]), start=stamp(start["request_offset"]),
                                   end=stamp(e["request_offset"]), mechanism=e["mode"],
                                   evidence_ref=f"stimuli.jsonl#{e['phase']}"))
    require(not begins and len(events) == 5, "Incomplete independent stimulus ledger.")
    require([p["action"] for p in pulse] == ["spike_start","spike_end"]
            and pulse[0]["phase"] == pulse[1]["phase"] and pulse[0]["utc"] < pulse[1]["utc"],
            "Missing independent spike timing.")
    series = dict(dataset_id=study_id, dataset_kind="controlled", monitor_id=monitor_id, revision=1)
    study = dict(
        feature_version=FEATURE_VERSION, series=series, time_basis="virtual_cadence",
        split=dict(start=stamp(0), validation=stamp(40), test=stamp(88), end=stamp(len(checks))),
        labels=dict(series=series, time_basis="virtual_cadence", reviewed_from=stamp(0),
                    reviewed_to=stamp(len(checks)), events=events,
                    review_ref="whole-run local fixture schedule on virtual clock"),
        threshold_grid=[0.5, 1, 2, 3, 5, 20], validation_false_alert_budget=3,
    )
    study_path, checks_path = directory / "study.json", directory / "checks.jsonl"
    study_path.write_text(json.dumps(study, indent=2), encoding="utf-8")
    with checks_path.open("x", encoding="utf-8") as f:
        for index, check in enumerate(sorted(checks,key=lambda r:r.id)):
            row = asdict(check)
            del row["us"]
            row.update(dataset_id=study_id, checked_at=stamp(index))
            f.write(json.dumps(row)+"\n")
    result = evaluate_files(study_path, checks_path)
    for model in result["models"].values():
        require(model["validation"]["events"] == 2 and model["test"]["events"] == 3
                and model["test"]["scorable"] == len(checks)-88-15, "Evaluation accounting differs.")
    (directory / "evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    from demo.incidents.realtime import frozen_plan
    from ml.evaluation import partition
    from ml.forest_study import run_comparison
    _, cohort, ledger, split, stream = read_study(study_path, checks_path)
    virtual = list(stream)
    protocol = frozen_plan(study_id, epoch, "virtual-calculation")
    protocol["validation_false_alert_budget"] = study["validation_false_alert_budget"]
    scores, _, _ = run_comparison(partition(virtual, cohort, ledger, split), {r.id:r.us for r in virtual}, protocol)
    (directory/"virtual-comparison.json").write_text(json.dumps(
        dict(track="virtual_cadence", models=scores), allow_nan=False, indent=2), encoding="utf-8")
    print(json.dumps(dict(checks=len(checks), real_time_covered=real_covered, virtual_test_events=3,
                          http_503=7, timeout=1, virtual_models=list(scores))))


def main():
    from ml import profile_db as sql
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help=argparse.SUPPRESS)
    if parser.parse_args().measure:
        # This subprocess needs a generated clone password and the verified cluster identity.
        from app.config import settings
        with sql.snapshot() as db:
            ident = db.execute("SELECT system_identifier::text AS cluster,current_database() AS db FROM pg_control_system()").fetchone()
            require(settings.postgres_host == "127.0.0.1" and settings.postgres_user == FIXTURE_DB
                    and ident == {"cluster":os.environ["EXPERIMENT_CLUSTER"],"db":FIXTURE_DB}
                    and sql.known_revision(sql.schema(db)[0]) == sql.CURRENT
                    and not db.execute("SELECT 1 FROM monitors LIMIT 1").fetchone(), "Expected empty migrated clone.")
        measure(Path(os.environ["EXPERIMENT_OUTPUT"]))
        return
    project = "sm-eval-" + uuid4().hex[:12]
    directory = Path(tempfile.mkdtemp(prefix=project+"-"))
    env = {**os.environ, "REHEARSAL_PASSWORD": secrets.token_hex(32)}
    compose = ["docker","compose","-p",project,"-f","demo/ml-rehearsal/compose.yaml"]
    volume = project+"_rehearsal_data"
    require(not run(["docker","volume","ls","-q","--filter","name="+volume], label="fresh volume")
            and not run(compose+["ps","-aq"],env=env,label="fresh project"), "Existing resources.")
    run(compose+["up","-d","--wait","db"], env=env,label="start experiment db")
    cid = run(compose+["ps","-q","db"],env=env,label="experiment db")
    mounted_volume(cid,project,volume)
    try:
        cluster,name = container_identity(cid)
        ports = inspect(cid,"NetworkSettings.Ports")["5432/tcp"]
        require(name == FIXTURE_DB and len(ports)==1 and ports[0]["HostIp"]=="127.0.0.1", "Invalid clone binding.")
        env.update(POSTGRES_DB=name,POSTGRES_USER=FIXTURE_DB,POSTGRES_PASSWORD=env["REHEARSAL_PASSWORD"],
                   POSTGRES_HOST="127.0.0.1",POSTGRES_PORT=ports[0]["HostPort"],EXPERIMENT_CLUSTER=cluster,
                   EXPERIMENT_OUTPUT=str(directory),NO_PROXY="127.0.0.1",no_proxy="127.0.0.1")
        import psycopg
        with psycopg.connect(host="127.0.0.1",port=env["POSTGRES_PORT"],user=FIXTURE_DB,dbname=name,
                             password=env["REHEARSAL_PASSWORD"],connect_timeout=4) as conn:
            require(conn.execute("SELECT system_identifier::text,current_database() FROM pg_control_system()").fetchone()
                    == (cluster, name) and not conn.execute("SELECT 1 FROM pg_tables WHERE schemaname='public'").fetchone(),
                    "Published port must reach fresh experiment database.")
        child(env,["-m","alembic","upgrade",sql.CURRENT],"migrate isolated experiment")
        print(child(env,["-m","scripts.verify_ml_evaluation","--measure"],"controlled measurements"))
        print(f"Controlled evidence: {directory}")
    finally:
        run(["docker","stop",cid],label="stop isolated experiment database")


if __name__ == "__main__":
    main()
