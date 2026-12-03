"""Disposable Docker/physical PostgreSQL shadow inference acceptance. No production connection."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql

from scripts.ml_rehearsal import ROOT, container_identity, inspect, mounted_volume, require, run
from scripts.shadow_lifecycle import finish, network_overlay


def wait_for(f, seconds, label):
    until = time.monotonic()+seconds
    while time.monotonic()<until:
        try:
            value = f()
            if value:
                return value
        except (httpx.TransportError, httpx.HTTPStatusError):
            pass
        time.sleep(0.5)
    raise RuntimeError("Timed out: "+label)


def port(container, internal):
    ports = inspect(container, "NetworkSettings.Ports")[f"{internal}/tcp"]
    require(len(ports)==1 and ports[0]["HostIp"]=="127.0.0.1","Expected private port.")
    return ports[0]["HostPort"]


def acceptance():
    project="sm-shadow-"+uuid4().hex[:12]
    work=Path(tempfile.mkdtemp(prefix=project+"-"))
    folder=work/"models"
    folder.mkdir(mode=0o755)
    env={**os.environ,"COMPOSE_PROJECT_NAME":project,"LAB_OWNER_PASSWORD":secrets.token_hex(24),
         "LAB_GRAFANA_PASSWORD":secrets.token_hex(24),
         "SHADOW_DB_PASSWORD":secrets.token_hex(24),"LAB_MODELS_DIR":str(folder),
         "SHADOW_MODE":"lab","SHADOW_SCORER":"fixed","SHADOW_VERSION":"v1","SHADOW_SHA256":""}
    base=["docker","compose","-p",project,"-f","demo/shadow/compose.yaml","-f",network_overlay(work,project,"shadow")]
    def compose(*args):
        return run(base+list(args),env=env,label="isolated "+args[0],timeout=300)
    volume=project+"_lab_data"
    require(not compose("ps","-aq") and not run(["docker","volume","ls","-q","--filter","name="+volume],
            label="new volume"),"Expected fresh isolated project.")
    print("Disposable shadow project",project,flush=True)
    compose("up","-d","--wait","db")
    db=compose("ps","-q","db")
    mounted_volume(db,project,volume)
    success = False
    try:
        cluster,name=container_identity(db)
        require(name=="sm_shadow_lab" and set(inspect(db,"NetworkSettings.Networks"))=={project+"_default",project+"_shadow"},
                "Unexpected lab database.")
        env.update(POSTGRES_HOST="127.0.0.1",POSTGRES_PORT=port(db,5432),POSTGRES_DB=name,POSTGRES_USER="lab_owner",
                   POSTGRES_PASSWORD=env["LAB_OWNER_PASSWORD"],SHADOW_DB_HOST="127.0.0.1",SHADOW_TEST_CLUSTER=cluster,
                   SHADOW_SOURCE_COMMIT=run(["git","rev-parse","HEAD"],label="source revision"))
        env["SHADOW_DB_PORT"]=env["POSTGRES_PORT"]
        with psycopg.connect(host="127.0.0.1",port=env["POSTGRES_PORT"],dbname=name,user="lab_owner",
                             password=env["LAB_OWNER_PASSWORD"],connect_timeout=5,autocommit=True) as owner:
            require(owner.execute("SELECT system_identifier::text,current_database() FROM pg_control_system()").fetchone()
                    == (cluster,name) and not owner.execute("SELECT 1 FROM pg_tables WHERE schemaname='public'").fetchone(),
                    "Published port must reach the same fresh clone.")
            def migrate(*args):
                run([sys.executable,"-m","alembic",*args],env=env,label="isolated Alembic "+args[-1])
            migrate("upgrade","a02_incidents")
            migrate("-n","shadow","upgrade","head")
            migrate("-n","shadow","current","--check-heads")
            migrate("check")
            owner.execute(sql.SQL("CREATE ROLE sm_shadow_worker LOGIN PASSWORD {}").format(sql.Literal(env["SHADOW_DB_PASSWORD"])))
            owner.execute((ROOT/"shadow/grants.sql").read_text(encoding="utf-8"))
            # Tests print safe assertions on generated lab inputs. No production credentials are supplied.
            subprocess.run([sys.executable,"-m","pytest","-q","--tb=short","-p","no:cacheprovider",
                            "scripts/verify_shadow_postgres.py"],cwd=ROOT,env=env,check=True,timeout=120)
            fixture = owner.execute("INSERT INTO monitors(name,url,is_active) VALUES "
                                    "('deterministic history','http://fixture.invalid',false) RETURNING id").fetchone()[0]
            owner.execute("""INSERT INTO check_results(monitor_id,config_revision,source,is_up,status_code,
                response_time_ms,checked_at) SELECT %s,1,'automatic',i<=10,CASE WHEN i<=10 THEN 200 ELSE 503 END,
                12,timestamptz '2020-01-01 00:00Z'+i*interval '1 minute' FROM generate_series(1,15) i""",(fixture,))
            compose("build","api")
            compose("up","-d","--no-deps","api","prometheus","grafana")
            with httpx.Client(timeout=3,trust_env=False) as http:
                api="http://127.0.0.1:"+port(compose("ps","-q","api"),8000)
                prom="http://127.0.0.1:"+port(compose("ps","-q","prometheus"),9090)
                grafana="http://127.0.0.1:"+port(compose("ps","-q","grafana"),3000)
                wait_for(lambda:http.get(api+"/db-health").raise_for_status(),45,"lab API")
                target=http.post(api+"/monitors",json={"name":"owned real HTTP","url":"http://api:8000/health"}
                                 ).raise_for_status().json()["id"]
                require(owner.execute("SELECT id,url FROM monitors WHERE is_active").fetchall()==[
                    (target,"http://api:8000/health")],"Unexpected active lab target.")
                compose("up","-d","--no-deps","worker","ai-worker")
                def count():
                    return owner.execute("""SELECT count(*) FROM check_results WHERE monitor_id=%s AND
                        source='automatic' AND config_revision=1 AND status_code=200 AND check_url=%s""",
                        (target,"http://api:8000/health")).fetchone()[0]
                wait_for(count,35,"real automatic check")
                wait_for(lambda:owner.execute("""SELECT 1 FROM shadow.predictions WHERE monitor_id=%s AND
                    model_key='fixed:v1' AND status='insufficient_data' AND score IS NULL""",(target,)).fetchone(),
                    30,"real HTTP anchor warm-up")
                def query(expr):
                    return http.get(prom+"/api/v1/query",params={"query":expr}).raise_for_status().json()["data"]["result"]
                wait_for(lambda:any(float(r["value"][1])==1 for r in query('statusmonitor_ai_model_ready{job="statusmonitor-ai"}')),
                         50,"successful Prometheus scrape")
                require(query("statusmonitor_ai_backlog"),"Missing backlog sample.")
                def grafana_ready():
                    data=http.get(grafana+"/api/datasources/proxy/uid/prometheus/api/v1/query",
                                  auth=("admin",env["LAB_GRAFANA_PASSWORD"]),
                                  params={"query":"statusmonitor_ai_model_ready"}).raise_for_status().json()
                    return any(float(r["value"][1])==1 for r in data["data"]["result"])
                wait_for(grafana_ready,60,"Grafana provisioned source querying the AI scorer")
                def dashboard_ready():
                    response = http.get(grafana+"/api/dashboards/uid/statusmonitor-shadow",
                                        auth=("admin",env["LAB_GRAFANA_PASSWORD"]))
                    if response.is_success:
                        return response.json()["dashboard"]["panels"]
                panels=wait_for(dashboard_ready,70,"provisioned AI dashboard")
                require(len(panels)==10,"Missing AI panels.")
                for panel in panels:
                    for target_query in panel["targets"]:
                        query(target_query["expr"])  # Range rates may still be warming up; syntax must succeed.
                for expr in ("statusmonitor_ai_prediction_success_total","statusmonitor_ai_anomaly_predictions_total",
                             "statusmonitor_ai_inference_duration_seconds_count","statusmonitor_ai_skipped_predictions_total"):
                    wait_for(lambda:any(float(r["value"][1])>0 for r in query(expr)),35,"fixture "+expr)
                states=dict(owner.execute("""SELECT status,count(*) FROM shadow.predictions WHERE monitor_id=%s
                    AND model_key='fixed:v1' GROUP BY status""",(fixture,)).fetchall())
                require(states.get("normal",0)>0 and states.get("anomaly",0)>0,"Fixture scores missing.")
                print("PASS deterministic fixture persisted and scraped",states,flush=True)
                # A fresh process with a pinned forest sees its persisted stream and the new HTTP anchor.
                env.update(SHADOW_SCORER="forest",SHADOW_VERSION="v0.1.0",SHADOW_SHA256=(work/"pin.txt").read_text())
                artifact = folder/"v0.1.0.json"
                withheld = folder/"held-for-retry.json"
                artifact.rename(withheld)
                compose("up","-d","--no-deps","ai-worker")
                cid=compose("ps","-q","ai-worker")
                require(set(inspect(cid,"NetworkSettings.Networks"))=={project+"_shadow"}
                        and inspect(cid,"Config.User")=="appuser" and inspect(cid,"HostConfig.ReadonlyRootfs")
                        and inspect(cid,"HostConfig.CapDrop")==["ALL"] and
                        all(m["Destination"]=="/models" and not m["RW"] for m in inspect(cid,"Mounts")),
                        "Unexpected worker privilege or mount.")
                failed = wait_for(lambda:owner.execute("""SELECT anchor_id FROM shadow.predictions WHERE monitor_id=%s
                    AND scorer='forest' AND status='model_unavailable' AND score IS NULL AND anomaly IS NULL""",
                    (fixture,)).fetchone(),45,"missing artifact recorded")
                started = inspect(cid,"State.StartedAt")
                compose("restart","ai-worker")
                require(inspect(cid,"State.StartedAt")!=started,"Expected a fresh AI process.")
                withheld.rename(artifact)
                wait_for(lambda:owner.execute("""SELECT 1 FROM shadow.predictions WHERE anchor_id=%s AND model_key=%s
                    AND status IN ('normal','anomaly') AND last_retry_error='artifact_missing' AND attempts>=2""",
                    (failed[0],"forest:v0.1.0:"+env["SHADOW_SHA256"])).fetchone(),85,"same anchor recovered")
                wait_for(lambda:owner.execute("""SELECT 1 FROM shadow.predictions WHERE monitor_id=%s AND
                    scorer='forest' AND status='insufficient_data'""",(target,)).fetchone(),35,"forest restart")
                scrape = run(["docker","exec",cid,"python","-c","import urllib.request; "
                              "print(urllib.request.urlopen('http://127.0.0.1:8002/metrics',timeout=3).read().decode())"],
                             label="forest exporter")
                require("statusmonitor_ai_model_ready 1.0" in scrape,"Forest failed to load in the container.")
                compose("stop","ai-worker")
                before=count()
                wait_for(lambda:count()>before,80,"next 60-second monitoring cycle with AI stopped")
                require(http.get(api+"/db-health").status_code==200,"Monitoring API unhealthy.")
                print("PASS real worker HTTP 200, causal warm-up, Prometheus scrape, forest process restart,"
                      " next automatic check after AI stop. Real HTTP checks:",count(),flush=True)
                (work/"summary.json").write_text(json.dumps(dict(dataset="synthetic",fixed_fixture=states,
                    real_local_http=count(),scrape=True,dashboard=True,forest_retry=True)),encoding="utf-8")
                success = True
    finally:
        finish(compose, project, db, success)
        if success:
            run(["docker","image","rm",project+"-app:local"],label="release owned lab image tag")
            for fixture_file in (folder/"v0.1.0.json",folder/"v0.2.0.json",work/"pin.txt",work/"network.json"):
                fixture_file.chmod(0o600)
                fixture_file.unlink()
            folder.rmdir()
    print("PASS isolated acceptance; disposable project released. No model quality evaluation.",flush=True)


if __name__=="__main__":
    acceptance()
