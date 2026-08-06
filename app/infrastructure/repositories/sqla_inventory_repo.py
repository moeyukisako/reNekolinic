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

        batches = self._session.scalars(
            select(InventoryBatch)
            .where(
                InventoryBatch.drug_id == drug_id,
                InventoryBatch.available_quantity_min > 0,
                InventoryBatch.expire_date >= func.current_date(),
            )
            .order_by(InventoryBatch.expire_date, InventoryBatch.id)
            .with_for_update()
        ).all()

        remaining = quantity_min_unit
        allocations: list[BatchAllocation] = []
        for batch in batches:
            allocated = min(batch.available_quantity_min, remaining)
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
        reservations = self._session.execute(
            select(PrescriptionReservation, InventoryBatch)
            .join(InventoryBatch, InventoryBatch.id == PrescriptionReservation.batch_id)
            .where(PrescriptionReservation.prescription_item_id == prescription_item_id)
            .order_by(InventoryBatch.expire_date, InventoryBatch.id)
            .with_for_update()
        ).all()
        if not reservations:
            # Prescriptions created before reservation support remain dispensable
            # through the original FEFO path.
            return ()
        remaining = quantity_min_unit
        allocations: list[BatchAllocation] = []
        for reservation, batch in reservations:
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
