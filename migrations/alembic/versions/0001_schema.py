from pathlib import Path

from alembic import op

revision = "0001_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    root = Path(__file__).parents[2]
    for name in ("0001_initial_schema.sql", "0001_postgresql_extensions.sql"):
        if name.endswith("postgresql_extensions.sql"):
            from alembic import context
            if context.get_context().dialect.name != "postgresql":
                continue
        sql = (root / name).read_text(encoding="utf-8")
        op.execute(sql.replace("BEGIN;", "").replace("COMMIT;", ""))


def downgrade() -> None:
    raise NotImplementedError("Schema downgrade is intentionally explicit and destructive.")