"""Physical regression fixtures. Only the isolated launcher supplies these connection identities."""
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from threading import Event
import time

import psycopg
from psycopg.pq import TransactionStatus
import pytest

from ml import artifacts
from ml.evaluation import Fold
from ml.features import Check, replay
from ml.forest import Forest, ForestConfig
from ml.window import MINUTE
from shadow import store
from shadow.scoring import Outcome, load_model
from shadow.worker import Metrics, cycle


def owner():
    conn = psycopg.connect(host="127.0.0.1", port=os.environ["POSTGRES_PORT"], dbname="sm_shadow_lab",
                           user="lab_owner", password=os.environ["LAB_OWNER_PASSWORD"], autocommit=True)
    assert conn.execute("SELECT system_identifier::text,current_database() FROM pg_control_system()").fetchone() == (
        os.environ["SHADOW_TEST_CLUSTER"], "sm_shadow_lab")
    return conn


def target(db):
    return db.execute("INSERT INTO monitors(name,url,is_active) VALUES ('synthetic','http://fixture.invalid',false) "
                      "RETURNING id").fetchone()[0]


def sample(db, mid, minute, *, rev=1, source="automatic", up=True):
    return db.execute("""INSERT INTO check_results(monitor_id,config_revision,source,is_up,status_code,
        response_time_ms,checked_at) VALUES (%s,%s,%s,%s,%s,12,
        timestamptz '2020-01-01 00:00Z' + %s * interval '1 minute') RETURNING id""",
        (mid, rev, source, up, 200 if up else 503, minute)).fetchone()[0]


def run(db, model):
    return cycle(db, model, Metrics(), Event())


def saved(db, key):
    return db.execute("SELECT anchor_id,status,score,anomaly,attempts,evidence FROM shadow.predictions "
                      "WHERE model_key=%s ORDER BY anchor_id", (key,)).fetchall()


