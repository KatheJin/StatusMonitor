"""Publish an operator-approved, read-only Monitor 9 snapshot. No service installation."""
import argparse
from contextlib import closing
from datetime import timezone
import math
from pathlib import Path
import re
import sqlite3
import time

import psycopg
from psycopg.rows import dict_row

from dashboard.data import MAX_ROWS, create
from dashboard.live import PERIOD, WINDOW, copy_host, refresh
from reporting.host_history import stamp

ROLE = "sm_dashboard_live"
IDENTITY = """SELECT current_database() AS database, current_user AS role,
    r.rolcanlogin AND r.rolconnlimit=1 AND NOT
    (r.rolsuper OR r.rolreplication OR r.rolbypassrls OR r.rolcreatedb OR r.rolcreaterole)
    AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
    AND NOT EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname IN ('public','shadow') AND c.relkind IN ('r','v','p','m') AND
             (has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES') OR
              has_table_privilege(current_user,c.oid,'DELETE,TRUNCATE,TRIGGER')))
    AND NOT EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='dashboard_read' AND c.relkind IN ('r','v','p','m') AND
             (has_any_column_privilege(current_user,c.oid,'INSERT,UPDATE') OR
              has_table_privilege(current_user,c.oid,'DELETE,TRUNCATE,TRIGGER')))
    AND NOT EXISTS (SELECT FROM pg_namespace n WHERE n.nspname IN ('public','shadow','dashboard_read')
                    AND has_schema_privilege(current_user,n.oid,'CREATE'))
    AND NOT has_database_privilege(current_user,current_database(),'CREATE') AS restricted
    FROM pg_roles r WHERE rolname=current_user"""


def build(path, cluster, port, host=None):
    if not re.fullmatch(r"[1-9][0-9]{0,19}",cluster) or not 1<=port<=65535:
        raise ValueError("Invalid identity.")
    with psycopg.connect(host="127.0.0.1",hostaddr="127.0.0.1",port=port,
                         dbname="statusmonitor",user=ROLE,connect_timeout=3,
                         application_name="statusmonitor_dashboard_export",autocommit=True,row_factory=dict_row,
                         options="-c default_transaction_read_only=on -c statement_timeout=4000 "
                                 "-c lock_timeout=500 -c idle_in_transaction_session_timeout=6000 -c timezone=UTC") as db:
        db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL search_path TO pg_catalog")
        if db.execute(IDENTITY).fetchone() != dict(database="statusmonitor",role=ROLE,restricted=True):
            raise ValueError("Reader identity rejected.")
        if db.execute("SELECT * FROM dashboard_read.identity").fetchall() != [
            dict(cluster_id=cluster,core="a02_incidents",shadow="s02_scope")]:
            raise ValueError("Unexpected physical database.")
        at = db.execute("SELECT transaction_timestamp() AS t").fetchone()["t"].astimezone(timezone.utc)
        monitor, = db.execute("SELECT id, config_revision,is_active FROM dashboard_read.monitor").fetchall()
        if (monitor["id"],monitor["config_revision"]) != (9,1):
            raise ValueError("Scope changed.")
        auth = db.execute("SELECT first_id,last_id FROM dashboard_read.authorization").fetchone()
        checks = db.execute("SELECT * FROM dashboard_read.checks ORDER BY checked_at,id LIMIT %s",(MAX_ROWS+1,)).fetchall()
        incidents = db.execute("SELECT * FROM dashboard_read.incidents ORDER BY opened_at,id LIMIT 501").fetchall()
        if len(checks)>MAX_ROWS or len(incidents)>500:
            raise ValueError("Export exceeds bounds.")
        db.execute("ROLLBACK")
    start = at-WINDOW
    def valid(v):
        return v if v is not None and math.isfinite(v) and v>=0 else None
    with closing(create(path,"production",start,at)) as out:
        out.execute("INSERT INTO monitors VALUES (9,'Monitor 9',1,?)",(int(monitor["is_active"]),))
        out.execute("INSERT INTO scopes VALUES (9,1,?,?)",
                    (auth["first_id"],auth["last_id"]) if auth else (None,None))
        for row in checks:
            if not start<=row["checked_at"]<at:
                raise ValueError("Invalid check time.")
            eligible = auth and row["id"] >= auth["first_id"] and (
                auth["last_id"] is None or row["id"] <= auth["last_id"])
            status = row["prediction"]
            scored = status in {"normal","anomaly"}
            if (status not in {None,"normal","anomaly","invalid_input","insufficient_data","temporary_failure","model_unavailable"}
                    or status is not None and not eligible
                    or row["error_category"] not in {None,"connection","timeout","other"}
                    or scored and (valid(row["score"]) is None or valid(row["threshold"]) is None
                                   or (row["score"]>=row["threshold"])!=(status=="anomaly"))):
                raise ValueError("Unexpected prediction or observation.")
            out.execute("INSERT INTO checks VALUES (?,9,1,?,?,?,?,?,?,?,?)",
                        (row["id"],stamp(row["checked_at"]),int(row["is_up"]),row["status_code"],
                         valid(row["response_time_ms"]),row["error_category"],row["prediction"],
                         valid(row["score"]) if scored else None,valid(row["threshold"]) if eligible else None))
        out.executemany("INSERT INTO incidents VALUES (?,9,1,?,?)",
                        ((i["id"],stamp(i["opened_at"]),stamp(i["closed_at"]) if i["closed_at"] else None)
                         for i in incidents))
        copy_host(host,out,start,at)
        out.commit()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory",type=Path,required=True)
    p.add_argument("--cluster",required=True)
    p.add_argument("--port",type=int,required=True)
    p.add_argument("--host-archive",type=Path)
    p.add_argument("--watch",action="store_true")
    args = p.parse_args()
    while True:
        try:
            result = refresh(args.directory,lambda file: build(file,args.cluster,args.port,args.host_archive))
            print(result,flush=True)
            if not args.watch and result=="rate_limited":
                return 3
        except (ValueError, OSError, RuntimeError, sqlite3.Error, psycopg.Error, KeyError, TypeError, OverflowError):
            print("Refresh unsuccessful. Check physical identity, grants, sources and private destination.",flush=True)
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(PERIOD)


if __name__=="__main__":
    raise SystemExit(main())
