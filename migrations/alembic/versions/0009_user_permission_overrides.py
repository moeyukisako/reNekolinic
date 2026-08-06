"""Add persistent per-user permission overrides."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0009_user_permission_overrides"
down_revision = "0008_prescription_reservations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("permission_overrides", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "permission_overrides")
