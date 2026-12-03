"""Operator provisioning and scoped decommission after the independent shadow migration."""
import argparse
import psycopg
from psycopg import sql

from app.database import database_url
from shadow.deployment import password, settings


def verify_owner(db, target):
    if not target.production:
        raise ValueError("Explicit production authorization required.")
    db.execute("SET LOCAL lock_timeout='2s'")
    db.execute("SET LOCAL statement_timeout='10s'")
    if db.execute("SELECT current_database(),system_identifier::text FROM pg_control_system()").fetchone() != (
            target.database, target.cluster):
        raise RuntimeError("Database identity mismatch.")
    if db.execute("SELECT version_num FROM public.alembic_version").fetchall() != [("a02_incidents",)] or (
            db.execute("SELECT version_num FROM shadow.alembic_version").fetchall() != [("s02_scope",)]):
        raise RuntimeError("Unexpected migration version.")


def install(db, target, secret):
    if not target.production or not secret:
        raise ValueError("Explicit production authorization and a login secret are required.")
    with db.transaction():
        verify_owner(db, target)
        if not db.execute("SELECT 1 FROM public.monitors WHERE id=%s AND config_revision=%s",
                          (target.monitor, target.revision)).fetchone():
            raise RuntimeError("Monitor revision does not match the authorization.")
        db.execute("""INSERT INTO shadow.authorization(monitor_id,config_revision,first_id,last_id)
                      VALUES (%s,%s,%s,%s)""", target.scope)
        # This language-level utility statement cannot bind a password parameter.
        # Let libpq adapt the SCRAM verifier; the plaintext never enters SQL or database logs.
        verifier = db.pgconn.encrypt_password(secret.encode(), target.role.encode(), b"scram-sha-256").decode()
        db.execute(sql.SQL("CREATE ROLE sm_shadow_prod LOGIN CONNECTION LIMIT 1 NOSUPERUSER NOCREATEDB "
                           "NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}").format(sql.Literal(verifier)))
        db.execute("GRANT CONNECT ON DATABASE statusmonitor TO sm_shadow_prod")
        db.execute("GRANT USAGE ON SCHEMA shadow TO sm_shadow_prod")
        db.execute("GRANT EXECUTE ON FUNCTION shadow.cluster_id() TO sm_shadow_prod")
        for table in ("progress","predictions"):
            db.execute(sql.SQL("ALTER POLICY production ON shadow.{} TO sm_shadow_prod").format(sql.Identifier(table)))
        db.execute("GRANT SELECT ON shadow.inputs,shadow.authorization,shadow.alembic_version TO sm_shadow_prod")
        db.execute("GRANT SELECT,INSERT,UPDATE ON shadow.progress,shadow.predictions TO sm_shadow_prod")


def retire(db, target):
    """Remove only the dedicated login and explicitly issued grants. Preserve the shadow tables."""
    with db.transaction():
        verify_owner(db, target)
        if db.execute("SELECT monitor_id,config_revision,first_id,last_id FROM shadow.authorization").fetchall() != [
                target.scope]:
            raise RuntimeError("Scope mismatch.")
        if db.execute("SELECT 1 FROM pg_stat_activity WHERE usename='sm_shadow_prod'").fetchone():
            raise RuntimeError("Stop the worker and disconnect its sessions before retirement.")
        for table in ("progress","predictions"):
            db.execute(sql.SQL("ALTER POLICY production ON shadow.{} TO CURRENT_USER").format(sql.Identifier(table)))
        db.execute("REVOKE ALL ON shadow.inputs,shadow.authorization,shadow.alembic_version,"
                   "shadow.progress,shadow.predictions FROM sm_shadow_prod")
        db.execute("REVOKE EXECUTE ON FUNCTION shadow.cluster_id() FROM sm_shadow_prod")
        db.execute("REVOKE USAGE ON SCHEMA shadow FROM sm_shadow_prod")
        db.execute("REVOKE CONNECT ON DATABASE statusmonitor FROM sm_shadow_prod")
        db.execute("DROP ROLE sm_shadow_prod")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retire", action="store_true", help="Retire the stopped login, retaining all evidence.")
    args = parser.parse_args()
    target = settings()
    if not target.production or database_url.database != target.database:
        raise RuntimeError("Production authorization and matching owner connection required.")
    with psycopg.connect(host=database_url.host, port=database_url.port, dbname=target.database,
                         user=database_url.username, password=database_url.password, connect_timeout=4) as db:
        if args.retire:
            retire(db, target)
        else:
            install(db, target, password(target))


if __name__ == "__main__":
    main()
