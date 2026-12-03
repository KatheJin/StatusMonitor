"""PostgreSQL-only shadow storage. No monitoring writer or model calls in transactions."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ml.features import Check, FEATURE_VERSION
from ml.window import LOOKBACK
from shadow.deployment import password, settings


def connect():
    target = settings()
    return psycopg.connect(host=os.environ["SHADOW_DB_HOST"], port=os.getenv("SHADOW_DB_PORT", "5432"),
                           dbname=target.database, user=target.role, password=password(target),
                           application_name="statusmonitor_shadow", row_factory=dict_row, autocommit=True,
                           connect_timeout=4, options="-c statement_timeout=5000 -c lock_timeout=1500 -c timezone=UTC")


def verify_boundary(conn):
    target = settings()
    row = conn.execute("""SELECT current_database() AS db,current_user AS role,
        (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls) AS privileged,
        EXISTS (SELECT 1 FROM pg_auth_members WHERE member=r.oid) AS memberships,
        EXISTS (SELECT 1 FROM pg_class t WHERE relnamespace='public'::regnamespace AND relkind IN ('r','p') AND
            (has_table_privilege(current_user,t.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
             OR has_any_column_privilege(current_user,t.oid,'INSERT,UPDATE,REFERENCES'))) AS writes,
        has_schema_privilege(current_user,'public','CREATE') AS ddl,
        (SELECT version_num FROM shadow.alembic_version) AS schema
        FROM pg_roles r WHERE rolname=current_user""").fetchone()
    if row != dict(db=target.database, role=target.role, privileged=False, memberships=False,
                   writes=False, ddl=False, schema="s02_scope"):
        raise RuntimeError("Shadow database boundary rejected.")
    if target.production:
        safe = conn.execute("""SELECT shadow.cluster_id() AS cluster,
            (SELECT rolconnlimit=1 FROM pg_roles WHERE rolname=current_user)
            AND NOT has_database_privilege(current_user,current_database(),'CREATE')
            AND NOT has_schema_privilege(current_user,'shadow','CREATE')
            AND NOT EXISTS (SELECT FROM pg_class t WHERE relnamespace='shadow'::regnamespace
                 AND relkind IN ('r','p','v') AND relname NOT IN ('progress','predictions')
                 AND (has_table_privilege(current_user,t.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
                      OR has_any_column_privilege(current_user,t.oid,'INSERT,UPDATE,REFERENCES')))
            AND NOT EXISTS (SELECT FROM pg_class t WHERE relnamespace='public'::regnamespace
                 AND relkind IN ('r','p','v','m','f') AND has_any_column_privilege(current_user,t.oid,'SELECT'))
            AND (SELECT bool_and(row_security_active(oid)
                 AND NOT has_table_privilege(current_user,oid,'DELETE,TRUNCATE,TRIGGER'))
                 FROM pg_class WHERE oid IN ('shadow.progress'::regclass,'shadow.predictions'::regclass)) AS ok
            """).fetchone()
        scopes = conn.execute("SELECT monitor_id,config_revision,first_id,last_id FROM shadow.authorization").fetchall()
        if safe != dict(cluster=target.cluster, ok=True) or [tuple(s.values()) for s in scopes] != [target.scope]:
            raise RuntimeError("Shadow cluster, scope or role permissions rejected.")


def input_relation(conn):
    # Fixed relations only. The production login has no SELECT on the underlying tables.
    if conn.info.dbname == "statusmonitor":
        return "shadow.inputs"
    if conn.info.dbname == "sm_shadow_lab":
        return "public.check_results"
    raise RuntimeError("Unrecognized shadow database.")


@dataclass(frozen=True)
class Stream:
    monitor_id: int
    revision: int
    last_id: int
    failures: int

    def key(self, model):
        return self.monitor_id, self.revision, FEATURE_VERSION, model.key


PENDING = """FROM {inputs} c LEFT JOIN shadow.progress p ON
    (p.monitor_id,p.config_revision,p.feature_version,p.model_key)=(c.monitor_id,c.config_revision,%s,%s)
    WHERE c.source='automatic' AND c.config_revision>0 AND c.id>coalesce(p.last_check_id,0)"""


def backlog(conn, model):
    return conn.execute("""SELECT count(*) AS backlog, coalesce(greatest(0,extract(epoch FROM
        now()-min(c.checked_at) FILTER (WHERE isfinite(c.checked_at)))),0)::float8 AS lag """ +
                        PENDING.format(inputs=input_relation(conn)), (FEATURE_VERSION, model.key)).fetchone()


def pending(conn, model, limit):
    rows = conn.execute("""SELECT c.monitor_id,c.config_revision AS revision,coalesce(p.last_check_id,0) AS last_id,
        coalesce(p.failures,0) AS failures """ + PENDING.format(inputs=input_relation(conn)) + """ AND (p.retry_at IS NULL OR p.retry_at<=now())
        GROUP BY c.monitor_id,c.config_revision,p.last_check_id,p.failures
        ORDER BY min(c.id) LIMIT %s""", (FEATURE_VERSION, model.key, limit))
    return [Stream(**r) for r in rows]


# Numeric microseconds avoid datetime decoder exceptions on PostgreSQL infinity.
# The supported UTC calendar matches Python's date range. Raw errors and URLs never leave the DB.
PROJECTION = """c.id,c.monitor_id,c.config_revision,c.source,c.is_up,c.status_code,c.response_time_ms,
    CASE WHEN c.error='timeout' THEN 'timeout' END AS error_category,
    CASE WHEN c.checked_at>='0001-01-01 UTC' AND c.checked_at<'10000-01-01 UTC'
         THEN (extract(epoch FROM c.checked_at)*1000000)::bigint END AS us"""


def read_window(conn, stream, limit):
    inputs = input_relation(conn)
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        row = conn.execute("SELECT "+PROJECTION+f""" FROM {inputs} c WHERE
            c.monitor_id=%s AND c.config_revision=%s AND c.source='automatic' AND c.id>%s
            ORDER BY c.id LIMIT 1""", (stream.monitor_id, stream.revision, stream.last_id)).fetchone()
        if row is None:
            return None
        anchor = Check(**row)
        if anchor.us is None:
            return anchor, []
        # The anchor is already in this snapshot, including its exact integer UTC microseconds.
        # Supplying its bounds directly avoids joining the protected input view to itself.
        at = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=anchor.us)
        rows = conn.execute("SELECT "+PROJECTION+f""" FROM {inputs} c
            WHERE c.monitor_id=%s AND c.config_revision=%s AND c.source='automatic' AND c.id<=%s
            AND c.checked_at<=%s AND c.checked_at>%s::timestamptz-%s*interval '1 microsecond'
            ORDER BY c.id LIMIT %s""", (anchor.monitor_id,anchor.config_revision,anchor.id,at,at,LOOKBACK,limit+1)
            ).fetchall()
        return anchor, [Check(**r) for r in rows]


KEY = "(monitor_id, config_revision, feature_version, model_key)"


def persist(conn, stream, model, anchor, outcome, proof):
    """Short compare-and-set transaction. A stale or concurrent attempt cannot rewind a stream."""
    key = stream.key(model)
    if (anchor.monitor_id, anchor.config_revision, anchor.source) != (stream.monitor_id, stream.revision, "automatic") or anchor.id <= stream.last_id:
        raise ValueError("Anchor does not belong to this pending stream.")
    delay = min(60, 2**min(stream.failures, 6))
    with conn.transaction():
        conn.execute("INSERT INTO shadow.progress "+KEY+" VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING", key)
        next_id = stream.last_id if outcome.retry else anchor.id
        updated = conn.execute("""UPDATE shadow.progress SET last_check_id=%s,failures=%s,
            retry_at=CASE WHEN %s THEN now()+%s*interval '1 second' END,updated_at=now() WHERE """+
            KEY+"=(%s,%s,%s,%s) AND last_check_id=%s AND failures=%s RETURNING 1",
            (next_id, stream.failures+1 if outcome.retry else 0, outcome.retry, delay, *key,
             stream.last_id, stream.failures)).fetchone()
        if updated is None:
            return False
        conn.execute("""INSERT INTO shadow.predictions AS pred
            (monitor_id,config_revision,feature_version,model_key,anchor_id,scorer,model_version,threshold,score,
             anomaly,status,inference_ms,error_category,evidence,last_retry_error,last_retry_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now() END)
            ON CONFLICT (anchor_id,feature_version,model_key) DO UPDATE SET
             threshold=excluded.threshold,score=excluded.score,anomaly=excluded.anomaly,status=excluded.status,
             inference_ms=excluded.inference_ms,error_category=excluded.error_category,evidence=excluded.evidence,
             last_retry_error=coalesce(excluded.last_retry_error,pred.last_retry_error),
             last_retry_at=coalesce(excluded.last_retry_at,pred.last_retry_at),
             predicted_at=now(),attempts=pred.attempts+1""",
             (*key, anchor.id, model.name, model.version, model.threshold, outcome.score, outcome.anomaly,
              outcome.status, outcome.latency_ms, outcome.category, Jsonb(proof),
              outcome.category if outcome.retry else None, outcome.retry))
    return True
