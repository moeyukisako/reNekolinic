"""Add birth date and age to patients, which a printed prescription requires.

A prescription sheet must state the patient's age, so `age` is NOT NULL. A birth
date is not always known at registration, so it stays nullable and `age` is the
authoritative printable value; the API derives `age` from `birth_date` whenever
one is supplied, so a stored age cannot drift out of date while a birth date is
on file.

Revision ID: 0006_patient_age
Revises: 0005_printing
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.infrastructure.database.migration_utils import column_exists, constraint_exists

revision = "0006_patient_age"
down_revision = "0005_printing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A fresh database already has both columns from the baseline's create_all;
    # existing databases predate them. See migration_utils for why this is guarded.
    if not column_exists("patients", "birth_date"):
        op.add_column("patients", sa.Column("birth_date", sa.Date(), nullable=True))
    if not column_exists("patients", "age"):
        op.add_column("patients", sa.Column("age", sa.Integer(), nullable=False, server_default=sa.text("0")))
    # Existing rows may carry a birth date in the old metadata blob, which is where
    # the print templates used to read it from. Promote it to the real column and
    # derive the age from it so pre-existing patients print correctly.
    op.execute(
        """
        UPDATE patients
        SET birth_date = CAST(metadata->>'birth_date' AS date)
        WHERE birth_date IS NULL
          AND metadata->>'birth_date' ~ '^\\d{4}-\\d{2}-\\d{2}$'
        """
    )
    op.execute(
        """
        UPDATE patients
        SET age = GREATEST(0, LEAST(199, DATE_PART('year', AGE(birth_date))::int))
        WHERE birth_date IS NOT NULL
        """
    )
    if not constraint_exists("patients", "ck_patients_patient_age_plausible"):
        op.create_check_constraint("patient_age_plausible", "patients", "age >= 0 AND age < 200")


def downgrade() -> None:
    op.drop_constraint("ck_patients_patient_age_plausible", "patients", type_="check")
    op.drop_column("patients", "age")
    op.drop_column("patients", "birth_date")
