from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0006_user_preferences"
down_revision = "0005_redact_audit_password"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_preferences",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("language", sa.String(length=10), server_default=sa.text("'zh-CN'"), nullable=False),
        sa.Column("theme", sa.String(length=10), server_default=sa.text("'light'"), nullable=False),
        sa.Column("table_density", sa.String(length=10), server_default=sa.text("'middle'"), nullable=False),
        sa.Column("page_size", sa.BigInteger(), server_default=sa.text("20"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
        sa.CheckConstraint("language IN ('zh-CN', 'en-US')", name="user_preference_language_valid"),
        sa.CheckConstraint("theme IN ('light', 'dark')", name="user_preference_theme_valid"),
        sa.CheckConstraint("table_density IN ('small', 'middle', 'large')", name="user_preference_density_valid"),
        sa.CheckConstraint("page_size BETWEEN 10 AND 100", name="user_preference_page_size_valid"),
    )


def downgrade() -> None:
    op.drop_table("user_preferences")
