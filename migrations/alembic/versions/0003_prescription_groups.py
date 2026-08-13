"""Group prescription items so infusions can be ordered as sets."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as SqlUUID

from app.infrastructure.database.migration_utils import attach_audit_trigger, column_exists, constraint_exists, index_exists, table_exists


revision = "0003_prescription_groups"
down_revision = "0002_retail_returns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The baseline's create_all reflects today's models, so on a fresh database
    # these objects already exist by the time this revision runs. Older databases
    # predate them and still need the create. Guard each step so both work.
    if not table_exists("prescription_groups"):
        op.create_table(
            "prescription_groups",
            sa.Column("id", SqlUUID(as_uuid=True), primary_key=True),
            sa.Column("prescription_id", SqlUUID(as_uuid=True), sa.ForeignKey("prescriptions.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("group_no", sa.Integer(), nullable=False),
            sa.Column("group_type", sa.String(20), nullable=False),
            sa.Column("route", sa.String(30), nullable=True),
            sa.Column("frequency", sa.String(20), nullable=True),
            sa.Column("days", sa.Integer(), nullable=False, server_default=sa.text("1")),
            sa.Column("drip_rate", sa.Integer(), nullable=True),
            sa.Column("group_note", sa.String(255), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.UniqueConstraint("prescription_id", "group_no", name="prescription_group_no_unique"),
            sa.CheckConstraint("group_type IN ('SINGLE', 'INFUSION')", name="prescription_group_type_valid"),
            sa.CheckConstraint("group_no > 0", name="prescription_group_no_positive"),
            sa.CheckConstraint("days > 0", name="prescription_group_days_positive"),
            sa.CheckConstraint("drip_rate IS NULL OR drip_rate > 0", name="prescription_group_drip_rate_positive"),
        )
    if not column_exists("prescription_items", "group_id"):
        op.add_column("prescription_items", sa.Column("group_id", SqlUUID(as_uuid=True), sa.ForeignKey("prescription_groups.id", ondelete="RESTRICT"), nullable=True))
    if not column_exists("prescription_items", "role"):
        op.add_column("prescription_items", sa.Column("role", sa.String(20), nullable=True))
    if not column_exists("prescription_items", "dose_per_admin"):
        op.add_column("prescription_items", sa.Column("dose_per_admin", sa.BigInteger(), nullable=True))
    if not index_exists("prescription_items", "ix_prescription_items_group_id"):
        op.create_index("ix_prescription_items_group_id", "prescription_items", ["group_id"])
    if not constraint_exists("prescription_items", "ck_prescription_items_prescription_item_role_valid"):
        op.create_check_constraint("prescription_item_role_valid", "prescription_items", "role IS NULL OR role IN ('SINGLE', 'SOLVENT', 'ADDITIVE')")
    if not constraint_exists("prescription_items", "ck_prescription_items_prescription_item_dose_positive"):
        op.create_check_constraint("prescription_item_dose_positive", "prescription_items", "dose_per_admin IS NULL OR dose_per_admin > 0")
    attach_audit_trigger("prescription_groups")


def downgrade() -> None:
    # Downgrade drops the grouping of already-dispensed infusion orders,
    # which would silently rewrite clinical documents. Refused on purpose.
    raise NotImplementedError("Prescription grouping is not reversible once infusion orders exist.")
