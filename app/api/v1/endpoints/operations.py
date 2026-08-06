from datetime import datetime, timedelta, timezone
import csv
import io
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, delete, exists, func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.operations_schemas import AuditLogFiltersResponse, AuditLogResponse, AuditOperationResponse
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.exceptions import InvalidRequestError
from app.infrastructure.database.models import AuditLog, User, WorkflowEvent
from app.shared.ids import uuid7
from app.domain.access import PERM_AUDIT_READ

router = APIRouter(prefix="/operations", tags=["operations"])


def _redact_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        return snapshot
    result = dict(snapshot)
    for sensitive_key in ("password_hash", "phone", "id_card"):
        result.pop(sensitive_key, None)
    return result


def _purge_expired_audits(session: Session) -> None:
    session.execute(delete(AuditLog).where(AuditLog.created_at < datetime.now(timezone.utc) - timedelta(days=365)))
    _backfill_operation_headers(session)
    session.commit()


def _backfill_operation_headers(session: Session) -> None:
    """Group legacy trigger rows that predate event-aware audit linking."""
    orphan_rows = session.execute(
        select(AuditLog).where(AuditLog.event_id.is_(None)).order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
    ).scalars().all()
    groups: dict[str, list[AuditLog]] = {}
    for row in orphan_rows:
        key = f"request:{row.request_id}" if row.request_id else f"audit:{row.id}"
        groups.setdefault(key, []).append(row)
    for key, rows in groups.items():
        first = rows[0]
        event = WorkflowEvent(
            id=uuid7(), event_type="database.operation", aggregate_type=first.table_name,
            aggregate_id=first.record_id, operator_id=first.operator_id, request_id=first.request_id,
            payload={"summary": "Database operation", "operation_type": first.action, "detail_count": len(rows)},
            dedupe_key=f"audit-operation:{key}",
        )
        session.add(event)
        session.flush()
        session.execute(
            AuditLog.__table__.update()
            .where(AuditLog.id.in_([row.id for row in rows]))
            .values(event_id=event.id)
        )


@router.get("/audit-log-filters", response_model=AuditLogFiltersResponse)
def get_audit_log_filters(
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_AUDIT_READ)),
) -> AuditLogFiltersResponse:
    _purge_expired_audits(session)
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
    _purge_expired_audits(session)
    if created_from is not None and created_to is not None and created_from > created_to:
        raise InvalidRequestError("Audit date range start must not be after its end.")
    retention_start = datetime.now(timezone.utc) - timedelta(days=365)
    query = select(AuditLog, User.real_name.label("operator_name")).join(User, User.id == AuditLog.operator_id)
    # Audit data is intentionally limited to the one-year retention window.
    query = query.where(AuditLog.created_at >= retention_start)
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
            event_id=audit.event_id,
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


@router.get("/audit-operations", response_model=PageResponse[AuditOperationResponse])
def list_audit_operations(
    table_name: str | None = Query(default=None, max_length=63),
    operator_id: UUID | None = None,
    action: str | None = Query(default=None, max_length=10),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(40, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_AUDIT_READ)),
) -> PageResponse[AuditOperationResponse]:
    """List business-operation Headers; row-level audit details are loaded on demand."""
    _purge_expired_audits(session)
    if created_from is not None and created_to is not None and created_from > created_to:
        raise InvalidRequestError("Audit date range start must not be after its end.")
    detail_filter = select(AuditLog.id).where(AuditLog.event_id == WorkflowEvent.id)
    if table_name is not None:
        detail_filter = detail_filter.where(AuditLog.table_name == table_name)
    if action is not None:
        detail_filter = detail_filter.where(AuditLog.action == action.upper())
    query = select(WorkflowEvent, User.real_name.label("operator_name"), func.count(AuditLog.id).label("detail_count")).outerjoin(User, User.id == WorkflowEvent.operator_id).outerjoin(AuditLog, AuditLog.event_id == WorkflowEvent.id)
    query = query.group_by(WorkflowEvent.id, User.real_name)
    if table_name is not None or action is not None:
        query = query.where(exists(detail_filter))
    if operator_id is not None:
        query = query.where(WorkflowEvent.operator_id == operator_id)
    retention_start = datetime.now(timezone.utc) - timedelta(days=365)
    query = query.where(WorkflowEvent.occurred_at >= retention_start)
    if created_from is not None:
        query = query.where(WorkflowEvent.occurred_at >= created_from)
    if created_to is not None:
        query = query.where(WorkflowEvent.occurred_at <= created_to)
    total_query = select(func.count()).select_from(query.subquery())
    total = session.scalar(total_query) or 0
    ordering = (WorkflowEvent.occurred_at.asc(), WorkflowEvent.id.asc()) if order == "asc" else (WorkflowEvent.occurred_at.desc(), WorkflowEvent.id.desc())
    rows = session.execute(query.order_by(*ordering).offset((page - 1) * page_size).limit(page_size)).all()
    items = [
        AuditOperationResponse(
            id=event.id, event_type=event.event_type, aggregate_type=event.aggregate_type,
            aggregate_id=event.aggregate_id, operator_id=event.operator_id, operator_name=operator_name,
            request_id=event.request_id, payload=_redact_snapshot(event.payload) or {}, occurred_at=event.occurred_at,
            detail_count=detail_count,
        )
        for event, operator_name, detail_count in rows
    ]
    return PageResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/audit-operations/{event_id}/details", response_model=list[AuditLogResponse])
