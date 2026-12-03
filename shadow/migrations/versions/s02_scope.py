"""Owner-managed production authorization and row-limited worker access."""
from alembic import op

revision = "s02_scope"
down_revision = "s01_predictions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE shadow.authorization (
        singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
        monitor_id integer NOT NULL CHECK (monitor_id>0),
        config_revision integer NOT NULL CHECK (config_revision>0),
        first_id integer NOT NULL CHECK (first_id>0),
        last_id integer CHECK(last_id>=first_id))""")
    op.execute("""CREATE FUNCTION shadow.cluster_id() RETURNS text LANGUAGE sql STABLE
        SECURITY DEFINER SET search_path=pg_catalog
        AS 'SELECT system_identifier::text FROM pg_catalog.pg_control_system()'""")
    op.execute("REVOKE ALL ON FUNCTION shadow.cluster_id() FROM PUBLIC")
    op.execute("""CREATE VIEW shadow.inputs WITH (security_barrier=true) AS
        SELECT c.id,c.monitor_id,c.config_revision,c.source,c.is_up,c.status_code,c.response_time_ms,
          CASE WHEN c.error='timeout' THEN 'timeout'::text END AS error,c.checked_at
        FROM public.check_results c WHERE c.source='automatic'
          AND c.monitor_id=(SELECT monitor_id FROM shadow.authorization)
          AND c.config_revision=(SELECT config_revision FROM shadow.authorization)
          AND c.id>=(SELECT first_id FROM shadow.authorization)
          AND c.id<=(SELECT coalesce(last_id,2147483647) FROM shadow.authorization)""")
    for table in ("progress", "predictions"):
        op.execute(f"ALTER TABLE shadow.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY lab ON shadow.{table}
            USING (current_database()='sm_shadow_lab' AND current_user='sm_shadow_worker')""")
        field = "anchor_id" if table == "predictions" else "last_check_id"
        in_range = f"{table}.{field} BETWEEN a.first_id AND coalesce(a.last_id,2147483647)"
        if table == "progress":
            in_range = f"({table}.last_check_id=0 OR {in_range})"
        match = f"""EXISTS (SELECT FROM shadow.authorization a WHERE
            a.monitor_id={table}.monitor_id AND a.config_revision={table}.config_revision AND {in_range})"""
        allowed = f"""current_database()='statusmonitor' AND current_user='sm_shadow_prod'
            AND model_key='fixed:v1' AND feature_version='http-checks-v1' AND {match}"""
        valid = f"EXISTS (SELECT FROM shadow.inputs i WHERE i.id={table}.{field})"
        if table == "progress":
            valid = f"(last_check_id=0 OR {valid})"
        else:
            valid += " AND scorer='fixed' AND model_version='v1'"
        # Keep production-only policy subqueries out of the lab role's permission checks.
        # Provisioning assigns this policy to the new dedicated login in the same transaction.
        op.execute(f"""CREATE POLICY production ON shadow.{table} TO CURRENT_USER
            USING ({allowed}) WITH CHECK ({allowed} AND {valid})""")


def downgrade():
    for table in ("predictions", "progress"):
        for policy in ("production", "lab"):
            op.execute(f"DROP POLICY {policy} ON shadow.{table}")
        op.execute(f"ALTER TABLE shadow.{table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP VIEW shadow.inputs")
    op.execute("DROP FUNCTION shadow.cluster_id()")
    op.execute("DROP TABLE shadow.authorization")
