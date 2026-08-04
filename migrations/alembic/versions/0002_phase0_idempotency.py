from alembic import op
import sqlalchemy as sa


revision = "0002_phase0_idempotency"
down_revision = "0001_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "idempotency_keys",
        sa.Column("idempotency_key", sa.String(length=100), primary_key=True),
        sa.Column("prescription_id", sa.BigInteger(), nullable=False),
        sa.Column("operator_id", sa.BigInteger(), nullable=False),
        sa.Column("dispensed_item_count", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("dispensed_item_count >= 0", name="idempotency_item_count_nonnegative"),
        sa.ForeignKeyConstraint(["prescription_id"], ["prescriptions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["operator_id"], ["users.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_idempotency_keys_prescription", "idempotency_keys", ["prescription_id"])


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS idempotency_keys")