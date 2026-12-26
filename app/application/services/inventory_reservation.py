from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.exceptions import InvalidRequestError, InvalidStateTransitionError, OutOfStockError
from app.infrastructure.database.models import InventoryBatch, Prescription, PrescriptionItem, PrescriptionReservation


def order_aggregate_type(prescription: Prescription) -> str:
    return "retail_order" if prescription.order_type == "RETAIL" else "prescription"


def reserve_inventory(session: Session, prescription: Prescription, items: list[PrescriptionItem]) -> None:
    if not items:
        raise InvalidRequestError("A prescription must contain at least one item.")
    drug_ids = sorted({item.drug_id for item in items}, key=str)
    candidate_ids = list(session.scalars(
        select(InventoryBatch.id)
        .where(
            InventoryBatch.drug_id.in_(drug_ids),
            InventoryBatch.expire_date >= func.current_date(),
            (InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0)) > 0,
        )
        .order_by(InventoryBatch.id)
    ).all())
    # Lock every row in UUID order, then independently apply FEFO ordering.
    # This keeps the deadlock convention without changing business allocation.
    batches = list(session.scalars(
        select(InventoryBatch).where(InventoryBatch.id.in_(candidate_ids)).order_by(InventoryBatch.id).with_for_update()
    ).all()) if candidate_ids else []
    batches_by_drug: dict[UUID, list[InventoryBatch]] = {drug_id: [] for drug_id in drug_ids}
    for batch in batches:
        batches_by_drug[batch.drug_id].append(batch)
    for values in batches_by_drug.values():
        values.sort(key=lambda batch: (batch.expire_date, str(batch.id)))
    for item in sorted(items, key=lambda value: (str(value.drug_id), str(value.id))):
        remaining = item.quantity_min_unit
        for batch in batches_by_drug[item.drug_id]:
            allocatable = max(batch.available_quantity_min - (batch.reserved_quantity_min or 0), 0)
            allocated = min(allocatable, remaining)
            if allocated <= 0:
                continue
            batch.reserved_quantity_min += allocated
            session.add(PrescriptionReservation(prescription_id=prescription.id, prescription_item_id=item.id, batch_id=batch.id, quantity_min_unit=allocated))
            remaining -= allocated
            if remaining == 0:
                break
        if remaining:
            raise OutOfStockError(f"Drug {item.drug_id} lacks {remaining} minimum units for prescription confirmation.")


def release_inventory_reservation(session: Session, prescription_id: UUID) -> None:
    reservations = session.scalars(
        select(PrescriptionReservation)
        .where(PrescriptionReservation.prescription_id == prescription_id)
        .order_by(PrescriptionReservation.batch_id, PrescriptionReservation.id)
        .with_for_update()
    ).all()
    if not reservations:
        return
    batch_ids = sorted({reservation.batch_id for reservation in reservations}, key=str)
    batches = {
        batch.id: batch
        for batch in session.scalars(select(InventoryBatch).where(InventoryBatch.id.in_(batch_ids)).order_by(InventoryBatch.id).with_for_update()).all()
    }
    for reservation in reservations:
        batch = batches.get(reservation.batch_id)
        if batch is None or batch.reserved_quantity_min < reservation.quantity_min_unit:
            raise InvalidRequestError("Inventory reservation is inconsistent with its batch.")
        batch.reserved_quantity_min -= reservation.quantity_min_unit
        session.delete(reservation)



def reallocate_expired(session: Session, order: Prescription) -> None:
    if order.status != "PAID":
        raise InvalidStateTransitionError("Only paid orders can be reallocated.")
    items = list(session.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == order.id)))
    # Lock all eligible and previously reserved batches in one deterministic pass.
    session.scalars(select(InventoryBatch.id).where(
        InventoryBatch.drug_id.in_({item.drug_id for item in items}),
        InventoryBatch.available_quantity_min > 0,
    ).order_by(InventoryBatch.id).with_for_update()).all()
    expired = session.scalar(select(PrescriptionReservation.id).join(InventoryBatch).where(
        PrescriptionReservation.prescription_id == order.id,
        InventoryBatch.expire_date < func.current_date(),
    ).limit(1))
    if not expired:
        raise InvalidStateTransitionError("No expired reservation. Refresh the dispensing queue.")
    release_inventory_reservation(session, order.id)
    session.flush()
    reserve_inventory(session, order, items)
