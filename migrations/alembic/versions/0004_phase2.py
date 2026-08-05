from alembic import op
import sqlalchemy as sa

from app.infrastructure.database.base import Base
from app.infrastructure.database import models as _models  # noqa: F401


revision = "0004_phase2"
down_revision = "0003_phase1_uuid7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    prescription_columns = {column["name"] for column in inspector.get_columns("prescriptions")}
    if "usage_summary" not in prescription_columns:
        op.add_column("prescriptions", sa.Column("usage_summary", sa.String(length=1000), nullable=True))
    if "cancellation_reason" not in prescription_columns:
        op.add_column("prescriptions", sa.Column("cancellation_reason", sa.String(length=500), nullable=True))
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    raise NotImplementedError("Phase 2 downgrade is intentionally explicit and destructive.")