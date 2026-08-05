from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_database_session, require_nurse_or_admin
from app.api.schemas.payment_schemas import PaymentCreateRequest, PaymentResponse
from app.domain.prescriptions import PrescriptionStatus
from app.infrastructure.database.models import PaymentOrder, Prescription

router = APIRouter(prefix="/prescriptions", tags=["payments"])


@router.get("/{prescription_id}/payments", response_model=PaymentResponse)
def get_payment(prescription_id: UUID, session: Session = Depends(get_database_session), user=Depends(get_current_user)) -> PaymentOrder:
    order = session.scalar(select(PaymentOrder).where(PaymentOrder.prescription_id == prescription_id))
    if order is None:
        from app.domain.exceptions import InvalidRequestError
        raise InvalidRequestError("Payment order does not exist.")
    return order


@router.post("/{prescription_id}/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def create_payment(prescription_id: UUID, payload: PaymentCreateRequest, session: Session = Depends(get_database_session), operator=Depends(require_nurse_or_admin)) -> PaymentOrder:
    session.execute(text("SELECT set_config('application.current_operator_id', :operator_id, true)"), {"operator_id": str(operator.id)})
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.status != PrescriptionStatus.CONFIRMED.value:
        from app.domain.exceptions import InvalidStateTransitionError
        raise InvalidStateTransitionError("Only a confirmed prescription can be paid.")
    if payload.amount != prescription.total_amount:
        from app.domain.exceptions import InvalidRequestError
        raise InvalidRequestError("Payment amount must equal the prescription total.")
    order = PaymentOrder(order_no=payload.order_no, prescription_id=prescription_id, amount=payload.amount, channel=payload.channel, operator_id=operator.id)
    prescription.status = PrescriptionStatus.PAID.value
    session.add(order)
    session.commit()
    session.refresh(order)
    return order