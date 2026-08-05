from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.operations_schemas import AuditLogResponse
from app.api.schemas.pagination_schemas import PageResponse
from app.infrastructure.database.models import AuditLog
from app.domain.access import PERM_SYSTEM_CONFIG

router = APIRouter(prefix="/operations", tags=["operations"])


def _redact_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        return snapshot
    result = dict(snapshot)
    result.pop("password_hash", None)
    return result


@router.get("/audit-logs", response_model=PageResponse[AuditLogResponse])
def list_audit_logs(table_name: str | None = Query(default=None, max_length=63), operator_id: UUID | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), admin=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> PageResponse[AuditLogResponse]:
    query = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    if table_name is not None:
        query = query.where(AuditLog.table_name == table_name)
    if operator_id is not None:
        query = query.where(AuditLog.operator_id == operator_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    for row in rows:
        row.before_data = _redact_snapshot(row.before_data)
        row.after_data = _redact_snapshot(row.after_data)
    return PageResponse(items=rows, total=total, page=page, page_size=page_size)
