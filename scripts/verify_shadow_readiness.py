"""Rehearse the production boundary and measure synthetic replay in a fresh Docker project."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

from scripts.ml_rehearsal import ROOT, container_identity, inspect, mounted_volume, require, run
from scripts.shadow_lifecycle import finish, network_overlay
from scripts.verify_shadow import port, wait_for
from scripts.shadow_measure import distribution
from shadow.deployment import settings
from shadow.provision import install, retire


def core_digest(db):
    digest = sha256()
    tables = db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").fetchall()
    for table, in tables:
        from psycopg import sql
        with db.cursor() as cur, cur.copy(sql.SQL("COPY (SELECT * FROM public.{} ORDER BY 1) TO STDOUT (FORMAT binary)")
                                         .format(sql.Identifier(table))) as copy:
            for block in copy:
                digest.update(block)
    return digest.digest()


def deny(db, statement):
    try:
        db.execute(statement)
    except (psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation):
        return
    raise AssertionError("An out-of-scope statement succeeded.")


def system_usage(container):
    values = run(["docker","exec",container,"sh","-ec",
                  "cat /sys/fs/cgroup/cpu.stat /sys/fs/cgroup/memory.current"], label="database cgroup counters").splitlines()
    return int(next(x.split()[1] for x in values if x.startswith("usage_usec "))), int(values[-1])


def plan(db, last):
    # Capture the actual two parameterized reads with the same login and row visibility.
    from shadow import store
    from psycopg.rows import dict_row
    plans = []
    class Recorder:
        info = db.info
        transaction = db.transaction
        def execute(self, query, args=None):
            if args:
                root = db.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+query, args).fetchone()["QUERY PLAN"][0]
                names = set()
                def walk(node):
                    names.add(node.get("Index Name",node["Node Type"]))
                    for child in node.get("Plans",[]):
                        walk(child)
                p = root["Plan"]
                walk(p)
                plans.append(dict(ms=round(root["Execution Time"],3), hit=p["Shared Hit Blocks"],
                                  read=p["Shared Read Blocks"], nodes=sorted(names)))
            return db.execute(query,args)
    original = db.row_factory
    db.row_factory = dict_row
    try:
        store.read_window(Recorder(), store.Stream(9,1,last,0),4096)
    finally:
        db.row_factory = original
    return plans


def seed(db, mid, first, last):
    db.execute("""INSERT INTO check_results(monitor_id,config_revision,source,is_up,status_code,response_time_ms,checked_at)
      SELECT %s,1,'automatic',true,200,12+i%%13,timestamptz '2020-01-01 UTC'+i*interval '1 minute'
      FROM generate_series(%s::integer,%s::integer) i""", (mid,first,last))


@contextmanager
def lab_database(env, dbid, cluster):
    conn = psycopg.connect(host="127.0.0.1", port=port(dbid,5432), dbname="statusmonitor", user="lab_owner",
                           password=env["LAB_OWNER_PASSWORD"], connect_timeout=4, autocommit=True)
    try:
        require(conn.execute("SELECT current_database(),system_identifier::text FROM pg_control_system()").fetchone()
                == ("statusmonitor", cluster), "Wrong disposable PostgreSQL identity.")
        yield conn
    finally:
        conn.close()


def acceptance(full):
    project = "sm-ready-"+uuid4().hex[:12]
    side = project+"-side"
    work = Path(tempfile.mkdtemp(prefix=project+"-"))
    secret = work/"worker-login"
    secret.write_text(secrets.token_hex(24),encoding="ascii")
    secret.chmod(0o444)
    env = {**os.environ,"LAB_OWNER_PASSWORD":secrets.token_hex(24),"COMPOSE_PROJECT_NAME":project,
           "SHADOW_PASSWORD_FILE":str(secret),"SHADOW_NETWORK":project+"_private",
           "SHADOW_MODE":"production","SHADOW_ENABLED":"1","SHADOW_MONITOR_ID":"9","SHADOW_REVISION":"1",
           "SHADOW_FIRST_ID":"2","SHADOW_LAST_ID":"tail","SHADOW_SCORER":"fixed","SHADOW_VERSION":"v1",
           "SHADOW_SHA256":""}
    overlay=network_overlay(work,project,"private")
    def core(*args):
        return run(["docker","compose","-p",project,"-f","demo/readiness/compose.yaml","-f",overlay,*args],
                   env=env,label="readiness "+args[0],timeout=300)
    def ai(*args, stdin=None):
        return run(["docker","compose","-p",side,"-f","deploy/shadow/compose.yaml",*args],
                   env={**env,"COMPOSE_PROJECT_NAME":side},stdin=stdin,label="isolated shadow "+args[0],timeout=300)
    require(not core("ps","-aq") and not run(["docker","volume","ls","-q","--filter","name="+project],
            label="new project"),"Expected a fresh project.")
    print("Fresh synthetic project",project,flush=True)
    core("up","-d","--wait","db")
    cid=core("ps","-q","db")
    mounted_volume(cid,project,project+"_lab_data")
    success=side_verified=False
    try:
        cluster,name=container_identity(cid)
        require(name=="statusmonitor" and inspect(cid,"Config.Labels")["com.docker.compose.project"]==project,
                "Unexpected database identity.")
        env.update(SHADOW_CLUSTER_ID=cluster,POSTGRES_DB=name,POSTGRES_HOST="127.0.0.1",POSTGRES_PORT=port(cid,5432),
                   POSTGRES_USER="lab_owner",POSTGRES_PASSWORD=env["LAB_OWNER_PASSWORD"])
        require(not ai("--profile","shadow","ps","-aq"),"Side project already exists.")
        require(run(["docker","network","inspect","--format","{{.Internal}}",env["SHADOW_NETWORK"]],
                    label="isolated internal network")=="true","Expected a private internal bridge.")
        side_verified=True
        def migrate(*args, config=env):
            return run([sys.executable,"-m","alembic",*args],env=config,label="disposable migration")
        with lab_database(env,cid,cluster) as db:
            migrate("upgrade","a02_incidents")
            db.execute("""INSERT INTO monitors(id,name,url,is_active) VALUES
                (9,'synthetic replay','http://api:8000/health',false),
                (11,'isolated real HTTP','http://api:8000/health',true)""")
            seed(db,9,0,1)
            db.execute("""INSERT INTO check_results(monitor_id,config_revision,source,is_up)
                VALUES(9,1,'manual',true),(9,2,'automatic',true),(11,1,'automatic',true)""")
            before=core_digest(db)
            try:
                migrate("-n","shadow","upgrade","head",config={**env,"SHADOW_CLUSTER_ID":str(int(cluster)+1)})
            except RuntimeError:
                pass
            else:
                raise AssertionError("Identity mismatch accepted.")
            require(db.execute("SELECT to_regnamespace('shadow') IS NULL").fetchone()==(True,),"Unexpected migration.")
            migrate("-n","shadow","upgrade","head")
            migrate("-n","shadow","downgrade","base")
            migrate("-n","shadow","upgrade","head")
            migrate("check")
            install(db,settings(env),secret.read_text())
            require(core_digest(db)==before,"Core digest mismatch after shadow upgrade/downgrade/upgrade.")
        def limited():
            return psycopg.connect(host="127.0.0.1",port=env["POSTGRES_PORT"],dbname=name,user="sm_shadow_prod",
                                   password=secret.read_text(),autocommit=True,connect_timeout=4)
        with limited() as db:
            require(db.execute("SELECT id FROM shadow.inputs").fetchall()==[(2,)],"Row authorization failure.")
            for stmt in ("SELECT check_url FROM public.check_results","SELECT error FROM public.check_results",
                         "UPDATE public.monitors SET is_active=false","DELETE FROM public.check_results WHERE false",
                         "INSERT INTO public.incidents DEFAULT VALUES","DELETE FROM public.recovery_decisions WHERE false",
                         "UPDATE shadow.authorization SET first_id=1","DELETE FROM shadow.predictions WHERE false",
                         "INSERT INTO shadow.progress VALUES (11,1,'http-checks-v1','fixed:v1')",
                         "INSERT INTO shadow.progress VALUES (9,1,'http-checks-v1','forest:bad')",
                         "INSERT INTO shadow.progress VALUES (9,1,'http-checks-v1','fixed:v1',1)"):
                deny(db,stmt)
            from psycopg.rows import dict_row
            from shadow.store import verify_boundary
            db.row_factory=dict_row
            for changed in ({"SHADOW_CLUSTER_ID":str(int(cluster)+1)}, {"SHADOW_MONITOR_ID":"11"}):
                with patch.dict(os.environ,{**env,**changed}):
                    try:
                        verify_boundary(db)
                    except RuntimeError:
                        pass
                    else:
                        raise AssertionError("Unexpected cluster or scope accepted by worker.")
        with lab_database(env,cid,cluster) as db:
            db.execute("UPDATE shadow.authorization SET last_id=2")
            seed(db,9,-1,-1)
            # Simulate a pre-existing derived row from an owner's earlier authorization.
            db.execute("INSERT INTO shadow.progress(monitor_id,config_revision,feature_version,model_key,last_check_id)"
                       " VALUES (9,1,'http-checks-v1','fixed:v1',1)")
            with limited() as restricted:
                require(restricted.execute("SELECT id FROM shadow.inputs").fetchall()==[(2,)],"Upper bound ignored.")
                require(not restricted.execute("SELECT * FROM shadow.progress").fetchall(),"Out-of-scope cursor visible.")
            db.execute("DELETE FROM shadow.progress WHERE monitor_id=9")
            # Keep the original deterministic history for the load experiment.
            db.execute("DELETE FROM check_results WHERE checked_at<timestamptz '2020-01-01 UTC' AND monitor_id=9")
            db.execute("UPDATE shadow.authorization SET last_id=NULL")
        core("build","api")
        ai("build","ai-worker")
        core("up","-d","--no-deps","api")
        api="http://127.0.0.1:"+port(core("ps","-q","api"),8000)
        with httpx.Client(timeout=5,trust_env=False) as http:
            wait_for(lambda:http.get(api+"/db-health").raise_for_status(),60,"lab API")
            core("up","-d","--no-deps","worker")
            ai("up","-d","--no-deps","ai-worker")
            worker=ai("ps","-q","ai-worker")
            require(set(inspect(worker,"NetworkSettings.Networks"))=={env["SHADOW_NETWORK"]}
                    and inspect(worker,"Config.User")=="appuser" and inspect(worker,"HostConfig.CapDrop")==["ALL"]
                    and inspect(worker,"HostConfig.ReadonlyRootfs") and inspect(worker,"HostConfig.Memory")==192*1024**2
                    and inspect(worker,"HostConfig.NanoCpus")==500_000_000 and inspect(worker,"HostConfig.PidsLimit")==64
                    and all(m["Destination"]=="/run/secrets/login" and not m["RW"] for m in inspect(worker,"Mounts")),
                    "Unexpected production container boundary.")
            def persisted():
                with lab_database(env,cid,cluster) as db:
                    return db.execute("SELECT count(*) FROM shadow.predictions").fetchone()[0]
            wait_for(persisted,30,"first scoped prediction")
            report=json.loads(run([sys.executable,"-m","reporting","--monitor","9","--revision","1",
                "--start","2020-01-01T00:00:00Z","--end","2020-01-01T00:02:00Z","--format","json",
                "--mock-provider"],env=env,label="read-only scoped reporting CLI"))
            proof=report["supporting_evidence"]
            require(proof["checks"]["up"]==2 and proof["sampling"]["coverage"]==1
                    and proof["shadow"]["outside_scope"]==1 and proof["shadow"]["eligible"]==1
                    and proof["shadow"]["scored"]==0 and proof["shadow"]["status_counts"]=={"insufficient_data":1}
                    and report["provider"]["status"]=="provider_prioritized","Report reconciliation failed.")
            print("PASS read-only reporting CLI against scoped physical PostgreSQL",flush=True)
            core("stop","db")
            def exporter():
                return run(["docker","exec",worker,"python","-c","import urllib.request; "
                    "print(urllib.request.urlopen('http://localhost:8002/metrics',timeout=3).read().decode())"],
                    label="AI exporter")
            wait_for(lambda:"statusmonitor_ai_backlog NaN" in exporter() and
                     "statusmonitor_ai_database_errors_total 0.0" not in exporter(),30,"database outage")
            core("start","db")
            core("up","-d","--wait","db")
            # A stopped container retains its identity. A dynamically published port may change.
            env["POSTGRES_PORT"]=port(cid,5432)
            with lab_database(env,cid,cluster) as db:
                seed(db,9,2,2)
            wait_for(lambda:persisted()==2,65,"automatic database reconnection")
            ai("stop","ai-worker")
            with lab_database(env,cid,cluster) as db:
                def automatic():
                    return db.execute("SELECT count(*) FROM check_results WHERE monitor_id=11 AND source='automatic' "
                                      "AND check_url IS NOT NULL AND status_code=200").fetchone()[0]
                before=automatic()
                # This probe follows a physical DB shutdown. The core SQLAlchemy pool can
                # discard a stale connection on one cycle before succeeding on the next.
                wait_for(lambda:automatic()>before,150,"official monitoring with AI stopped")
                # The existing API pool may hold a stale connection after a real DB shutdown.
                # Measure this separately from steady-state on/off latency, including failed responses.
                recovery=[]
                def recovered():
                    value=http.post(api+"/monitors/11/check")
                    recovery.append(value.status_code)
                    return value.is_success and value.json()["status_code"]==200
                wait_for(recovered,30,"core API reconnect after physical database outage")
                print("Post-outage API response codes:",recovery,flush=True)
                print("PASS migration round trip, core digest, restricted grants, real database outage/reconnect, "
                      "verified resource limits and independent 60-second HTTP worker",flush=True)
                measurements=benchmark(ai,db,limited,cid,http,api,full)
                core("stop","worker")
                before=core_digest(db)
                try:
                    migrate("-n","shadow","downgrade","base")
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("Downgrade accepted while production role still existed.")
                retire(db,settings(env))
                require(db.execute("SELECT count(*)>0 FROM shadow.predictions").fetchone()==(True,),
                        "Retirement lost predictions.")
                migrate("-n","shadow","downgrade","base")
                require(core_digest(db)==before,"Core changed during scoped decommission.")
                print("PASS post-provision retirement, guarded downgrade and core reconciliation",flush=True)
                (work/"summary.json").write_text(json.dumps(dict(dataset="synthetic",core_unchanged=True,
                    shadow_revision="s02_scope",post_outage_http=recovery,benchmarks=measurements),indent=2),
                    encoding="utf-8")
        success=True
    finally:
        if side_verified:
            ai("--profile","shadow","down" if success else "stop")
        finish(core,project,cid,success)
        if success:
            # Only images tagged by this invocation; shared base images and build cache remain.
            for image in (project+"-app:local",side+"-fixed:local"):
                run(["docker","image","rm",image],label="release owned image tag")
        secret.chmod(0o600)
        secret.unlink()
        Path(overlay).unlink()
    print("PASS scoped readiness acceptance; aggregate report in temporary directory",work.name,flush=True)


def benchmark(ai,db,limited,cid,http,api,full):
    """Measure a bounded resumed tail; seed the cursor only inside this synthetic database."""
    count = 256 if full else 128
    scenarios = [(1,1),(7,1),(30,1),(30,4)] if full else [(1,1)]
    reports=[]
    previous = 3  # minutes 0,1 and 2 were inserted by the boundary/outage rehearsal.
    def probe(active=None):
        times=[]
        for _ in range(40):
            started=time.perf_counter()
            r=http.post(api+"/monitors/11/check").raise_for_status().json()
            require(r["status_code"]==200,"Isolated HTTP probe failed.")
            times.append((time.perf_counter()-started)*1000)
            if active and not active():
                times.pop()  # Exclude the HTTP request spanning the end of the measured replay.
                break
        require(len(times)>=2,"Insufficient paired HTTP samples during replay.")
        return distribution(times)
    def sizes():
        return db.execute("""SELECT pg_table_size('shadow.predictions'),
            pg_indexes_size('shadow.predictions'),coalesce(sum(pg_column_size(evidence)),0)
            FROM shadow.predictions""").fetchone()
    for days,monitors in scenarios:
        total=days*1440
        if previous<total:
            seed(db,9,previous,total-1)
            previous=total
        if monitors>1:
            for mid in range(20,20+monitors-1):
                db.execute("INSERT INTO monitors(id,name,url,is_active) VALUES (%s,'synthetic','http://api:8000/health',false)",(mid,))
                seed(db,mid,0,total-1)
        db.execute("ANALYZE public.check_results")
        db.execute("ANALYZE shadow.authorization")
        # Remove earlier synthetic benchmark predictions for this same tail only.
        # This is an isolated resume simulation; no production maintenance uses this code.
        tail = db.execute("""SELECT id FROM check_results WHERE monitor_id=9 AND config_revision=1
            AND source='automatic' ORDER BY id DESC OFFSET %s LIMIT 1""",(count,)).fetchone()[0]
        db.execute("DELETE FROM shadow.predictions WHERE anchor_id>%s AND monitor_id=9",(tail,))
        db.execute("UPDATE shadow.progress SET last_check_id=%s WHERE monitor_id=9",(tail,))
        with limited() as worker:
            plans=plan(worker,tail)
        before=sizes()
        off=probe()
        def replay():
            with (ROOT/"scripts/shadow_measure.py").open("rb") as routine:
                return json.loads(ai("run","--rm","--no-deps","-T","-e","SHADOW_BENCHMARK=isolated-synthetic",
                                     "-e","SHADOW_BENCH_COUNT="+str(count),"ai-worker","python","-",stdin=routine))
        cpu,memory=system_usage(cid)
        wal_start=db.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
        with ThreadPoolExecutor(max_workers=1) as pool:
            result=pool.submit(replay)
            def active():
                if result.done():
                    result.result()
                return db.execute("SELECT count(*) FROM pg_stat_activity WHERE application_name='statusmonitor_shadow' "
                                  "AND usename='sm_shadow_prod'").fetchone()[0]
            wait_for(active,40,"active benchmark client")
            on=probe(lambda: db.execute("SELECT last_check_id < (SELECT max(id) FROM shadow.inputs) "
                                        "FROM shadow.progress WHERE monitor_id=9").fetchone()[0])
            report=result.result(timeout=300)
        cpu_end,memory_end=system_usage(cid)
        wal=db.execute("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)",(wal_start,)).fetchone()[0]
        after=sizes()
        storage=dict(zip(("table_bytes","index_bytes","jsonb_bytes"),(end-start for start,end in zip(before,after))))
        require(db.execute("SELECT count(*) FROM shadow.predictions WHERE anchor_id>%s AND monitor_id=9",
                           (tail,)).fetchone()[0]==count,"Replay count mismatch.")
        row=dict(days=days,monitors=monitors,synthetic_history=total*monitors,
              plan=plans,storage_growth=storage,table_after_bytes=after[0],indexes_after_bytes=after[1],
              db_cpu_seconds=round((cpu_end-cpu)/1e6,3),db_memory_mib=[round(i/2**20,1) for i in (memory,memory_end)],
              wal_bytes=int(wal),http_ai_off_ms=off,http_ai_on_ms=on,**report)
        reports.append(row)
        print("BENCH "+json.dumps(row),flush=True)
    return reports


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full",action="store_true",help="Include 7d, 30d and four co-resident monitor histories.")
    acceptance(parser.parse_args().full)
