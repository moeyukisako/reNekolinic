"""Move retail price from inventory batches to drugs."""

import sqlalchemy as sa
from alembic import op


revision = "0010_drug_retail_price"
down_revision = "0009_user_permission_overrides"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "drugs",
        sa.Column("retail_price", sa.Numeric(12, 4), nullable=True),
    )
    op.execute(
        """
        UPDATE drugs AS drug
        SET retail_price = COALESCE(
            (
                SELECT batch.retail_price
                FROM inventory_batches AS batch
                WHERE batch.drug_id = drug.id
                ORDER BY batch.id DESC
                LIMIT 1
            ),
            0
        )
        """
    )
    op.alter_column(
        "drugs",
        "retail_price",
        existing_type=sa.Numeric(12, 4),
        nullable=False,
        server_default=sa.text("0"),
    )
    op.create_check_constraint(
        "drug_retail_price_nonnegative",
        "drugs",
        "retail_price >= 0",
    )
    op.drop_constraint(
        "batch_retail_price_nonnegative",
        "inventory_batches",
        type_="check",
    )
    op.drop_column("inventory_batches", "retail_price")


def downgrade() -> None:
    op.add_column(
        "inventory_batches",
        sa.Column("retail_price", sa.Numeric(12, 4), nullable=True),
    )
    op.execute(
        """
        UPDATE inventory_batches AS batch
        SET retail_price = drug.retail_price
        FROM drugs AS drug
        WHERE drug.id = batch.drug_id
        """
    )
    op.alter_column(
        "inventory_batches",
        "retail_price",
        existing_type=sa.Numeric(12, 4),
        nullable=False,
    )
    op.create_check_constraint(
        "batch_retail_price_nonnegative",
        "inventory_batches",
        "retail_price >= 0",
    )
    op.drop_constraint("drug_retail_price_nonnegative", "drugs", type_="check")
    op.drop_column("drugs", "retail_price")
