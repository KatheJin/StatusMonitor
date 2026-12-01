"""Read-only PostgreSQL snapshot and bounded profile queries."""
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

OLD = "386bf61684e4"
CURRENT = "a02_incidents"


class SchemaError(ValueError):
    pass


def known_revision(versions):
    if not versions:
        raise SchemaError("Missing Alembic revision.")
    if len(versions) != 1:
        raise SchemaError("Multiple Alembic revisions.")
    if versions[0] not in (OLD, CURRENT):
        raise SchemaError("Unrecognized Alembic revision.")
    return versions[0]


def validate_schema(version, columns):
    required = {"monitors": {"id": "int4", "name": "varchar", "url": "text",
                             "is_active": "bool", "created_at": "timestamptz"},
                "check_results": {"id": "int4", "monitor_id": "int4", "checked_at": "timestamptz",
                                  "is_up": "bool", "status_code": "int4", "error": "text",
                                  "response_time_ms": "float8"}}
    provenance = {"monitors": {"config_revision": "int4"},
                  "check_results": {"source": "varchar", "config_revision": "int4", "check_url": "text"}}
    for table, base in required.items():
        actual = columns.get(table, {})
        needed = base | provenance[table] if version == CURRENT else base
        for name, expected_type in needed.items():
            if name not in actual:
                raise SchemaError(f"Missing required column {table}.{name}.")
            if actual[name] != expected_type:
                raise SchemaError(f"Incompatible type for {table}.{name}. Expected {expected_type}.")
        if version == OLD and actual.keys() & provenance[table].keys():
            raise SchemaError(f"{table} has newer provenance columns despite its old revision.")


@contextmanager
def snapshot():
    from app.config import settings

    with psycopg.connect(host=settings.postgres_host, port=settings.postgres_port,
                         user=settings.postgres_user, password=settings.postgres_password,
                         dbname=settings.postgres_db, connect_timeout=4, autocommit=True,
                         application_name="statusmonitor_data_readiness", row_factory=dict_row,
                         options="-c default_transaction_read_only=on -c statement_timeout=10000 "
                                 "-c lock_timeout=1500 -c timezone=UTC") as db:
        db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        try:
            db.execute("SET LOCAL search_path TO pg_catalog, public")
            yield db
        finally:
            db.execute("ROLLBACK")


def metadata(db):
    return db.execute("""SELECT now() AS as_of_utc, current_setting('transaction_read_only') AS read_only,
        current_setting('transaction_isolation') AS isolation, current_setting('statement_timeout') AS statement_timeout"""
                      ).fetchone()


def schema(db):
    columns = {}
    for row in db.execute("""SELECT table_name, column_name,
            CASE WHEN udt_schema='pg_catalog' AND domain_name IS NULL THEN udt_name END AS pg_type
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name IN ('alembic_version','check_results','monitors')"""):
        columns.setdefault(row["table_name"], {})[row["column_name"]] = row["pg_type"]
    version_table = columns.get("alembic_version", {})
    if "version_num" not in version_table:
        raise SchemaError("Missing public.alembic_version.version_num.")
    if version_table["version_num"] != "varchar":
        raise SchemaError("Incompatible type for alembic_version.version_num. Expected varchar.")
    versions = [r["version_num"] for r in db.execute("""
        SELECT CASE WHEN version_num IN (%s,%s) THEN version_num END AS version_num
        FROM public.alembic_version LIMIT 2""", (OLD, CURRENT))]
    return versions, columns


def stream(db, query):
    # A named cursor fetches bounded batches. The caller consumes each stream before opening another.
    with db.cursor(name="readiness_rows") as cursor:
        cursor.itersize = 1024
        cursor.execute(query)
        yield from cursor


class Queries:
    # Normalize timestamps once; integer microseconds preserve ties and open window boundaries.
    timestamp = "CAST(EXTRACT(EPOCH FROM checked_at) * 1000000 AS bigint)"
    infinity = "CAST('Infinity' AS double precision)"

    def __init__(self, version):
        self.current = version == CURRENT

    def checks(self):
        extra = ""
        if self.current:
            extra = """, CASE WHEN source IN ('automatic','manual','legacy') THEN source
                WHEN source IS NULL THEN NULL ELSE 'other' END AS source,
                config_revision, (check_url IS NULL) AS missing_url"""
        return f"""SELECT id, monitor_id, {self.timestamp} AS us, is_up, status_code, response_time_ms,
            CASE WHEN error IS NULL THEN NULL WHEN error='' THEN 'empty'
                 WHEN error IN ('timeout','ConnectError','ReadError','WriteError','RemoteProtocolError',
                                'ProxyError','NetworkError','PoolTimeout') THEN error ELSE 'other' END AS error_category
            {extra} FROM public.check_results ORDER BY monitor_id, checked_at, id"""

    def series(self):
        raw = f"""SELECT 'raw' AS scope, monitor_id, CAST(NULL AS integer) AS revision,
            id, {self.timestamp} AS us FROM public.check_results"""
        if not self.current:
            return raw
        by_revision = f"""SELECT 'revision' AS scope, monitor_id, config_revision AS revision,
            id, {self.timestamp} AS us FROM public.check_results WHERE config_revision > 0"""
        # The two revision series share their grouping but have different source eligibility.
        automatic = f"""SELECT 'automatic' AS scope, monitor_id, config_revision AS revision,
            id, {self.timestamp} AS us FROM public.check_results
            WHERE config_revision > 0 AND source='automatic'"""
        return " UNION ALL ".join((raw, by_revision, automatic))

    def intervals(self):
        return f"""WITH series AS ({self.series()}), adjacent AS (
            SELECT scope,monitor_id,revision,us,
                lag(us) OVER (PARTITION BY scope,monitor_id,revision ORDER BY us,id) AS prev_us
            FROM series WHERE us IS NOT NULL)
            SELECT scope,monitor_id,revision,(us-prev_us)/1000000.0 AS value
            FROM adjacent WHERE prev_us IS NOT NULL"""

    def latency(self):
        # PostgreSQL sorts NaN above finite values. Strict upper bound excludes NaN and +Infinity.
        return f"""SELECT is_up,response_time_ms AS value FROM public.check_results
            WHERE response_time_ms >= 0 AND response_time_ms < {self.infinity}"""


def distribution_query(values, keys):
    """Return only min/max and interpolation endpoints per group; sort happens in the database."""
    groups = ", ".join(keys)
    ranks = ["0", "n-1"]
    for percent in (50, 95, 99):
        ranks.extend((f"(n-1)*{percent}/100", f"((n-1)*{percent}+99)/100"))
    return f"""WITH ranked AS (SELECT {groups}, value,
        row_number() OVER (PARTITION BY {groups} ORDER BY value)-1 AS k,
        count(*) OVER (PARTITION BY {groups}) AS n FROM ({values}) AS samples)
        SELECT * FROM ranked WHERE k IN ({', '.join(ranks)}) ORDER BY {groups}, k"""
