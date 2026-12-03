"""Independent consumer streams and their latest logical shadow predictions."""
from alembic import op

revision = "s01_predictions"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE shadow.progress (
            monitor_id integer NOT NULL REFERENCES public.monitors(id) ON DELETE CASCADE,
            config_revision integer NOT NULL CHECK (config_revision > 0),
            feature_version text NOT NULL,
            model_key text NOT NULL,
            last_check_id integer NOT NULL DEFAULT 0 CHECK (last_check_id >= 0),
            failures integer NOT NULL DEFAULT 0 CHECK (failures >= 0),
            retry_at timestamptz,
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (monitor_id, config_revision, feature_version, model_key)
        )
    """)
    op.execute("""
        CREATE TABLE shadow.predictions (
            anchor_id integer NOT NULL REFERENCES public.check_results(id) ON DELETE CASCADE,
            monitor_id integer NOT NULL,
            config_revision integer NOT NULL,
            feature_version text NOT NULL,
            model_key text NOT NULL,
            scorer text NOT NULL,
            model_version text NOT NULL,
            threshold double precision,
            score double precision,
            anomaly boolean,
            status text NOT NULL,
            inference_ms double precision CHECK (inference_ms >= 0 AND inference_ms < 'Infinity'::float8),
            predicted_at timestamptz NOT NULL DEFAULT now(),
            error_category text,
            last_retry_error text,
            last_retry_at timestamptz,
            evidence jsonb NOT NULL,
            attempts integer NOT NULL DEFAULT 1 CHECK (attempts > 0),
            PRIMARY KEY (anchor_id, feature_version, model_key),
            FOREIGN KEY (monitor_id, config_revision, feature_version, model_key)
                REFERENCES shadow.progress ON DELETE CASCADE,
            CHECK (threshold IS NULL OR (threshold > 0 AND threshold < 'Infinity'::float8)),
            CHECK ((status IN ('normal','anomaly') AND score IS NOT NULL AND score >= 0
                    AND score < 'Infinity'::float8 AND threshold IS NOT NULL AND anomaly IS NOT NULL
                    AND anomaly = (status='anomaly') AND anomaly = (score >= threshold)
                    AND error_category IS NULL AND inference_ms IS NOT NULL)
                OR (status IN ('invalid_input','insufficient_data','temporary_failure','model_unavailable')
                    AND score IS NULL AND anomaly IS NULL AND error_category IS NOT NULL))
        )
    """)
    op.execute("CREATE INDEX predictions_series ON shadow.predictions "
               "(monitor_id, config_revision, feature_version, model_key, anchor_id)")


def downgrade():
    op.drop_table("predictions", schema="shadow")
    op.drop_table("progress", schema="shadow")
