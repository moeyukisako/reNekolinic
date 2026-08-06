from uuid import UUID

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.payment_schemas import PaymentCreateRequest, PaymentResponse
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.prescriptions import PrescriptionStatus
from app.domain.access import PERM_PAYMENT_CREATE, PERM_PAYMENT_READ
from app.infrastructure.database.models import PaymentOrder, Prescription, User
from app.domain.exceptions import DuplicatePaymentOrderError, InvalidRequestError, InvalidStateTransitionError, ResourceNotFoundError

router = APIRouter(prefix="/prescriptions", tags=["payments"])
payment_orders_router = APIRouter(prefix="/payments", tags=["payments"])


def _payment_response(session: Session, order: PaymentOrder) -> dict:
    operator_name = session.scalar(select(User.real_name).where(User.id == order.operator_id))
    return {**PaymentResponse.model_validate(order).model_dump(), "operator_name": operator_name}


@payment_orders_router.get("", response_model=PageResponse[PaymentResponse])
def list_payments(
    prescription_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _user=Depends(require_permission(PERM_PAYMENT_READ)),
) -> PageResponse[PaymentResponse]:
    query = select(PaymentOrder).order_by(PaymentOrder.paid_at.desc(), PaymentOrder.id.desc())
    if prescription_id is not None:
        query = query.where(PaymentOrder.prescription_id == prescription_id)
    if status_filter is not None:
        query = query.where(PaymentOrder.status == status_filter)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    operator_ids = {item.operator_id for item in items}
    operator_names = dict(session.execute(select(User.id, User.real_name).where(User.id.in_(operator_ids))).all()) if operator_ids else {}
    return PageResponse(items=[{**PaymentResponse.model_validate(item).model_dump(), "operator_name": operator_names.get(item.operator_id)} for item in items], total=total, page=page, page_size=page_size)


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
    order = PaymentOrder(order_no=payload.order_no, prescription_id=prescription_id, amount=payload.amount, channel=payload.channel, operator_id=current_operator.id)
    session.add(order)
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
    session.commit()
    session.refresh(order)
    return _payment_response(session, order)
