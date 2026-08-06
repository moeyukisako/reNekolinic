"""Add an explicit pending state to payment orders."""

from alembic import op
import sqlalchemy as sa


revision = "0007_payment_confirmation"
down_revision = "0006_user_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("payment_orders", "paid_at", nullable=True, server_default=None)
    op.alter_column("payment_orders", "status", server_default=sa.text("'PENDING'"))
    op.drop_constraint("payment_order_status_valid", "payment_orders", type_="check")
    op.create_check_constraint(
        "payment_order_status_valid",
        "payment_orders",
        "status IN ('PENDING', 'PAID', 'VOID')",
    )


def downgrade() -> None:
    op.drop_constraint("payment_order_status_valid", "payment_orders", type_="check")
    op.execute("UPDATE payment_orders SET status = 'PAID' WHERE status = 'PENDING'")
    op.execute("UPDATE payment_orders SET paid_at = now() WHERE paid_at IS NULL")
    op.create_check_constraint(
        "payment_order_status_valid",
        "payment_orders",
        "status IN ('PAID', 'VOID')",
    )
    op.alter_column("payment_orders", "paid_at", nullable=False, server_default=sa.text("now()"))
    op.alter_column("payment_orders", "status", server_default=sa.text("'PAID'"))
