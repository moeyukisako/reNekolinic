import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.pagination_schemas import PageResponse
from app.api.schemas.workflow_schemas import WorkflowTaskActionRequest, WorkflowTaskResponse
from app.application.workflow_hub import workflow_hub
from app.application.workflow_service import notify_event, record_event
from app.domain.access import PERM_WORKFLOW_CLAIM, PERM_WORKFLOW_READ, PERM_WORKFLOW_RESOLVE
from app.domain.exceptions import ResourceNotFoundError, WorkflowTaskConflictError
from app.infrastructure.database.models import Patient, PaymentOrder, PaymentRefundOrder, Prescription, SupplierReturn, PurchaseReceipt, User, WorkflowTask

router = APIRouter(prefix="/workflow", tags=["workflow"])


def _scope(query, user: User):
    if user.role == "admin":
        return query
    return query.where(or_(WorkflowTask.audience_role == user.role, WorkflowTask.audience_role == "all", WorkflowTask.assignee_id == user.id))


def _context(session: Session, task: WorkflowTask) -> dict:
    if task.aggregate_type == "prescription":
        row = session.execute(select(Prescription.prescription_no, Patient.name).join(Patient, Patient.id == Prescription.patient_id).where(Prescription.id == task.aggregate_id)).first()
        return {"prescription_no": row[0], "patient_name": row[1]} if row else {}
    if task.aggregate_type == "retail_order":
        row = session.execute(select(Prescription.prescription_no).where(Prescription.id == task.aggregate_id, Prescription.order_type == "RETAIL")).first()
        return {"retail_order_no": row[0]} if row else {}
    if task.aggregate_type == "payment":
        row = session.execute(select(PaymentOrder.order_no, PaymentOrder.prescription_id, Prescription.prescription_no, Patient.name).join(Prescription, Prescription.id == PaymentOrder.prescription_id).outerjoin(Patient, Patient.id == Prescription.patient_id).where(PaymentOrder.id == task.aggregate_id)).first()
        return {"order_no": row[0], "prescription_id": str(row[1]), "prescription_no": row[2], "patient_name": row[3]} if row else {}
    if task.aggregate_type == "refund":
        row = session.execute(select(PaymentRefundOrder.refund_no, PaymentRefundOrder.prescription_id, PaymentRefundOrder.original_payment_id, Prescription.prescription_no, Patient.name).join(Prescription, Prescription.id == PaymentRefundOrder.prescription_id).join(Patient, Patient.id == Prescription.patient_id).where(PaymentRefundOrder.id == task.aggregate_id)).first()
        return {"refund_no": row[0], "prescription_id": str(row[1]), "original_payment_id": str(row[2]), "prescription_no": row[3], "patient_name": row[4]} if row else {}
    if task.aggregate_type == "supplier_return":
        row = session.execute(select(SupplierReturn.return_no, PurchaseReceipt.receipt_no).join(PurchaseReceipt, PurchaseReceipt.id == SupplierReturn.receipt_id).where(SupplierReturn.id == task.aggregate_id)).first()
        return {"return_no": row[0], "receipt_no": row[1]} if row else {}
    return {}


def _response(session: Session, task: WorkflowTask) -> WorkflowTaskResponse:
    assignee_name = session.scalar(select(User.real_name).where(User.id == task.assignee_id)) if task.assignee_id else None
    return WorkflowTaskResponse.model_validate({**{column.name: getattr(task, column.name) for column in task.__table__.columns}, "assignee_name": assignee_name, "context": _context(session, task)})


@router.get("/tasks", response_model=PageResponse[WorkflowTaskResponse])
def list_tasks(status_filter: list[str] | None = Query(default=None, alias="status"), task_type: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100), session: Session = Depends(get_database_session), user: User = Depends(require_permission(PERM_WORKFLOW_READ))):
    query = _scope(select(WorkflowTask), user)
    statuses = status_filter or ["OPEN", "CLAIMED"]
    query = query.where(WorkflowTask.status.in_(statuses))
    if task_type:
        query = query.where(WorkflowTask.task_type == task_type)
    query = query.order_by(WorkflowTask.priority.desc(), WorkflowTask.due_at.asc().nullslast(), WorkflowTask.created_at.asc())
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return PageResponse(items=[_response(session, row) for row in rows], total=total, page=page, page_size=page_size)


