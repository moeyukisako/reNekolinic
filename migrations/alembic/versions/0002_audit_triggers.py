from alembic import op


revision = "0002_audit_triggers"
down_revision = "0001_initial_baseline"
branch_labels = None
depends_on = None


AUDITED_TABLES = (
    "users",
    "patients",
    "drugs",
    "inventory_batches",
    "inventory_transactions",
    "medical_records",
    "prescriptions",
    "prescription_items",
    "purchase_receipts",
    "purchase_receipt_items",
    "payment_orders",
)


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_mutable_row() RETURNS trigger AS $$
        DECLARE
            operator_setting text := current_setting('application.current_operator_id', true);
            request_setting text := current_setting('application.request_id', true);
            changed_id uuid;
        BEGIN
            -- Direct SQL without an application operator is intentionally not audited.
            IF operator_setting IS NULL OR operator_setting = '' THEN
                RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
            END IF;

            IF TG_OP = 'DELETE' THEN
                changed_id := OLD.id;
            ELSE
                changed_id := NEW.id;
            END IF;

            INSERT INTO audit_logs (
                table_name, record_id, action, before_data, after_data,
                operator_id, request_id
            ) VALUES (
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
    for table_name in AUDITED_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS audit_{table_name}_row ON {table_name}")
        op.execute(
            f"CREATE TRIGGER audit_{table_name}_row "
            f"AFTER INSERT OR UPDATE OR DELETE ON {table_name} "
            "FOR EACH ROW EXECUTE FUNCTION audit_mutable_row()"
        )


def downgrade() -> None:
    for table_name in AUDITED_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS audit_{table_name}_row ON {table_name}")
    op.execute("DROP FUNCTION IF EXISTS audit_mutable_row()")
