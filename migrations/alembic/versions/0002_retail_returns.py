"""Allow return documents for anonymous retail orders."""

from alembic import op


revision = "0002_retail_returns"
down_revision = "0001_initial_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("patient_returns", "patient_id", nullable=True)


def downgrade() -> None:
    # Downgrade is intentionally refused when anonymous retail returns exist;
    # deleting financial records would be unsafe.
    op.alter_column("patient_returns", "patient_id", nullable=False)
