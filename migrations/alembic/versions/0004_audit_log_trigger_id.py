from alembic import op


revision = "0004_audit_log_trigger_id"
down_revision = "0003_inventory_delta_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("ALTER TABLE audit_logs ALTER COLUMN id SET DEFAULT gen_random_uuid()")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_mutable_row() RETURNS trigger AS $$
        DECLARE
            operator_setting text := current_setting('application.current_operator_id', true);
            request_setting text := current_setting('application.request_id', true);
            changed_id uuid;
        BEGIN
            IF operator_setting IS NULL OR operator_setting = '' THEN
                RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
            END IF;

            IF TG_OP = 'DELETE' THEN
                changed_id := OLD.id;
            ELSE
                changed_id := NEW.id;
            END IF;

            INSERT INTO audit_logs (
                id, table_name, record_id, action, before_data, after_data,
                operator_id, request_id
            ) VALUES (
                gen_random_uuid(),
                TG_TABLE_NAME,
                changed_id,
                TG_OP,
                CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) ELSE NULL END,
                CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) ELSE NULL END,
                operator_setting::uuid,
                NULLIF(request_setting, '')
            );

            RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END;
        $$ LANGUAGE plpgsql;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE audit_logs ALTER COLUMN id DROP DEFAULT")
