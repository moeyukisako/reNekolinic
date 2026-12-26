"""Defer stock movements until refund confirmation; fill missing drug initials."""
from alembic import op
import sqlalchemy as sa

from app.infrastructure.database.migration_utils import column_exists
from app.shared.drug_search import drug_initials

revision = '0007_return_review'
down_revision = '0006_patient_age'
branch_labels = None
depends_on = None


def _replace_status_constraint(values):
    table = 'patient_returns'
    for constraint in sa.inspect(op.get_bind()).get_check_constraints(table):
        if constraint['name'].endswith('patient_return_status_valid'):
            op.drop_constraint(op.f(constraint['name']), table, type_='check')
    op.create_check_constraint('patient_return_status_valid', table, f'status IN ({values})')


def upgrade():
    if not column_exists('payment_refund_orders', 'rejection_reason'):
        op.add_column('payment_refund_orders', sa.Column('rejection_reason', sa.String(500)))
    _replace_status_constraint("'PENDING', 'COMPLETED', 'VOID'")
    db = op.get_bind()
    rows = db.execute(sa.text("SELECT id, generic_name, product_name FROM drugs WHERE coalesce(trim(pinyin_code), '') = '' ORDER BY id"))
    for row in rows:
        db.execute(sa.text('UPDATE drugs SET pinyin_code = :code WHERE id = :id'),
                   {'id': row.id, 'code': drug_initials(row.generic_name, row.product_name)})


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM patient_returns WHERE status='PENDING'")):
        raise RuntimeError('Resolve outstanding medication returns before downgrading.')
    _replace_status_constraint("'COMPLETED', 'VOID'")
    op.drop_column('payment_refund_orders', 'rejection_reason')
