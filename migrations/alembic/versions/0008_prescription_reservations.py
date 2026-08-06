"""Reserve inventory batches when prescriptions are confirmed."""

from alembic import op
import sqlalchemy as sa


revision = "0008_prescription_reservations"
down_revision = "0007_payment_confirmation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inventory_batches", sa.Column("reserved_quantity_min", sa.BigInteger(), nullable=False, server_default="0"))
    op.create_check_constraint(
        "batch_reserved_quantity_nonnegative",
        "inventory_batches",
        "reserved_quantity_min >= 0",
    )
    op.create_check_constraint(
        "batch_reserved_quantity_available",
        "inventory_batches",
        "reserved_quantity_min <= available_quantity_min",
    )
    op.create_table(
        "prescription_reservations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("prescription_id", sa.UUID(), nullable=False),
        sa.Column("prescription_item_id", sa.UUID(), nullable=False),
        sa.Column("batch_id", sa.UUID(), nullable=False),
        sa.Column("quantity_min_unit", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["inventory_batches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["prescription_id"], ["prescriptions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["prescription_item_id"], ["prescription_items.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("prescription_item_id", "batch_id", name="prescription_reservation_item_batch"),
        sa.CheckConstraint("quantity_min_unit > 0", name="prescription_reservation_quantity_positive"),
    )
    op.create_index("ix_prescription_reservations_prescription_id", "prescription_reservations", ["prescription_id"])
    op.create_index("ix_prescription_reservations_prescription_item_id", "prescription_reservations", ["prescription_item_id"])
    op.create_index("ix_prescription_reservations_batch_id", "prescription_reservations", ["batch_id"])


def downgrade() -> None:
    op.drop_table("prescription_reservations")
    op.drop_constraint("batch_reserved_quantity_available", "inventory_batches", type_="check")
    op.drop_constraint("batch_reserved_quantity_nonnegative", "inventory_batches", type_="check")
    op.drop_column("inventory_batches", "reserved_quantity_min")
