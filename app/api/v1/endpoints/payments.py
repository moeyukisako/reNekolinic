from uuid import UUID

from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.payment_schemas import PaymentCreateRequest, PaymentResponse
from app.api.schemas.return_schemas import PaymentRefundOrderResponse, RefundRejectionRequest
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.prescriptions import PrescriptionStatus
from app.domain.access import PERM_PAYMENT_CREATE, PERM_PAYMENT_READ
from app.infrastructure.database.models import InventoryBatch, InventoryTransaction, Patient, PatientReturn, PatientReturnItem, PaymentOrder, PaymentRefundOrder, Prescription, PrescriptionItem, User, WorkflowTask
from app.application.workflow_service import create_task, notify_event, record_event, resolve_tasks_for_aggregate
from app.domain.exceptions import DuplicatePaymentOrderError, InvalidRequestError, InvalidStateTransitionError, ResourceNotFoundError
from app.api.v1.endpoints.prescriptions import _order_aggregate_type, _reserve_inventory

router = APIRouter(prefix="/prescriptions", tags=["payments"])
payment_orders_router = APIRouter(prefix="/payments", tags=["payments"])


def _payment_response(session: Session, order: PaymentOrder) -> dict:
    operator_name = session.scalar(select(User.real_name).where(User.id == order.operator_id))
    prescription = session.get(Prescription, order.prescription_id)
    patient_name = session.scalar(select(Patient.name).where(Patient.id == prescription.patient_id)) if prescription and prescription.patient_id else None
    return {
        **PaymentResponse.model_validate(order).model_dump(),
        "operator_name": operator_name,
        "order_type": prescription.order_type if prescription else "PRESCRIPTION",
        "prescription_no": prescription.prescription_no if prescription else None,
        "patient_name": patient_name,
    }


@payment_orders_router.get("", response_model=PageResponse[PaymentResponse])
def list_payments(
    search: str | None = Query(default=None, max_length=100),
    prescription_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _user=Depends(require_permission(PERM_PAYMENT_READ)),
) -> PageResponse[PaymentResponse]:
    query = select(PaymentOrder).order_by(PaymentOrder.paid_at.desc(), PaymentOrder.id.desc())
    if search:
        pattern = f"%{search}%"
        try:
            search_uuid = UUID(search.strip())
        except ValueError:
            search_uuid = None
        query = query.where(or_(PaymentOrder.order_no.ilike(pattern), PaymentOrder.platform_order_no.ilike(pattern), (PaymentOrder.id == search_uuid) if search_uuid else False, (PaymentOrder.prescription_id == search_uuid) if search_uuid else False))
    if prescription_id is not None:
        query = query.where(PaymentOrder.prescription_id == prescription_id)
    if status_filter is not None:
        query = query.where(PaymentOrder.status == status_filter)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    return PageResponse(items=[_payment_response(session, item) for item in items], total=total, page=page, page_size=page_size)


@payment_orders_router.get("/refunds", response_model=PageResponse[PaymentRefundOrderResponse])
def list_refunds(
    prescription_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _user=Depends(require_permission(PERM_PAYMENT_READ)),
) -> PageResponse[PaymentRefundOrderResponse]:
    query = select(PaymentRefundOrder).order_by(PaymentRefundOrder.created_at.desc(), PaymentRefundOrder.id.desc())
    if prescription_id is not None:
        query = query.where(PaymentRefundOrder.prescription_id == prescription_id)
    if status_filter is not None:
        query = query.where(PaymentRefundOrder.status == status_filter)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    operator_ids = {row.operator_id for row in rows}
    names = dict(session.execute(select(User.id, User.real_name).where(User.id.in_(operator_ids))).all()) if operator_ids else {}
    items = [
        {
            **PaymentRefundOrderResponse.model_validate(row).model_dump(),
            "operator_name": names.get(row.operator_id),
        }
        for row in rows
    ]
    return PageResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/{prescription_id}/payments", response_model=PaymentResponse)
def get_payment(prescription_id: UUID, session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_PAYMENT_READ))) -> PaymentOrder:
    order = session.scalar(select(PaymentOrder).where(PaymentOrder.prescription_id == prescription_id))
    if order is None:
        raise ResourceNotFoundError("Payment order does not exist.")
    return _payment_response(session, order)


