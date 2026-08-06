from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.operations_schemas import AuditLogFiltersResponse, AuditLogResponse
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.exceptions import InvalidRequestError
from app.infrastructure.database.models import AuditLog, User
from app.domain.access import PERM_AUDIT_READ

router = APIRouter(prefix="/operations", tags=["operations"])


def _redact_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        return snapshot
    result = dict(snapshot)
    result.pop("password_hash", None)
    return result


@router.get("/audit-log-filters", response_model=AuditLogFiltersResponse)
def get_audit_log_filters(
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_AUDIT_READ)),
) -> AuditLogFiltersResponse:
    tables = list(
        session.scalars(select(AuditLog.table_name).distinct().order_by(AuditLog.table_name)).all()
    )
    actions = list(
        session.scalars(select(AuditLog.action).distinct().order_by(AuditLog.action)).all()
    )
    operators = session.execute(
        select(User.id, User.real_name)
        .join(AuditLog, AuditLog.operator_id == User.id)
        .distinct()
        .order_by(User.real_name, User.id)
    ).all()
    return AuditLogFiltersResponse(
        tables=tables,
        actions=actions,
        operators=[{"id": operator_id, "name": name} for operator_id, name in operators],
    )


@router.get("/audit-logs", response_model=PageResponse[AuditLogResponse])
def list_audit_logs(
    table_name: str | None = Query(default=None, max_length=63),
    operator_id: UUID | None = None,
    action: str | None = Query(default=None, max_length=10),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_AUDIT_READ)),
) -> PageResponse[AuditLogResponse]:
    if created_from is not None and created_to is not None and created_from > created_to:
        raise InvalidRequestError("Audit date range start must not be after its end.")
    query = select(AuditLog, User.real_name.label("operator_name")).join(User, User.id == AuditLog.operator_id)
    if table_name is not None:
        query = query.where(AuditLog.table_name == table_name)
    if operator_id is not None:
        query = query.where(AuditLog.operator_id == operator_id)
    if action is not None:
        query = query.where(AuditLog.action == action.upper())
    if created_from is not None:
        query = query.where(AuditLog.created_at >= created_from)
    if created_to is not None:
        query = query.where(AuditLog.created_at <= created_to)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    ordering = (
        (AuditLog.created_at.asc(), AuditLog.id.asc())
        if order == "asc"
        else (AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    rows = session.execute(
        query.order_by(*ordering).offset((page - 1) * page_size).limit(page_size)
    ).all()
    items = [
        AuditLogResponse(
            id=audit.id,
            table_name=audit.table_name,
            record_id=audit.record_id,
            action=audit.action,
            before_data=_redact_snapshot(audit.before_data),
            after_data=_redact_snapshot(audit.after_data),
            operator_id=audit.operator_id,
            operator_name=operator_name,
            request_id=audit.request_id,
            created_at=audit.created_at,
        )
        for audit, operator_name in rows
    ]
    return PageResponse(items=items, total=total, page=page, page_size=page_size)
