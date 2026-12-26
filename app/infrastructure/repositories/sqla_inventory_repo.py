from sqlalchemy import func, select
from sqlalchemy.orm import Session
from uuid import UUID

from app.domain.exceptions import OutOfStockError
from app.domain.repositories.inventory_repo import BatchAllocation
from app.infrastructure.database.models import InventoryBatch, InventoryTransaction, PrescriptionReservation


class SqlAlchemyInventoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def dispense_fefo(
        self,
        *,
        drug_id: UUID,
        quantity_min_unit: int,
        source_id: UUID,
        operator_id: UUID,
    ) -> tuple[BatchAllocation, ...]:
        if quantity_min_unit <= 0:
            raise ValueError("quantity_min_unit must be positive")

        batch_ids = list(self._session.scalars(
            select(InventoryBatch.id)
            .where(
                InventoryBatch.drug_id == drug_id,
                InventoryBatch.available_quantity_min > 0,
                InventoryBatch.expire_date >= func.current_date(),
            )
            .order_by(InventoryBatch.id)
        ).all())
        batches = list(self._session.scalars(
            select(InventoryBatch).where(InventoryBatch.id.in_(batch_ids)).order_by(InventoryBatch.id).with_for_update()
        ).all()) if batch_ids else []
        batches.sort(key=lambda batch: (batch.expire_date, str(batch.id)))

        remaining = quantity_min_unit
        allocations: list[BatchAllocation] = []
        for batch in batches:
            allocated = min(max(0, batch.available_quantity_min - batch.reserved_quantity_min), remaining)
            if allocated == 0:
                continue
            batch.available_quantity_min -= allocated
            self._session.add(
                InventoryTransaction(
                    batch_id=batch.id,
                    transaction_type="DISPENSE",
                    quantity_delta_min_unit=-allocated,
                    source_type="PRESCRIPTION_ITEM",
                    source_id=source_id,
                    operator_id=operator_id,
                )
            )
            allocations.append(BatchAllocation(batch_id=batch.id, quantity_min_unit=allocated))
            remaining -= allocated
            if remaining == 0:
                break

        if remaining:
            raise OutOfStockError(f"Drug {drug_id} lacks {remaining} minimum units for dispensing.")
        return tuple(allocations)

    def dispense_reserved(
        self,
        *,
        prescription_item_id: UUID,
        quantity_min_unit: int,
        source_id: UUID,
        operator_id: UUID,
    ) -> tuple[BatchAllocation, ...]:
        """Consume the batches reserved for a confirmed prescription item."""
        reservation_rows = list(self._session.scalars(
            select(PrescriptionReservation)
            .where(PrescriptionReservation.prescription_item_id == prescription_item_id)
            .order_by(PrescriptionReservation.batch_id, PrescriptionReservation.id)
            .with_for_update()
        ).all())
        if not reservation_rows:
            # Prescriptions created before reservation support remain dispensable
            # through the original FEFO path.
            return ()
        batch_ids = sorted({reservation.batch_id for reservation in reservation_rows}, key=str)
        batches = {
            batch.id: batch
            for batch in self._session.scalars(
                select(InventoryBatch).where(InventoryBatch.id.in_(batch_ids)).order_by(InventoryBatch.id).with_for_update()
            ).all()
        }
        reservations = [(reservation, batches[reservation.batch_id]) for reservation in reservation_rows]
        reservations.sort(key=lambda value: (value[1].expire_date, str(value[1].id)))
        remaining = quantity_min_unit
        allocations: list[BatchAllocation] = []
        today = self._session.scalar(select(func.current_date()))
        for reservation, batch in reservations:
            if batch.expire_date < today:
                raise OutOfStockError("Reserved batch expired. Reallocate before dispensing.")
            allocated = min(reservation.quantity_min_unit, remaining)
            if allocated <= 0:
                continue
            if batch.available_quantity_min < allocated or batch.reserved_quantity_min < allocated:
                raise OutOfStockError(f"Reserved inventory for prescription item {prescription_item_id} is unavailable.")
            batch.available_quantity_min -= allocated
            batch.reserved_quantity_min -= allocated
            reservation.quantity_min_unit -= allocated
            if reservation.quantity_min_unit == 0:
                self._session.delete(reservation)
            self._session.add(
                InventoryTransaction(
                    batch_id=batch.id,
                    transaction_type="DISPENSE",
                    quantity_delta_min_unit=-allocated,
                    source_type="PRESCRIPTION_ITEM",
                    source_id=source_id,
                    operator_id=operator_id,
                )
            )
            allocations.append(BatchAllocation(batch_id=batch.id, quantity_min_unit=allocated))
            remaining -= allocated
            if remaining == 0:
                break
        if remaining:
            raise OutOfStockError(f"Reserved inventory for prescription item {prescription_item_id} is incomplete.")
        return tuple(allocations)