@router.post("/{prescription_id}/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def create_payment(prescription_id: UUID, payload: PaymentCreateRequest, session: Session = Depends(get_database_session), current_operator=Depends(require_permission(PERM_PAYMENT_CREATE))) -> PaymentOrder:
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.status != PrescriptionStatus.CONFIRMED.value:
        raise InvalidStateTransitionError("Only a confirmed prescription can be paid.")
    if payload.amount != prescription.total_amount:
        raise InvalidRequestError("Payment amount must equal the prescription total.")
    existing = session.scalar(select(PaymentOrder).where(PaymentOrder.prescription_id == prescription_id).with_for_update())
    if existing is not None:
        raise InvalidStateTransitionError("A payment order already exists for this prescription.")
    channel = payload.channel.strip().upper()
    if channel != "CASH" and not payload.platform_order_no:
        raise InvalidRequestError("A platform order number is required for non-cash payments.")
    if channel == "CASH" and payload.platform_order_no:
        raise InvalidRequestError("Cash payments must not include a platform order number.")
    order = PaymentOrder(
        order_no=payload.order_no or f"PAY-{uuid4().hex[:16].upper()}",
        prescription_id=prescription_id,
        amount=payload.amount,
        channel=channel,
        platform_order_no=payload.platform_order_no,
        operator_id=current_operator.id,
    )
    session.add(order)
    session.flush()
    event = record_event(session, event_type="payment.pending", aggregate_type="payment", aggregate_id=order.id, operator_id=current_operator.id, payload={"prescription_id": str(prescription_id), "amount": str(order.amount)}, dedupe_key=f"payment.pending:{order.id}")
    source_aggregate_type = "retail_order" if prescription.order_type == "RETAIL" else "prescription"
    resolve_tasks_for_aggregate(session, source_aggregate_type, prescription_id, task_types={"PAYMENT_REQUIRED"}, note="Payment order registered")
    create_task(session, event, task_type="PAYMENT_CONFIRM_PENDING", audience_role="nurse", priority=70, dedupe_key=f"PAYMENT_CONFIRM:{order.id}")
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise DuplicatePaymentOrderError("Payment order already exists for this prescription or order number.") from error
    session.refresh(order)
    return _payment_response(session, order)


@payment_orders_router.post("/{payment_id}/confirm", response_model=PaymentResponse)
def confirm_payment(
    payment_id: UUID,
    session: Session = Depends(get_database_session),
    current_operator=Depends(require_permission(PERM_PAYMENT_CREATE)),
) -> PaymentOrder:
    order = session.scalar(select(PaymentOrder).where(PaymentOrder.id == payment_id).with_for_update())
    if order is None:
        raise ResourceNotFoundError("Payment order does not exist.")
    if order.status != "PENDING":
        raise InvalidStateTransitionError("Only pending payment orders can be confirmed.")
    prescription = session.scalar(select(Prescription).where(Prescription.id == order.prescription_id).with_for_update())
    if prescription is None or prescription.status != PrescriptionStatus.CONFIRMED.value:
        raise InvalidStateTransitionError("Only a confirmed prescription can be paid.")
    order.status = "PAID"
    order.paid_at = datetime.now(timezone.utc)
    prescription.status = PrescriptionStatus.PAID.value
    event = record_event(session, event_type="payment.confirmed", aggregate_type="payment", aggregate_id=order.id, operator_id=current_operator.id, payload={"prescription_id": str(prescription.id)}, dedupe_key=f"payment.confirmed:{order.id}")
    resolve_tasks_for_aggregate(session, "payment", order.id, task_types={"PAYMENT_CONFIRM_PENDING"}, note="Payment confirmed")
    source_aggregate_type = "retail_order" if prescription.order_type == "RETAIL" else "prescription"
    paid_event_type = "retail_order.paid" if source_aggregate_type == "retail_order" else "prescription.paid"
    dispense_event = record_event(session, event_type=paid_event_type, aggregate_type=source_aggregate_type, aggregate_id=prescription.id, operator_id=current_operator.id, payload={"payment_id": str(order.id)}, dedupe_key=f"{paid_event_type}:{prescription.id}")
    create_task(session, dispense_event, task_type="DISPENSE_PENDING", audience_role="nurse", priority=80, dedupe_key=f"DISPENSE:{prescription.id}")
    notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "payment", "aggregate_id": str(order.id)})
    notify_event(session, dispense_event, {"event_type": dispense_event.event_type, "aggregate_type": source_aggregate_type, "aggregate_id": str(prescription.id)})
    session.commit()
    session.refresh(order)
    return _payment_response(session, order)


@payment_orders_router.post("/refunds/{refund_id}/confirm", response_model=PaymentRefundOrderResponse)
def confirm_refund(
    refund_id: UUID,
    session: Session = Depends(get_database_session),
    current_operator=Depends(require_permission(PERM_PAYMENT_CREATE)),
) -> PaymentRefundOrder:
    refund = session.scalar(select(PaymentRefundOrder).where(PaymentRefundOrder.id == refund_id).with_for_update())
    if refund is None:
        raise ResourceNotFoundError("Refund order does not exist.")
    if refund.status != "PENDING":
        raise InvalidStateTransitionError("Only pending refund orders can be confirmed.")
    refund.status = "COMPLETED"
    event = record_event(session, event_type="refund.confirmed", aggregate_type="refund", aggregate_id=refund.id, operator_id=current_operator.id, payload={"prescription_id": str(refund.prescription_id)}, dedupe_key=f"refund.confirmed:{refund.id}")
    resolve_tasks_for_aggregate(session, "refund", refund.id, task_types={"REFUND_CONFIRM_PENDING"}, note="Refund confirmed")
    notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "refund", "aggregate_id": str(refund.id)})
    session.commit()
    session.refresh(refund)
    return refund


