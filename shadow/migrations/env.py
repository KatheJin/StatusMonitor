"""Explicit lab-only Alembic lineage. The normal application migration never imports this."""
from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.database import database_url


def migrate():
    if context.is_offline_mode():
        raise RuntimeError("Shadow migration requires online verification of the lab identity.")
    if database_url.database != "sm_shadow_lab":
        raise RuntimeError("Shadow migration requires the dedicated lab database.")
    engine = create_engine(database_url, poolclass=NullPool)
    with engine.begin() as conn:
        if conn.scalar(text("SELECT current_database()")) != "sm_shadow_lab":
            raise RuntimeError("Unexpected physical database.")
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
