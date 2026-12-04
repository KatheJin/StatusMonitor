"""Export one authorized lab scope from a read-only PostgreSQL transaction. No production connection mode."""
import argparse
from contextlib import closing, nullcontext
from datetime import timedelta
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from psycopg.rows import dict_row
from dashboard.data import MAX_ROWS, create
from reporting.evidence import Scope, collect
from reporting.host_history import ROOT, stamp
from reporting.signals import moment


def export_lab(scope, output, port, database):
    if database not in {"sm_dashboard_lab","sm_shadow_lab"} or not 1<=port<=65535:
        raise ValueError("Unsupported lab")
    if output.resolve().is_relative_to(ROOT) or scope.end-scope.start>timedelta(days=7):
        raise ValueError("Use a new private destination and a bounded scope")
    with psycopg.connect(host="127.0.0.1",hostaddr="127.0.0.1",port=port,dbname=database,user="sm_dashboard_reader",
                         connect_timeout=3,autocommit=True,row_factory=dict_row,
                         options="-c default_transaction_read_only=on -c statement_timeout=5000 -c lock_timeout=1000 -c timezone=UTC") as db:
        db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL search_path TO pg_catalog,public")
        identity=db.execute("""SELECT current_database() AS db,current_user AS role,
            NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls OR rolreplication)
            AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
            AND NOT EXISTS (SELECT FROM pg_class t JOIN pg_namespace n ON n.oid=t.relnamespace
                WHERE n.nspname IN ('public','shadow') AND t.relkind IN ('r','p','v')
                AND (has_table_privilege(current_user,t.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
                 OR has_any_column_privilege(current_user,t.oid,'INSERT,UPDATE'))) AS restricted
            FROM pg_roles r WHERE rolname=current_user""").fetchone()
        if identity != dict(db=database,role="sm_dashboard_reader",restricted=True):
            raise ValueError("Reader boundary rejected")
        monitor=db.execute("SELECT config_revision,is_active FROM public.monitors WHERE id=%s",(scope.monitor,)).fetchone()
        if not monitor:
            raise ValueError("Unknown monitor")
        e, rows=collect(scope, lambda:nullcontext(db), include_samples=True)
        if len(rows)>MAX_ROWS or e["incidents"]["overlapping"]>20:
            raise ValueError("Shorten the export interval")
        db.execute("ROLLBACK")
    with TemporaryDirectory(dir=output.resolve().parent) as temp:
        tmp=Path(temp)/"staging.db"
        with closing(create(tmp,"lab",scope.start,scope.end,as_of=moment(e["scope"]["snapshot_at"]),
                            shadow_present=e["shadow_schema_present"])) as out:
            out.execute("INSERT INTO monitors VALUES (?,?,?,?)",(scope.monitor,f"Monitor {scope.monitor}",monitor["config_revision"],int(monitor["is_active"])))
            auth=e["shadow"]["authorization"] or {}
            out.execute("INSERT INTO scopes VALUES (?,?,?,?)",(scope.monitor,scope.revision,auth.get("first_id"),auth.get("last_id")))
            def finite(v):
                return v if v is not None and math.isfinite(v) and v >= 0 else None
            for r in rows:
                eligible = bool(auth and r["id"] >= auth["first_id"] and
                                (auth["last_id"] is None or r["id"] <= auth["last_id"]))
                prediction = r["prediction"] if eligible else None
                score = finite(r["score"]) if prediction in {"normal","anomaly"} else None
                out.execute("INSERT INTO checks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (r["id"],scope.monitor,scope.revision,stamp(r["checked_at"]),int(r["is_up"]),r["status_code"],
                             finite(r["response_time_ms"]),r["error_category"],prediction,score,finite(r["threshold"]) if eligible else None))
            for i in e["incidents"]["first_20"]:
                ended=i["closed_in_or_before_period_end"]
                out.execute("INSERT INTO incidents VALUES (?,?,?,?,?)",(i["id"],scope.monitor,scope.revision,
                            stamp(moment(i["opened"])),stamp(moment(ended)) if ended else None))
            out.commit()
        os.link(tmp,output)  # Atomic publication that refuses an existing destination.


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",choices=["sm_dashboard_lab","sm_shadow_lab"],default="sm_dashboard_lab")
    p.add_argument("--port",type=int,required=True)
    p.add_argument("--monitor",type=int,required=True)
    p.add_argument("--revision",type=int,required=True)
    p.add_argument("--start",required=True)
    p.add_argument("--end",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    try:
        export_lab(Scope(a.monitor,a.revision,moment(a.start),moment(a.end)),a.output,a.port,a.database)
    except (ValueError, OSError, psycopg.Error) as exc:
        p.exit(2,"Lab export incomplete. Verify scope, grants and a new private destination.\n")