def test_privilege_boundary_and_core_schema():
    with owner() as admin, store.connect() as db:
        store.verify_boundary(db)
        assert admin.execute("SELECT version_num FROM public.alembic_version").fetchone() == ("a02_incidents",)
        for stmt in ("UPDATE public.check_results SET is_up=false WHERE false",
                     "INSERT INTO public.incidents DEFAULT VALUES", "INSERT INTO public.recovery_decisions DEFAULT VALUES",
                     "SELECT url FROM public.monitors", "DELETE FROM shadow.predictions WHERE false"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(stmt)


def test_transactions_retries_late_commit_and_replay():
    model = load_model("fixed","v1",".","")
    with owner() as admin, store.connect() as db:
        assert not admin.execute("SELECT 1 FROM monitors LIMIT 1").fetchone()
        a,b = target(admin),target(admin)
        with owner() as slow, slow.transaction():
            slow.execute("SELECT 1 FROM monitors WHERE id=%s FOR UPDATE", (a,))
            late = sample(slow,a,0)
            high = sample(admin,b,0)
            assert late < high
            assert run(db, model) == 1
            assert [r[0] for r in saved(admin,model.key)] == [high]
        assert run(db, model) == 1
        for i in range(1,9):
            sample(admin,a,i)
        sample(admin,a,9,source="manual")
        sample(admin,a,9,rev=0,source="legacy")
        sample(admin,a,9,rev=0)
        run(db,model)
        eligible = sample(admin,a,9)
        stream, = store.pending(db,model,1)
        anchor,_ = store.read_window(db,stream,100)
        assert anchor.id == eligible
        with pytest.raises(psycopg.errors.CheckViolation):
            store.persist(db,stream,model,anchor,Outcome("normal",score=-1,anomaly=False,latency_ms=1),{})
        assert store.pending(db,model,1) == [stream]

        unlocked = []
        class Failing:
            def score(self, feature):
                assert db.info.transaction_status == TransactionStatus.IDLE
                with admin.transaction():
                    admin.execute("SELECT 1 FROM monitors WHERE id=%s FOR UPDATE NOWAIT",(a,))
                unlocked.append(feature.check_id)
                raise RuntimeError("test-only transient")
        run(db,replace(model,scorer=Failing()))
        assert unlocked == [eligible]
        assert saved(admin,model.key)[-1][1:5] == ("temporary_failure",None,None,1)
        assert admin.execute("SELECT retry_at-updated_at=interval '1 second' FROM shadow.progress "
                             "WHERE monitor_id=%s AND model_key=%s",(a,model.key)).fetchone()==(True,)
        assert store.backlog(db,model)["backlog"] == 1
        # Hold this series at a deterministic retry deadline while exercising the other one.
        admin.execute("UPDATE shadow.progress SET retry_at=now()+interval '1 minute' WHERE monitor_id=%s",(a,))
        independent = sample(admin,b,1)
        cycle(db,replace(model,scorer=Failing()),Metrics(),Event())
        assert admin.execute("SELECT status FROM shadow.predictions WHERE anchor_id=%s",(independent,)).fetchone()==(
            "insufficient_data",)
        admin.execute("UPDATE shadow.progress SET retry_at=now() WHERE monitor_id=%s",(a,))
    # New connection/process state. Pending work is reconstructed from durable state.
    with owner() as admin, store.connect() as db:
        run(db,model)
        row = next(r for r in saved(admin,model.key) if r[0]==eligible)
        assert row[0:2] == (eligible,"normal") and row[3:5] == (False,2)
        assert admin.execute("SELECT last_retry_error FROM shadow.predictions WHERE anchor_id=%s",(eligible,)).fetchone()==("scoring_error",)
        assert len(row[5]["member_ids"]) == 10 and row[5]["values"]["failure_fraction"] == 0.
        assert not store.persist(db,stream,model,anchor,Outcome("temporary_failure","stale"),{})
        for i in range(10,14):
            sample(admin,a,i,up=False)
        new = sample(admin,a,14,rev=2)
        bad = admin.execute("""INSERT INTO check_results(monitor_id,config_revision,source,is_up,checked_at)
            VALUES (%s,2,'automatic',true,'infinity') RETURNING id""",(a,)).fetchone()[0]
        run(db,model)
        statuses = {r[0]:r[1] for r in saved(admin,model.key)}
        assert statuses[new]=="insufficient_data" and statuses[bad]=="invalid_input"
        assert "anomaly" in statuses.values() and len(statuses)==18
        assert run(db,model)==0 and not store.backlog(db,model)["backlog"]
        assert admin.execute("SELECT count(*) FROM incidents").fetchone()==(0,)
        # Independent detector still receives its own inputs and makes its usual dry-run decision.
        from app.incidents import consume_monitor
        from app.database import SessionLocal
        monitor = target(admin)
        admin.execute("UPDATE monitors SET is_active=true WHERE id=%s",(monitor,))
        for i in range(3):
            sample(admin,monitor,i,up=False)
        consume_monitor(SessionLocal,monitor)
        assert admin.execute("SELECT state,outcome,reason FROM incidents JOIN recovery_decisions ON "
                             "incident_id=incidents.id WHERE monitor_id=%s",(monitor,)).fetchone()==(
                             "open","denied","unmanaged_monitor")
        for i in range(3,6):
            sample(admin,monitor,i)
        run(db,model)
        assert admin.execute("SELECT state FROM incidents WHERE monitor_id=%s",(monitor,)).fetchone()==("open",)
        consume_monitor(SessionLocal,monitor)
        assert admin.execute("SELECT state,outcome FROM incidents JOIN recovery_decisions ON incident_id=incidents.id "
                             "WHERE monitor_id=%s",(monitor,)).fetchall()==[("resolved","denied")]
        admin.execute("UPDATE monitors SET is_active=false,config_revision=2 WHERE id=%s",(monitor,))


def test_forest_load_recovery_and_version_switch():
    with owner() as admin:
        mid=target(admin)
        for i in range(12):
            sample(admin,mid,i)
    folder=Path(os.environ["LAB_MODELS_DIR"]).resolve()
    assert folder.parent.parent == Path(tempfile.gettempdir()).resolve() and folder.parent.name.startswith("sm-shadow-")
    assert folder.name == "models" and not any(folder.iterdir())
    samples=[Check(i+1,1,i*MINUTE,"automatic",1,True,200,float(10+i%4),None) for i in range(25)]
    rows=tuple(replay(samples))[15:]
    model=Forest.fit(Fold("train",15*MINUTE,25*MINUTE,rows,(),15), ForestConfig(n_estimators=4))
    pins={}
    for v in ("v0.1.0","v0.2.0"):
        pins[v]=artifacts.save(folder,v,model,dataset_id="isolated-synthetic",evidence_track="synthetic",
                               training_sha256=sha256(artifacts.encoded([r.values for r in rows])).hexdigest(),
                               source_commit=os.environ["SHADOW_SOURCE_COMMIT"],threshold=.55,
                               evaluation={"purpose":"engineering fixture"})
    # Save the pin separately for the process-level, read-only bind mount test.
    (folder.parent/"pin.txt").write_text(pins["v0.1.0"],encoding="ascii")
    path=folder/"v0.1.0.json"
    original=path.read_bytes()
    path.write_bytes(b"damaged fixture")
    with owner() as admin, store.connect() as db:
        unavailable=load_model("forest","v0.1.0",folder,pins["v0.1.0"])
        run(db,unavailable)
        failed=[r for r in saved(admin,unavailable.key) if r[1]=="model_unavailable"]
        assert failed and all(r[2:4]==(None,None) for r in failed)
        path.write_bytes(original)
        path.chmod(0o444)
        time.sleep(1.1)
        for v,pin in pins.items():
            fitted=load_model("forest",v,folder,pin)
            assert fitted.scorer is not None
            run(db,fitted)
            assert store.backlog(db,fitted)["backlog"] == 0
            seen=saved(admin,fitted.key)
            assert any(r[2] is not None and r[5]["quality_approved"] is False for r in seen)
            if v=="v0.1.0":
                assert all(next(r for r in seen if r[0]==f[0])[4]==2 for f in failed)
        assert len(saved(admin,fitted.key))==len(saved(admin,unavailable.key))
        assert run(db,load_model("forest","v0.1.0",folder,pins["v0.1.0"])) == 0


def test_point_in_time_and_context_bound():
    fixed = load_model("fixed","v1",".","")
    with owner() as admin, store.connect() as db:
        mid = target(admin)
        future = sample(admin,mid,100)
        members = [sample(admin,mid,i) for i in range(9)]
        manual = sample(admin,mid,9,source="manual")
        other_rev = sample(admin,mid,9,rev=2)
        end = sample(admin,mid,9)
        members.append(end)
        cycle(db,fixed,Metrics(),Event(),context_limit=9)
        attempt = admin.execute("SELECT status,error_category FROM shadow.predictions WHERE "
                                "model_key=%s AND anchor_id=%s",(fixed.key,end)).fetchone()
        assert attempt == ("temporary_failure","context_limit")
        time.sleep(1.1)
        run(db,fixed)
        status,proof = admin.execute("SELECT status,evidence FROM shadow.predictions WHERE "
                                     "model_key=%s AND anchor_id=%s",(fixed.key,end)).fetchone()
        assert status == "normal" and proof["member_ids"] == members
        assert not {future,manual,other_rev}.intersection(proof["member_ids"])


def test_window_exact_microsecond_bounds_and_earliest_decodable_date():
    with owner() as admin, store.connect() as db:
        mid = target(admin)
        def insert(stamp):
            return admin.execute("""INSERT INTO check_results(monitor_id,config_revision,source,is_up,checked_at)
                VALUES (%s,1,'automatic',true,%s::timestamptz) RETURNING id""",(mid,stamp)).fetchone()[0]
        first = insert("0001-01-01 00:00:00+00")
        inside = insert("0001-01-01 00:00:00.000001+00")
        end = insert("0001-01-01 00:15:00+00")
        insert("0001-01-01 00:15:00+00")
        for anchor_id, expected in ((first,[first]), (end,[inside,end])):
            anchor, members = store.read_window(db,store.Stream(mid,1,anchor_id-1,0),16)
            assert anchor.id == anchor_id and [row.id for row in members] == expected