def list_audit_operation_details(
    event_id: UUID,
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_AUDIT_READ)),
) -> list[AuditLogResponse]:
    """Load the row-level details for one business operation Header."""
    rows = session.execute(
        select(AuditLog, User.real_name.label("operator_name"))
        .join(User, User.id == AuditLog.operator_id)
        .where(AuditLog.event_id == event_id)
        .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
    ).all()
    return [
        AuditLogResponse(
            id=audit.id, event_id=audit.event_id, table_name=audit.table_name, record_id=audit.record_id,
            action=audit.action, before_data=_redact_snapshot(audit.before_data), after_data=_redact_snapshot(audit.after_data),
            operator_id=audit.operator_id, operator_name=operator_name, request_id=audit.request_id, created_at=audit.created_at,
        )
        for audit, operator_name in rows
    ]


@router.get("/audit-logs/export")
def export_audit_logs(
    table_name: str | None = Query(default=None, max_length=63),
    operator_id: UUID | None = None,
    action: str | None = Query(default=None, max_length=10),
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    order: Literal["asc", "desc"] = "desc",
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_AUDIT_READ)),
) -> StreamingResponse:
    """Export the retained audit history as UTF-8 CSV for administrative review."""
    _purge_expired_audits(session)
    if created_from is not None and created_to is not None and created_from > created_to:
        raise InvalidRequestError("Audit date range start must not be after its end.")
    retention_start = datetime.now(timezone.utc) - timedelta(days=365)
    query = select(AuditLog, User.real_name.label("operator_name"), WorkflowEvent.event_type).join(User, User.id == AuditLog.operator_id).outerjoin(WorkflowEvent, WorkflowEvent.id == AuditLog.event_id)
    query = query.where(AuditLog.created_at >= retention_start)
    if table_name is not None:
        query = query.where(AuditLog.table_name == table_name)
    if operator_id is not None:
        query = query.where(AuditLog.operator_id == operator_id)
    if action is not None:
        query = query.where(AuditLog.action == action.upper())
    if created_from is not None:
        query = query.where(AuditLog.created_at >= max(created_from, retention_start))
    if created_to is not None:
        query = query.where(AuditLog.created_at <= created_to)
    ordering = (AuditLog.created_at.asc(), AuditLog.id.asc()) if order == "asc" else (AuditLog.created_at.desc(), AuditLog.id.desc())
    rows = session.execute(query.order_by(*ordering)).all()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("id", "event_id", "event_type", "created_at", "table_name", "record_id", "action", "operator_id", "operator_name", "request_id", "before_data", "after_data"))
    for audit, operator_name, event_type in rows:
        writer.writerow((
            str(audit.id), str(audit.event_id) if audit.event_id else "", event_type or "", audit.created_at.isoformat(), audit.table_name, str(audit.record_id), audit.action,
            str(audit.operator_id), operator_name or "", audit.request_id or "",
            json.dumps(_redact_snapshot(audit.before_data), ensure_ascii=False, sort_keys=True) if audit.before_data else "",
            json.dumps(_redact_snapshot(audit.after_data), ensure_ascii=False, sort_keys=True) if audit.after_data else "",
        ))
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue().encode("utf-8-sig")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=nekolinic-audit.csv"},
    )
