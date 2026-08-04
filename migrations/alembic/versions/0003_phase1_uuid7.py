from pathlib import Path

from alembic import op

from app.infrastructure.database.base import Base


revision = "0003_phase1_uuid7"
down_revision = "0002_phase0_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Phase 1 deliberately resets the development database. Existing integer
    # identifiers cannot be cast safely while preserving all foreign keys.
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
    Base.metadata.create_all(bind=bind)
    root = Path(__file__).parents[2]
    extensions = (root / "0001_postgresql_extensions.sql").read_text(encoding="utf-8")
    if bind.dialect.name == "postgresql":
        op.execute(extensions)


def downgrade() -> None:
    raise NotImplementedError("UUIDv7 Phase 1 reset is destructive and cannot be downgraded automatically.")