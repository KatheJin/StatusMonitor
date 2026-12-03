-- Run as the isolated database owner after creating the login and migrating.
GRANT CONNECT ON DATABASE sm_shadow_lab TO sm_shadow_worker;
GRANT USAGE ON SCHEMA public, shadow TO sm_shadow_worker;
GRANT SELECT (id, monitor_id, config_revision, source, checked_at, response_time_ms, is_up, status_code, error)
    ON public.check_results TO sm_shadow_worker;
GRANT SELECT ON shadow.alembic_version TO sm_shadow_worker;
GRANT SELECT, INSERT, UPDATE ON shadow.progress, shadow.predictions TO sm_shadow_worker;
