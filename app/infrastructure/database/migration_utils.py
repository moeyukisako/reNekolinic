"""Helpers that let incremental migrations coexist with the baseline's create_all.

`0001_initial_baseline` builds the schema with `Base.metadata.create_all`, which
reflects whatever the models declare *today*. So on a brand-new database the
baseline already creates tables that later revisions were written to add, and a
plain `create_table` in those revisions fails with DuplicateTable. Existing
databases, which predate those tables, still need the `create_table`.

These helpers make the create steps conditional so one revision chain works for
both cases. They are only for objects the baseline may have created; a genuinely
new object still gets an unconditional migration.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import inspect


def table_exists(table_name: str) -> bool:
    return inspect(op.get_bind()).has_table(table_name)


def column_exists(table_name: str, column_name: str) -> bool:
    inspector = inspect(op.get_bind())
    if not inspector.has_table(table_name):
        return False
    return any(column["name"] == column_name for column in inspector.get_columns(table_name))


def index_exists(table_name: str, index_name: str) -> bool:
    inspector = inspect(op.get_bind())
    if not inspector.has_table(table_name):
        return False
    return any(index["name"] == index_name for index in inspector.get_indexes(table_name))


def constraint_exists(table_name: str, constraint_name: str) -> bool:
    inspector = inspect(op.get_bind())
    if not inspector.has_table(table_name):
        return False
    names = {check["name"] for check in inspector.get_check_constraints(table_name)}
    names |= {unique["name"] for unique in inspector.get_unique_constraints(table_name)}
    return constraint_name in names


def attach_audit_trigger(table_name: str) -> None:
    """Attach the baseline's row-audit trigger to a table added after the baseline."""
    op.execute(f"DROP TRIGGER IF EXISTS audit_{table_name}_row ON {table_name}")
    op.execute(
        f"CREATE TRIGGER audit_{table_name}_row AFTER INSERT OR UPDATE OR DELETE ON {table_name} "
        "FOR EACH ROW EXECUTE FUNCTION audit_mutable_row()"
    )
