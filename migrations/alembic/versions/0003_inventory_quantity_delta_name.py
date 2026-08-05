from alembic import op


revision = "0003_inventory_delta_name"
down_revision = "0002_audit_triggers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "inventory_transactions",
        "quantity_delta_min",
        new_column_name="quantity_delta_min_unit",
    )


def downgrade() -> None:
    op.alter_column(
        "inventory_transactions",
        "quantity_delta_min_unit",
        new_column_name="quantity_delta_min",
    )
