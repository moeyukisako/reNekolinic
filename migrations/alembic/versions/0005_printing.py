"""Add the clinic profile and print records that printed documents depend on.

Revision ID: 0005_printing
Revises: 0004_drug_injection_role
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.infrastructure.database.migration_utils import attach_audit_trigger, index_exists, table_exists

revision = "0005_printing"
down_revision = "0004_drug_injection_role"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A fresh database already has both tables from the baseline's create_all;
    # existing databases predate them. See migration_utils for why this is guarded.
    if not table_exists("clinic_profile"):
        op.create_table(
            "clinic_profile",
            sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.Column("singleton", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("clinic_name", sa.String(200), nullable=False, server_default=sa.text("''")),
            sa.Column("license_no", sa.String(100), nullable=False, server_default=sa.text("''")),
            sa.Column("address", sa.String(300), nullable=False, server_default=sa.text("''")),
            sa.Column("phone", sa.String(50), nullable=False, server_default=sa.text("''")),
            sa.Column("logo_path", sa.String(300)),
            sa.Column("document_language", sa.String(10), nullable=False, server_default=sa.text("'zh-CN'")),
            sa.Column("receipt_footer_note", sa.String(300), nullable=False, server_default=sa.text("''")),
            sa.CheckConstraint("singleton IS TRUE", name="clinic_profile_is_singleton"),
            sa.CheckConstraint("document_language IN ('zh-CN', 'en-US', 'ja-JP')", name="clinic_profile_language_valid"),
            sa.UniqueConstraint("singleton", name="uq_clinic_profile_singleton"),
        )
    if not table_exists("print_records"):
        op.create_table(
            "print_records",
            sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
            sa.Column("document_kind", sa.String(30), nullable=False),
            sa.Column("document_id", sa.UUID(as_uuid=True), nullable=False),
            sa.Column("copy_no", sa.Integer(), nullable=False, server_default=sa.text("1")),
            sa.Column("paper", sa.String(20), nullable=False),
            sa.Column("operator_id", sa.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.CheckConstraint(
                "document_kind IN ('PRESCRIPTION', 'RETAIL_RECEIPT', 'MEDICAL_RECORD')",
                name="print_record_kind_valid",
            ),
            sa.CheckConstraint("copy_no >= 1", name="print_record_copy_no_positive"),
            sa.UniqueConstraint("document_kind", "document_id", "copy_no", name="print_record_copy_unique"),
        )
    for index_name, columns in (
        ("ix_print_records_document_kind", ["document_kind"]),
        ("ix_print_records_document_id", ["document_id"]),
        ("ix_print_records_operator_id", ["operator_id"]),
        ("ix_print_records_document", ["document_kind", "document_id"]),
    ):
        if not index_exists("print_records", index_name):
            op.create_index(index_name, "print_records", columns)
    # Printing discloses patient data, so it belongs in the audit trail. Attaching
    # the baseline's row trigger is enough: a print is always an INSERT, so the
    # audit log captures operator, request id, and timestamp with no second path.
    attach_audit_trigger("clinic_profile")
    attach_audit_trigger("print_records")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_print_records_row ON print_records")
    op.execute("DROP TRIGGER IF EXISTS audit_clinic_profile_row ON clinic_profile")
    op.drop_table("print_records")
    op.drop_table("clinic_profile")
