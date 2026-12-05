-- Owner-reviewed installation, only after checking the database and physical cluster.
-- Run in one transaction. A name collision aborts, preserving existing objects.
BEGIN;
SET LOCAL lock_timeout = '1s';
SET LOCAL statement_timeout = '5s';
DO $verify$
BEGIN
    IF current_database() <> 'statusmonitor'
       OR current_setting('statusmonitor.expected_cluster', true) IS DISTINCT FROM
          (SELECT system_identifier::text FROM pg_catalog.pg_control_system())
       OR (SELECT array_agg(version_num::text) FROM public.alembic_version) IS DISTINCT FROM ARRAY['a02_incidents']
       OR (SELECT array_agg(version_num::text) FROM shadow.alembic_version) IS DISTINCT FROM ARRAY['s02_scope']
       OR NOT EXISTS(SELECT FROM public.monitors WHERE id=9 AND config_revision=1)
       OR NOT EXISTS(SELECT FROM shadow.authorization WHERE monitor_id=9 AND config_revision=1) THEN
        RAISE EXCEPTION 'Dashboard installation identity or scope mismatch';
    END IF;
END
$verify$;
CREATE ROLE sm_dashboard_live NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 1;
ALTER ROLE sm_dashboard_live SET default_transaction_read_only = on;
ALTER ROLE sm_dashboard_live SET statement_timeout = '4s';
CREATE SCHEMA dashboard_read;
REVOKE ALL ON SCHEMA dashboard_read FROM PUBLIC;
CREATE FUNCTION dashboard_read.cluster_id() RETURNS text LANGUAGE sql STABLE
    SECURITY DEFINER SET search_path=pg_catalog
    AS 'SELECT system_identifier::text FROM pg_catalog.pg_control_system()';
REVOKE ALL ON FUNCTION dashboard_read.cluster_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION dashboard_read.cluster_id() TO sm_dashboard_live;
CREATE VIEW dashboard_read.identity WITH (security_barrier=true) AS
SELECT dashboard_read.cluster_id() AS cluster_id,
    (SELECT version_num FROM public.alembic_version) AS core,
    (SELECT version_num FROM shadow.alembic_version) AS shadow;
CREATE VIEW dashboard_read.monitor WITH (security_barrier=true) AS
SELECT id, config_revision, is_active FROM public.monitors WHERE id=9 AND config_revision=1;
CREATE VIEW dashboard_read.authorization WITH (security_barrier=true) AS
SELECT first_id,last_id FROM shadow.authorization WHERE monitor_id=9 AND config_revision=1;
CREATE VIEW dashboard_read.checks WITH (security_barrier=true) AS
SELECT c.id,c.checked_at,c.is_up,c.status_code,c.response_time_ms,
    CASE WHEN c.error IS NULL THEN NULL WHEN c.error='timeout' THEN 'timeout'
        WHEN c.error='ConnectError' THEN 'connection' ELSE 'other' END AS error_category,
    p.status AS prediction,p.score,p.threshold
FROM public.check_results c
LEFT JOIN dashboard_read.authorization a ON c.id BETWEEN a.first_id AND coalesce(a.last_id,2147483647)
LEFT JOIN shadow.predictions p ON a.first_id IS NOT NULL AND p.anchor_id=c.id AND p.monitor_id=9
    AND p.config_revision=1 AND p.feature_version='http-checks-v1' AND p.model_key='fixed:v1'
WHERE c.monitor_id=9 AND c.config_revision=1 AND c.source='automatic'
    AND c.checked_at>=transaction_timestamp()-interval '24 hours' AND c.checked_at<transaction_timestamp();
CREATE VIEW dashboard_read.incidents WITH (security_barrier=true) AS
SELECT id,opened_at,CASE WHEN closed_at<transaction_timestamp() THEN closed_at END AS closed_at
FROM public.incidents WHERE monitor_id=9 AND config_revision=1 AND opened_at<transaction_timestamp()
    AND (closed_at IS NULL OR closed_at>transaction_timestamp()-interval '24 hours');
GRANT USAGE ON SCHEMA dashboard_read TO sm_dashboard_live;
REVOKE ALL ON ALL TABLES IN SCHEMA dashboard_read FROM PUBLIC;
GRANT SELECT ON dashboard_read.identity, dashboard_read.monitor, dashboard_read.authorization,
    dashboard_read.checks, dashboard_read.incidents TO sm_dashboard_live;
COMMIT;
