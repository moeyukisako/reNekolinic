"""Initial schema baseline for the pre-release development database."""

from alembic import op

from app.infrastructure.database.base import Base
from app.infrastructure.database import models as _models  # noqa: F401


revision = "0001_initial_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # This baseline is only for a fresh database. Future schema changes must use
    # explicit incremental migrations and must preserve deployed data.
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    raise NotImplementedError("The initial baseline is intentionally not reversible.")
