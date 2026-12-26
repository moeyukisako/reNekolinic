from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.exceptions import InvalidStateTransitionError, ResourceNotFoundError
from app.infrastructure.database.models import (
    InventoryBatch, InventoryTransaction, PatientReturn, PatientReturnItem,
    PaymentRefundOrder, Prescription,
)


def lock_refund(session: Session, refund_id: UUID) -> tuple[Prescription, PaymentRefundOrder]:
    # Source order first, matching the refund application lock order.
    source_id = session.scalar(select(PaymentRefundOrder.prescription_id).where(PaymentRefundOrder.id == refund_id))
    if source_id is None:
        raise ResourceNotFoundError("Refund order does not exist.")
    order = session.get(Prescription, source_id, with_for_update=True)
    refund = session.get(PaymentRefundOrder, refund_id, with_for_update=True)
    if not order or not refund or refund.status != 'PENDING':
        raise InvalidStateTransitionError("Only pending refunds can be reviewed.")
    return order, refund


def review_return(session: Session, refund: PaymentRefundOrder, operator_id: UUID, rejection: str | None = None) -> None:
    document = session.get(PatientReturn, refund.patient_return_id, with_for_update=True) if refund.patient_return_id else None
    if not document or document.prescription_id != refund.prescription_id or document.status == 'VOID':
        raise InvalidStateTransitionError('Invalid medication return.')
    # Pre-0007 documents already posted their movements on application.
    posted = document.status == 'COMPLETED'
    apply_new_return = not posted and rejection is None
    reverse_legacy_return = posted and rejection is not None
    if apply_new_return or reverse_legacy_return:
        items = session.scalars(select(PatientReturnItem).where(
            PatientReturnItem.return_id == document.id
        ).order_by(PatientReturnItem.batch_id, PatientReturnItem.id)).all()
        batches = {b.id: b for b in session.scalars(select(InventoryBatch).where(
            InventoryBatch.id.in_({i.batch_id for i in items})
        ).order_by(InventoryBatch.id).with_for_update())}
        today = session.scalar(select(func.current_date()))
        for item in items:
            batch = batches.get(item.batch_id)
            if not batch or batch.drug_id != item.drug_id:
                raise InvalidStateTransitionError('Missing original dispense batch.')
            qty = item.quantity_min_unit
            if posted:
                if item.action != 'RESTOCK':
                    continue
                if batch.available_quantity_min - batch.reserved_quantity_min < qty:
                    raise InvalidStateTransitionError('Legacy returned stock has already been consumed.')
                batch.available_quantity_min -= qty
                session.add(InventoryTransaction(batch_id=batch.id, transaction_type='ADJUSTMENT',
                    quantity_delta_min_unit=-qty, source_type='REFUND_REJECTION', source_id=refund.id,
                    operator_id=operator_id, reason=rejection))
                continue
            session.add(InventoryTransaction(batch_id=batch.id, transaction_type='RETURN',
                quantity_delta_min_unit=qty, source_type='PATIENT_RETURN', source_id=document.id,
                operator_id=operator_id, reason=document.reason))
            if item.action == 'RESTOCK':
                if batch.expire_date < today:
                    raise InvalidStateTransitionError('Batch expired during review. Reject and resubmit for disposal.')
                batch.available_quantity_min += qty
            else:
                session.add(InventoryTransaction(batch_id=batch.id, transaction_type='ADJUSTMENT',
                    quantity_delta_min_unit=-qty, source_type='PATIENT_RETURN_DISPOSAL', source_id=document.id,
                    operator_id=operator_id, reason=item.reason or document.reason))
    document.status = 'VOID' if rejection is not None else 'COMPLETED'
