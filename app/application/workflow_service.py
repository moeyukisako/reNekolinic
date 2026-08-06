"""Transactional workflow event, task, and outbox helpers.

These functions deliberately do not commit.  Callers include them in the
same transaction as their business state transition.
"""
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.infrastructure.database.models import AuditLog, NotificationOutbox, WorkflowEvent, WorkflowTask
from app.shared.ids import uuid7

OPEN_TASK_STATUSES = ("OPEN", "CLAIMED")


def record_event(
    session: Session,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: UUID,
    operator_id: UUID | None,
    payload: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
    request_id: str | None = None,
) -> WorkflowEvent:
    key = dedupe_key or f"{event_type}:{aggregate_type}:{aggregate_id}"
    existing = session.scalar(select(WorkflowEvent).where(WorkflowEvent.dedupe_key == key))
    if existing is not None:
        return existing
    event_payload = dict(payload or {})
    event_payload.setdefault("summary", event_type)
    event_payload.setdefault("operation_type", event_type)
    event = WorkflowEvent(
        id=uuid7(), event_type=event_type, aggregate_type=aggregate_type,
        aggregate_id=aggregate_id, operator_id=operator_id,
        request_id=request_id, payload=event_payload, dedupe_key=key,
    )
    session.add(event)
    session.flush()
    # The database trigger records row-level details before the endpoint emits
    # its business event. Link all details from this request to the Header so
    # the audit UI can present one operation with expandable rows.
    current_request_id = request_id
    if not current_request_id:
        current_request_id = session.scalar(text("SELECT NULLIF(current_setting('application.request_id', true), '')"))
    if current_request_id:
        session.execute(
            update(AuditLog)
            .where(AuditLog.request_id == str(current_request_id), AuditLog.event_id.is_(None))
            .values(event_id=event.id)
        )
    return event


def create_task(
    session: Session,
    event: WorkflowEvent,
    *,
    task_type: str,
    audience_role: str,
    priority: int = 0,
    due_at: datetime | None = None,
    dedupe_key: str | None = None,
) -> WorkflowTask:
    key = dedupe_key or f"{task_type}:{event.aggregate_type}:{event.aggregate_id}"
    task = session.scalar(select(WorkflowTask).where(WorkflowTask.dedupe_key == key))
    if task is not None:
        return task
    task = WorkflowTask(
        event_id=event.id, task_type=task_type, aggregate_type=event.aggregate_type,
        aggregate_id=event.aggregate_id, status="OPEN", priority=priority,
        audience_role=audience_role, due_at=due_at, dedupe_key=key,
    )
    session.add(task)
    session.flush()
    session.add(NotificationOutbox(
        event_id=event.id, task_id=task.id, channel="SSE", status="PENDING",
        payload={"event_type": event.event_type, "task_id": str(task.id), "task_type": task.task_type,
                 "aggregate_type": task.aggregate_type, "aggregate_id": str(task.aggregate_id)},
    ))
    return task


def notify_event(session: Session, event: WorkflowEvent, payload: dict[str, Any] | None = None) -> NotificationOutbox:
    """Emit an event notification even when no actionable task is created."""
    for pending in session.new:
        if isinstance(pending, NotificationOutbox) and pending.event_id == event.id and pending.channel == "SSE":
            return pending
    outbox = session.scalar(select(NotificationOutbox).where(NotificationOutbox.event_id == event.id, NotificationOutbox.channel == "SSE"))
    if outbox is not None:
        return outbox
    outbox = NotificationOutbox(event_id=event.id, channel="SSE", status="PENDING", payload=payload or {"event_type": event.event_type, "aggregate_id": str(event.aggregate_id)})
    session.add(outbox)
    session.flush()
    return outbox


def resolve_tasks_for_aggregate(session: Session, aggregate_type: str, aggregate_id: UUID, *, task_types: set[str] | None = None, note: str | None = None) -> int:
    stmt = update(WorkflowTask).where(
        WorkflowTask.aggregate_type == aggregate_type,
        WorkflowTask.aggregate_id == aggregate_id,
        WorkflowTask.status.in_(OPEN_TASK_STATUSES),
    ).values(status="RESOLVED", resolved_at=datetime.now().astimezone(), resolution_note=note)
    if task_types:
        stmt = stmt.where(WorkflowTask.task_type.in_(task_types))
    return session.execute(stmt).rowcount or 0


def cancel_tasks_for_aggregate(session: Session, aggregate_type: str, aggregate_id: UUID, *, note: str | None = None) -> int:
    return session.execute(update(WorkflowTask).where(
        WorkflowTask.aggregate_type == aggregate_type,
        WorkflowTask.aggregate_id == aggregate_id,
        WorkflowTask.status.in_(OPEN_TASK_STATUSES),
    ).values(status="CANCELLED", resolved_at=datetime.now().astimezone(), resolution_note=note)).rowcount or 0
