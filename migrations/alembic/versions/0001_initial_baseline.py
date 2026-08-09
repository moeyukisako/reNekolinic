"""Single pre-release baseline for the complete development schema."""

from alembic import op

from app.infrastructure.database.base import Base
from app.infrastructure.database import models as _models  # noqa: F401


revision = "0001_initial_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_icd_codes_search_gin ON icd_codes USING gin "
        "(to_tsvector('simple', lower(disease_name || ' ' || pinyin_name || ' ' || pinyin_code)))"
    )
    audited_tables = (
        "users", "patients", "drugs", "inventory_batches", "inventory_transactions",
        "medical_records", "prescriptions", "prescription_items", "purchase_receipts",
        "purchase_receipt_items", "payment_orders", "prescription_reservations",
        "inventory_adjustments", "patient_returns", "patient_return_items",
        "payment_refund_orders", "supplier_returns", "supplier_return_items",
        "workflow_tasks", "notification_outbox",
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
            changed_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.id ELSE NEW.id END;
            old_snapshot := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) ELSE NULL END;
            new_snapshot := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) ELSE NULL END;
            old_snapshot := old_snapshot - 'password_hash' - 'phone' - 'id_card';
            new_snapshot := new_snapshot - 'password_hash' - 'phone' - 'id_card';
            INSERT INTO audit_logs (id, table_name, record_id, action, before_data, after_data, operator_id, request_id)
            VALUES (gen_random_uuid(), TG_TABLE_NAME, changed_id, TG_OP, old_snapshot, new_snapshot, operator_setting::uuid, NULLIF(request_setting, ''));
            RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END;
        $$ LANGUAGE plpgsql;
        CREATE OR REPLACE FUNCTION purge_expired_audit_logs() RETURNS trigger AS $$
        BEGIN
            DELETE FROM audit_logs WHERE created_at < now() - interval '1 year';
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        DROP TRIGGER IF EXISTS audit_logs_retention ON audit_logs;
        CREATE TRIGGER audit_logs_retention AFTER INSERT ON audit_logs FOR EACH STATEMENT EXECUTE FUNCTION purge_expired_audit_logs();
        """
    )
    for table_name in audited_tables:
        op.execute(f"DROP TRIGGER IF EXISTS audit_{table_name}_row ON {table_name}")
        op.execute(
            f"CREATE TRIGGER audit_{table_name}_row AFTER INSERT OR UPDATE OR DELETE ON {table_name} "
            "FOR EACH ROW EXECUTE FUNCTION audit_mutable_row()"
        )


def downgrade() -> None:
    raise NotImplementedError("The initial baseline is intentionally not reversible.")
