"""Independently authorized Shadow lineage; the core migration never imports this."""
from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.database import database_url
from shadow.deployment import settings


def migrate():
    if context.is_offline_mode():
        raise RuntimeError("Shadow migration requires online identity verification.")
    target = settings()
    if database_url.database != target.database:
        raise RuntimeError("Unexpected configured database.")
    engine = create_engine(database_url, poolclass=NullPool)
    with engine.begin() as conn:
        if conn.scalar(text("SELECT current_database()")) != target.database:
            raise RuntimeError("Unexpected physical database.")
        if target.production:
            if conn.scalar(text("SELECT system_identifier::text FROM pg_control_system()")) != target.cluster:
                raise RuntimeError("Unexpected PostgreSQL cluster.")
            if context.config.cmd_opts.cmd[0].__name__ == "downgrade" and conn.scalar(text(
                    "SELECT EXISTS (SELECT FROM pg_roles WHERE rolname='sm_shadow_prod')")):
                raise RuntimeError("Remove the dedicated role and archive evidence before a shadow downgrade.")
        conn.execute(text("SET LOCAL lock_timeout='2s'"))
        conn.execute(text("SET LOCAL statement_timeout='30s'"))
        if conn.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all() != ["a02_incidents"]:
            raise RuntimeError("Expected the verified core revision.")
        if not conn.scalar(text("SELECT to_regnamespace('shadow') IS NOT NULL")):
            command = context.config.cmd_opts.cmd[0].__name__ if context.config.cmd_opts else None
            if command != "upgrade":
                raise RuntimeError("Initialize the lab schema with an explicit shadow upgrade.")
            conn.execute(text("CREATE SCHEMA shadow"))
        context.configure(connection=conn, version_table_schema="shadow")
        with context.begin_transaction():
            context.run_migrations()


migrate()
