from pathlib import Path

from alembic import op


revision = "0005_fix_audit_log_id"
down_revision = "0004_phase2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sql = (Path(__file__).parents[2] / "0001_postgresql_extensions.sql").read_text(encoding="utf-8")
    op.execute(sql)


def downgrade() -> None:
    raise NotImplementedError("Audit trigger downgrade is intentionally explicit.")