"""Declare injection role on drugs so prescriptions stop guessing from free text.

Revision ID: 0004_drug_injection_role
Revises: 0003_prescription_groups
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.infrastructure.database.migration_utils import column_exists, constraint_exists, index_exists

revision = "0004_drug_injection_role"
down_revision = "0003_prescription_groups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A fresh database already has this column from the baseline's create_all;
    # databases that predate the column still need it added. See migration_utils.
    if not column_exists("drugs", "injection_role"):
        op.add_column(
            "drugs",
            sa.Column("injection_role", sa.String(10), nullable=False, server_default=sa.text("'NONE'")),
        )
    if not constraint_exists("drugs", "ck_drugs_drug_injection_role_valid"):
        op.create_check_constraint(
            "drug_injection_role_valid",
            "drugs",
            "injection_role IN ('NONE', 'SOLVENT', 'ADDITIVE')",
        )
    # Backfill with the heuristic the prescription form used before this column
    # existed, so pre-existing catalogues keep working without manual re-entry.
    # Large-volume injections (>= 50 ml) become carriers; anything else that
    # looks injectable becomes an additive. Operators can correct either.
    op.execute(
        """
        UPDATE drugs
        SET injection_role = CASE
            WHEN (dosage_form || ' ' || specification) ~* '(注射|输液|infusion|injection)'
                 AND substring(specification from '([0-9]+(\\.[0-9]+)?)\\s*[mM][lL]') IS NOT NULL
                 AND CAST(substring(specification from '([0-9]+(\\.[0-9]+)?)\\s*[mM][lL]') AS numeric) >= 50
                THEN 'SOLVENT'
            WHEN (dosage_form || ' ' || specification) ~* '(注射|输液|infusion|injection)'
                THEN 'ADDITIVE'
            ELSE 'NONE'
        END
        """
    )
    if not index_exists("drugs", "ix_drugs_injection_role"):
        op.create_index("ix_drugs_injection_role", "drugs", ["injection_role"])


def downgrade() -> None:
    op.drop_index("ix_drugs_injection_role", table_name="drugs")
    op.drop_constraint("ck_drugs_drug_injection_role_valid", "drugs", type_="check")
    op.drop_column("drugs", "injection_role")
