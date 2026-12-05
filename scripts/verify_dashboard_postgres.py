"""Rehearse the dashboard bridge on a new RAM-backed PostgreSQL container."""
from datetime import datetime, timezone, timedelta
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from dashboard.data import Snapshot
from dashboard.export import export_lab
from dashboard.service import Workspace
from reporting.evidence import Scope


def main():
    name = "sm-dashboard-accept-" + uuid4().hex[:12]
    admin, reader = secrets.token_hex(18), secrets.token_hex(18)
    database = "sm_shadow_lab"  # The independent shadow migration verifies this physical lab identity.
    env = {**os.environ, "POSTGRES_DB":database,"POSTGRES_USER":"lab_owner","SHADOW_MODE":"lab",
           "POSTGRES_PASSWORD":admin,"POSTGRES_HOST":"127.0.0.1"}
    container = subprocess.check_output(["docker","run","-d","--rm","--name",name,"--network","bridge",
        "--cpus","1","--memory","256m","--tmpfs","/var/lib/postgresql/data:rw,size=144m",
        "-p","127.0.0.1::5432","-e","POSTGRES_DB","-e","POSTGRES_USER","-e","POSTGRES_PASSWORD","postgres:16"],
        env=env,text=True,timeout=90).strip()
    try:
        binding=subprocess.check_output(["docker","port",container,"5432/tcp"],text=True,timeout=5).strip()
        host, num=binding.split(":")
        if host!="127.0.0.1":
            raise RuntimeError("Unexpected network binding")
        port=int(num)
        env["POSTGRES_PORT"]=str(port)
        for _ in range(40):
            try:
                with psycopg.connect(host=host,port=port,dbname=database,user="lab_owner",password=admin,connect_timeout=2):
                    break
            except psycopg.OperationalError:
                time.sleep(.5)
        subprocess.run([sys.executable,"-m","alembic","upgrade","a02_incidents"],env=env,check=True,timeout=60)
        with psycopg.connect(host=host,port=port,dbname=database,user="lab_owner",password=admin) as db:
            db.execute("INSERT INTO monitors(name,url) VALUES ('private-lab-label','http://fixture.invalid')")
            db.execute("""INSERT INTO check_results(monitor_id,source,config_revision,is_up,status_code,response_time_ms,checked_at)
                SELECT 1,'automatic',1,i<>8,CASE WHEN i=8 THEN 503 ELSE 200 END,CASE WHEN i=7 THEN 700 ELSE 42 END,
                timestamptz '2026-01-01 00:00Z' + i * interval '1 minute' FROM generate_series(0,14) i WHERE i NOT IN (3,4,5)""")
            db.execute(sql.SQL("CREATE ROLE sm_dashboard_reader LOGIN PASSWORD {}").format(sql.Literal(reader)))
            db.execute("GRANT SELECT ON alembic_version TO sm_dashboard_reader")
            db.execute("GRANT SELECT (id,config_revision,is_active) ON monitors TO sm_dashboard_reader")
            db.execute("GRANT SELECT (id,monitor_id,source,config_revision,is_up,status_code,response_time_ms,checked_at,error) ON check_results TO sm_dashboard_reader")
            db.execute("GRANT SELECT (id,monitor_id,config_revision,opened_at,closed_at) ON incidents TO sm_dashboard_reader")
        start=datetime(2026,1,1,tzinfo=timezone.utc)
        scope=Scope(1,1,start,start+timedelta(minutes=15))
        with TemporaryDirectory() as temp, patch.dict(os.environ,PGPASSWORD=reader):
            archive=Path(temp)/"lab.db"
            export_lab(scope,archive,port,database)
            ws=Workspace(Snapshot(archive))
            s=ws.overview(scope)
            assert s["checks"]["automatic"]==12 and s["checks"]["down"]==1
            assert s["latency"]["slow_successes"]==1 and s["sampling"]["gaps_over_120s"]==1
            assert s["shadow"]["coverage"] is None and ws.snapshot.monitors[0]["name"]=="Monitor 1"
            assert b"fixture.invalid" not in archive.read_bytes() and b"private-lab-label" not in archive.read_bytes()
            subprocess.run([sys.executable,"-m","alembic","-n","shadow","upgrade","s02_scope"],
                           env=env,check=True,timeout=60)
            with psycopg.connect(host=host,port=port,dbname=database,user="lab_owner",password=admin) as db:
                db.execute("INSERT INTO shadow.authorization(monitor_id,config_revision,first_id,last_id) VALUES (1,1,2,8)")
                db.execute("INSERT INTO shadow.progress(monitor_id,config_revision,feature_version,model_key) VALUES (1,1,'http-checks-v1','fixed:v1')")
                # Include an older prediction outside the current authorization to exercise redaction.
                db.execute("""INSERT INTO shadow.predictions(anchor_id,monitor_id,config_revision,feature_version,
                    model_key,scorer,model_version,threshold,score,anomaly,status,inference_ms,evidence)
                    SELECT i,1,1,'http-checks-v1','fixed:v1','fixed','v1',1,i/2.0,i>=2,
                        CASE WHEN i>=2 THEN 'anomaly' ELSE 'normal' END,0.1,'{}'::jsonb FROM generate_series(1,3) i""")
                db.execute("GRANT USAGE ON SCHEMA shadow TO sm_dashboard_reader")
                db.execute("GRANT SELECT ON shadow.alembic_version,shadow.authorization TO sm_dashboard_reader")
                db.execute("GRANT SELECT (anchor_id,monitor_id,config_revision,feature_version,model_key,score,threshold,status) ON shadow.predictions TO sm_dashboard_reader")
                db.execute("CREATE POLICY dashboard_fixture ON shadow.predictions FOR SELECT TO sm_dashboard_reader USING (true)")
            second = Path(temp)/"shadow.db"
            export_lab(scope,second,port,database)
            s = Workspace(Snapshot(second)).overview(scope)
            assert s["shadow"]["scored"]==2 and s["shadow"]["eligible"]==7
            assert s["series"][0]["prediction"] is s["series"][0]["score"] is s["series"][0]["threshold"] is None
            assert s["series"][1]["score"]==1 and s["series"][1]["threshold"]==1
        print("PostgreSQL 16 bridge verified before and after isolated shadow migration. "
              "12 automatic checks, 1 DOWN, 1 slow success, 1 gap. With authorization: 2/7 scored, prior score hidden.")
        from scripts.verify_dashboard_live import verify
        verify(port,admin)
    finally:
        subprocess.run(["docker","stop","--time","3",container],check=True,timeout=20,stdout=subprocess.DEVNULL)


if __name__=="__main__":
    main()