@payment_orders_router.post("/refunds/{refund_id}/reject", response_model=PaymentRefundOrderResponse)
def reject_refund(
    refund_id: UUID,
    payload: RefundRejectionRequest,
    session: Session = Depends(get_database_session),
    current_operator=Depends(require_permission(PERM_PAYMENT_CREATE)),
) -> PaymentRefundOrder:
    refund = session.scalar(select(PaymentRefundOrder).where(PaymentRefundOrder.id == refund_id).with_for_update())
    if refund is None:
        raise ResourceNotFoundError("Refund order does not exist.")
    if refund.status != "PENDING":
        raise InvalidStateTransitionError("Only pending refund orders can be rejected.")
    prescription = session.scalar(select(Prescription).where(Prescription.id == refund.prescription_id).with_for_update())
    if prescription is None:
        raise ResourceNotFoundError("The source order does not exist.")
    try:
        if refund.refund_type == "PRE_DISPENSE":
            if prescription.status != PrescriptionStatus.CANCELLED.value:
                raise InvalidStateTransitionError("The pre-dispense refund source order is no longer cancelled.")
            items = list(session.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id).order_by(PrescriptionItem.id)).all())
            _reserve_inventory(session, prescription, items)
            prescription.status = PrescriptionStatus.PAID.value
            prescription.cancellation_reason = None
            aggregate_type = _order_aggregate_type(prescription)
            event_type = "retail_order.refund_rejected" if aggregate_type == "retail_order" else "prescription.refund_rejected"
            event = record_event(session, event_type=event_type, aggregate_type=aggregate_type, aggregate_id=prescription.id, operator_id=current_operator.id, payload={"refund_id": str(refund.id), "reason": payload.reason}, dedupe_key=f"{event_type}:{refund.id}")
            task = session.scalar(select(WorkflowTask).where(WorkflowTask.aggregate_type == aggregate_type, WorkflowTask.aggregate_id == prescription.id, WorkflowTask.task_type == "DISPENSE_PENDING").with_for_update())
            if task is not None:
                task.status = "OPEN"
                task.event_id = event.id
                task.assignee_id = None
                task.claimed_at = None
                task.resolved_at = None
                task.resolution_note = None
            else:
                create_task(session, event, task_type="DISPENSE_PENDING", audience_role="nurse", priority=80, dedupe_key=f"DISPENSE:{prescription.id}")
        elif refund.refund_type == "MEDICATION_RETURN":
            return_order = session.scalar(select(PatientReturn).where(PatientReturn.id == refund.patient_return_id).with_for_update()) if refund.patient_return_id else None
            if return_order is None or return_order.status != "COMPLETED":
                raise InvalidStateTransitionError("The medication return is no longer available for rejection.")
            return_items = list(session.scalars(select(PatientReturnItem).where(PatientReturnItem.return_id == return_order.id).order_by(PatientReturnItem.batch_id, PatientReturnItem.id)).all())
            batch_ids = sorted({item.batch_id for item in return_items if item.batch_id is not None}, key=str)
            batches = {batch.id: batch for batch in session.scalars(select(InventoryBatch).where(InventoryBatch.id.in_(batch_ids)).order_by(InventoryBatch.id).with_for_update()).all()} if batch_ids else {}
            for item in return_items:
                if item.action != "RESTOCK":
                    continue
                batch = batches.get(item.batch_id)
                if batch is None or batch.available_quantity_min < item.quantity_min_unit + batch.reserved_quantity_min:
                    raise InvalidStateTransitionError("The returned stock has already been consumed and cannot be restored safely.")
                batch.available_quantity_min -= item.quantity_min_unit
                session.add(InventoryTransaction(batch_id=batch.id, transaction_type="ADJUSTMENT", quantity_delta_min_unit=-item.quantity_min_unit, source_type="REFUND_REJECTION", source_id=refund.id, operator_id=current_operator.id, reason=payload.reason))
            return_order.status = "VOID"
            event = record_event(session, event_type="refund.rejected", aggregate_type="refund", aggregate_id=refund.id, operator_id=current_operator.id, payload={"prescription_id": str(prescription.id), "reason": payload.reason}, dedupe_key=f"refund.rejected:{refund.id}")
        else:
            raise InvalidRequestError("Unsupported refund type.")
        resolve_tasks_for_aggregate(session, "refund", refund.id, task_types={"REFUND_CONFIRM_PENDING"}, note=f"Refund rejected: {payload.reason}")
        notify_event(session, event, {"event_type": event.event_type, "aggregate_type": event.aggregate_type, "aggregate_id": str(event.aggregate_id)})
        refund.status = "VOID"
        refund.reason = f"Rejected: {payload.reason}"[:500]
        session.commit()
        session.refresh(refund)
        return refund
    except Exception:
        session.rollback()
        raise
