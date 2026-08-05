from alembic import op


revision = "0005_redact_audit_password"
down_revision = "0004_audit_log_trigger_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE audit_logs
        SET before_data = before_data - 'password_hash',
            after_data = after_data - 'password_hash'
        WHERE table_name = 'users'
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_mutable_row() RETURNS trigger AS $$
        DECLARE
            operator_setting text := current_setting('application.current_operator_id', true);
            request_setting text := current_setting('application.request_id', true);
            changed_id uuid;
            old_snapshot jsonb;
            new_snapshot jsonb;
        BEGIN
            IF operator_setting IS NULL OR operator_setting = '' THEN
                RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
            END IF;
            IF TG_OP = 'DELETE' THEN
                changed_id := OLD.id;
            ELSE
                changed_id := NEW.id;
            END IF;
            old_snapshot := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) ELSE NULL END;
            new_snapshot := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) ELSE NULL END;
            IF TG_TABLE_NAME = 'users' THEN
                old_snapshot := old_snapshot - 'password_hash';
                new_snapshot := new_snapshot - 'password_hash';
            END IF;
            INSERT INTO audit_logs (
                id, table_name, record_id, action, before_data, after_data,
                operator_id, request_id
            ) VALUES (
                gen_random_uuid(), TG_TABLE_NAME, changed_id, TG_OP,
                old_snapshot, new_snapshot, operator_setting::uuid,
                NULLIF(request_setting, '')
            );
            RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END;
        $$ LANGUAGE plpgsql;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("Audit password redaction must not be downgraded.")
