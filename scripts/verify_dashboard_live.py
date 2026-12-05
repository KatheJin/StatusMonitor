"""Second phase of the disposable PostgreSQL dashboard rehearsal. Never run against an existing cluster."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
import json
import os
import secrets
import tempfile
import time
from unittest.mock import patch

import psycopg
from psycopg import sql
from dashboard.bridge import build
from dashboard.live import Live, refresh
from reporting.evidence import Scope
from reporting.host_history import append, open_writer
from reporting.signals import signal


def verify(port, admin):
    password = secrets.token_hex(18)
    owner = dict(host="127.0.0.1",hostaddr="127.0.0.1",port=port,user="lab_owner",password=admin,connect_timeout=2)
    # The caller obtained this unique port from the container it just created and owns.
    with psycopg.connect(**owner,dbname="postgres",autocommit=True) as db:
        db.execute("CREATE DATABASE statusmonitor TEMPLATE sm_shadow_lab")
    with psycopg.connect(**owner,dbname="statusmonitor") as db:
        db.execute("INSERT INTO public.monitors(id,name,url) VALUES (9,'private fixture','http://example.invalid')")
        db.execute("""INSERT INTO public.check_results(monitor_id,source,config_revision,is_up,status_code,response_time_ms,checked_at)
            SELECT 9,'automatic',1,i<>8,CASE WHEN i=8 THEN 503 ELSE 200 END,CASE WHEN i=7 THEN 650 ELSE 31 END,
                now()-interval '24 hours'+i*interval '1 minute' FROM generate_series(1,1439) i WHERE i NOT BETWEEN 3 AND 5""")
        db.execute("""INSERT INTO public.check_results(monitor_id,source,config_revision,is_up,checked_at)
            VALUES (9,'manual',1,true,now()),(9,'automatic',2,true,now()),(1,'automatic',1,true,now()),
            (9,'automatic',1,true,now()-interval '25 hours')""")
        ids=[r[0] for r in db.execute("SELECT id FROM check_results WHERE monitor_id=9 AND source='automatic' AND config_revision=1 ORDER BY id LIMIT 4")]
        db.execute("""INSERT INTO incidents(monitor_id,config_revision,state,trigger_check_ids,opened_at,closed_at)
            VALUES (9,1,'closed','[]',now()-interval '20 minutes',now()-interval '10 minutes'),
                   (1,1,'closed','[]',now()-interval '20 minutes',now()-interval '10 minutes')""")
        db.execute("UPDATE shadow.authorization SET monitor_id=9,first_id=%s,last_id=NULL",(ids[1],))
        db.execute("INSERT INTO shadow.progress(monitor_id,config_revision,feature_version,model_key) VALUES (9,1,'http-checks-v1','fixed:v1')")
        for key,status,score in zip(ids[:3],('normal','anomaly','normal'),(.3,2,.4),strict=True):
            db.execute("""INSERT INTO shadow.predictions(anchor_id,monitor_id,config_revision,feature_version,
                model_key,scorer,model_version,threshold,score,anomaly,status,inference_ms,evidence)
                VALUES (%s,9,1,'http-checks-v1','fixed:v1','fixed','v1',1,%s,%s,%s,.2,'{}')""",
                       (key,score,status=='anomaly',status))
        ddl=(Path(__file__).resolve().parents[1]/"dashboard"/"reader.sql").read_text("utf-8")
        cluster=db.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()[0]
        db.execute("SELECT set_config('statusmonitor.expected_cluster',%s,false)",(cluster,))
        db.commit()
        db.execute(ddl)
        db.execute(sql.SQL("ALTER ROLE sm_dashboard_live LOGIN PASSWORD {}").format(sql.Literal(password)))
    with psycopg.connect(host="127.0.0.1",port=port,dbname="statusmonitor",user="sm_dashboard_live",
                         password=password,autocommit=True) as reader:
        for query in ("SELECT check_url FROM public.check_results","SELECT * FROM shadow.predictions",
                      "UPDATE dashboard_read.monitor SET is_active=false","SELECT * FROM public.monitors"):
            try:
                reader.execute(query)
            except (psycopg.errors.InsufficientPrivilege,psycopg.errors.ReadOnlySqlTransaction):
                continue
            raise AssertionError("Reader escaped the projection.")
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,PGPASSWORD=password):
        root=Path(temp)
        archive=root/"source.db"
        now=datetime.now(timezone.utc)
        with closing(open_writer(archive)) as db:
            # 24 hours at a real 30-second fixture cadence. Batch setup writes outside measurements.
            for hour in range(24):
                group=[]
                for i in range(120):
                    at=now-timedelta(hours=24-hour)+timedelta(seconds=30*i+10)
                    group.extend(signal(metric,component,at,at,value,30) for metric,component,value in (
                        ("cpu","host",40),("available_memory","host",2**32),
                        ("disk_write","disk-total",3500),("write_latency","disk-total",3),
                        ("rx","nic-123456abcdef",2500),("tx","nic-123456abcdef",600)))
                append(db,group,at,30)
        # An accidentally over-granted projection must fail the reader's own preflight.
        with psycopg.connect(**owner,dbname="statusmonitor") as db:
            db.execute("GRANT UPDATE(is_active) ON dashboard_read.monitor TO sm_dashboard_live")
        try:
            build(root/"overprivileged.db",cluster,port)
        except ValueError:
            pass
        else:
            raise AssertionError("Writable reader accepted.")
        with psycopg.connect(**owner,dbname="statusmonitor") as db:
            db.execute("REVOKE UPDATE(is_active) ON dashboard_read.monitor FROM sm_dashboard_live")
        try:
            build(root/"wrong.db",str(int(cluster)+1),port)
        except ValueError:
            pass
        else:
            raise AssertionError("Wrong cluster accepted.")
        def publish(path):
            build(path,cluster,port,archive)
        def measures(conn):
            values=[]
            for _ in range(12):
                t=time.perf_counter()
                with conn.transaction():
                    conn.execute("INSERT INTO check_results(monitor_id,source,config_revision,is_up) VALUES (1,'automatic',1,true)")
                values.append(1000*(time.perf_counter()-t))
            return values
        with psycopg.connect(**owner,dbname="statusmonitor",autocommit=True) as core, ThreadPoolExecutor(1) as pool:
            baseline=measures(core)
            t=time.perf_counter()
            job=pool.submit(refresh,root,publish)
            concurrent=measures(core)
            assert job.result()=="published"
            elapsed=(time.perf_counter()-t)*1000
        ws=Live(root).current()
        scope=Scope(9,1,ws.snapshot.start,ws.snapshot.end)
        started=time.perf_counter()
        s=ws.overview(scope)
        cold_ms=1000*(time.perf_counter()-started)
        started=time.perf_counter()
        ws.overview(scope)
        warm_ms=1000*(time.perf_counter()-started)
        assert s["checks"]["automatic"]==1436 and s["checks"]["down"]==1 and s["latency"]["slow_successes"]==1
        assert s["sampling"]["gaps_over_120s"]>=1 and s["shadow"]["scored"]==2
        assert s["series"][0]["score"] is None and s["series"][-1]["prediction"] is None
        assert 1439<=len(s["host"]["host/cpu"]["points"])<=1441 and len(s["host"])==6
        assert s["incidents"]["overlapping"]==1
        assert b"example.invalid" not in ws.snapshot.path.read_bytes()
        print(json.dumps(dict(fixture_checks=1436,scored=2,host_source_rows=17280,bytes=ws.snapshot.path.stat().st_size,
            summary_cold_ms=round(cold_ms,2),summary_cached_ms=round(warm_ms,2),
            refresh_and_12_writes_ms=round(elapsed,2),baseline_commit_p50_ms=round(median(baseline),2),
            concurrent_commit_p50_ms=round(median(concurrent),2),baseline_max_ms=round(max(baseline),2),
            concurrent_max_ms=round(max(concurrent),2))))
        # Only this disposable database and synthetic HTTP history participate.
        import asyncio
        from dashboard.diagnostic_evidence import MODEL, Selection, prepare
        from dashboard.diagnostic_journal import Journal
        from dashboard.invoker import invoke
        from scripts.dashboard_live_fixture import mock_responses
        live=Live(root)
        event=next(e for e in ws.collect(scope)[0]["correlation"]["timeline"] if e["kind"]=="http_error")
        choice=Selection(9,1,scope.start.isoformat(),scope.end.isoformat(),ws.snapshot.as_of.isoformat(),event["anchor"])
        preview=prepare(live,choice,MODEL).preview
        journal=Journal(root/"diagnostic-journal",create=True)
        assert preview["max_requests"]==1 and "example.invalid" not in preview["body_utf8"]
        key=journal.approve(preview)["ticket"]
        assert asyncio.run(invoke(live,journal,key,MODEL,transport=mock_responses()))=="simulated"
        result=journal.get(key)["result"]
        assert result["requests"]==0 and result["diagnosis"]["differential"]["rows"]
        print("PostgreSQL-backed 503: exact production projection, approval, MockTransport and saved report verified.")
