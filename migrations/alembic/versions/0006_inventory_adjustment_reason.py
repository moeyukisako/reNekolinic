from alembic import op
import sqlalchemy as sa


revision = "0006_inventory_adjustment_reason"
down_revision = "0005_fix_audit_log_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inventory_transactions", sa.Column("reason", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("inventory_transactions", "reason")