@router.get("/tasks/{task_id}", response_model=WorkflowTaskResponse)
def get_task(task_id: UUID, session: Session = Depends(get_database_session), user: User = Depends(require_permission(PERM_WORKFLOW_READ))):
    task = session.scalar(_scope(select(WorkflowTask).where(WorkflowTask.id == task_id), user))
    if task is None:
        raise ResourceNotFoundError("Workflow task does not exist or is not accessible.")
    return _response(session, task)


@router.post("/tasks/{task_id}/claim", response_model=WorkflowTaskResponse)
def claim_task(task_id: UUID, session: Session = Depends(get_database_session), user: User = Depends(require_permission(PERM_WORKFLOW_CLAIM))):
    conditions = [WorkflowTask.id == task_id, WorkflowTask.status == "OPEN"]
    if user.role != "admin":
        conditions.append(WorkflowTask.audience_role.in_([user.role, "all"]))
    result = session.execute(update(WorkflowTask).where(*conditions).values(status="CLAIMED", assignee_id=user.id, claimed_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc)))
    if not result.rowcount:
        exists = session.scalar(select(WorkflowTask.id).where(WorkflowTask.id == task_id))
        if exists is None:
            raise ResourceNotFoundError("Workflow task does not exist.")
        raise WorkflowTaskConflictError("This task has already been claimed or resolved.")
    session.commit()
    task = session.get(WorkflowTask, task_id)
    return _response(session, task)


def _finish(task_id: UUID, target_status: str, payload: WorkflowTaskActionRequest, session: Session, user: User) -> WorkflowTaskResponse:
    conditions = [WorkflowTask.id == task_id, WorkflowTask.status.in_(["OPEN", "CLAIMED"])]
    if user.role != "admin":
        conditions.append(or_(WorkflowTask.assignee_id == user.id, WorkflowTask.assignee_id.is_(None)))
    result = session.execute(update(WorkflowTask).where(*conditions).values(status=target_status, resolved_at=datetime.now(timezone.utc), resolution_note=payload.note, updated_at=datetime.now(timezone.utc)))
    if not result.rowcount:
        if session.scalar(select(WorkflowTask.id).where(WorkflowTask.id == task_id)) is None:
            raise ResourceNotFoundError("Workflow task does not exist.")
        raise WorkflowTaskConflictError("This task is no longer available for this operation.")
    task = session.get(WorkflowTask, task_id)
    event = record_event(session, event_type=f"workflow.task.{target_status.lower()}", aggregate_type="workflow_task", aggregate_id=task_id, operator_id=user.id, payload={"task_id": str(task_id)}, dedupe_key=f"workflow.task.{target_status.lower()}:{task_id}")
    notify_event(session, event, {"event_type": event.event_type, "task_id": str(task_id), "status": target_status})
    session.commit()
    return _response(session, task)


@router.post("/tasks/{task_id}/resolve", response_model=WorkflowTaskResponse)
def resolve_task(task_id: UUID, payload: WorkflowTaskActionRequest, session: Session = Depends(get_database_session), user: User = Depends(require_permission(PERM_WORKFLOW_RESOLVE))):
    return _finish(task_id, "RESOLVED", payload, session, user)


@router.post("/tasks/{task_id}/cancel", response_model=WorkflowTaskResponse)
def cancel_task(task_id: UUID, payload: WorkflowTaskActionRequest, session: Session = Depends(get_database_session), user: User = Depends(require_permission(PERM_WORKFLOW_RESOLVE))):
    return _finish(task_id, "CANCELLED", payload, session, user)


@router.get("/stream")
async def workflow_stream(request: Request, _user: User = Depends(require_permission(PERM_WORKFLOW_READ))):
    queue = await workflow_hub.subscribe()
    async def events() -> AsyncIterator[str]:
        try:
            yield "event: ready\ndata: {}\n\n"
            while not await request.is_disconnected():
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=20)
                    import json
                    yield f"event: workflow\ndata: {json.dumps(message, ensure_ascii=False, default=str)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            await workflow_hub.unsubscribe(queue)
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})
