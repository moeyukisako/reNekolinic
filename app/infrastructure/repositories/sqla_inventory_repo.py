from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.exceptions import OutOfStockError
from app.domain.repositories.inventory_repo import BatchAllocation
from app.infrastructure.database.models import InventoryBatch, InventoryTransaction


class SqlAlchemyInventoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def dispense_fefo(
        self,
        *,
        drug_id: int,
        quantity_min_unit: int,
        source_id: int,
        operator_id: int,
    ) -> tuple[BatchAllocation, ...]:
        if drug_id <= 0 or quantity_min_unit <= 0 or source_id <= 0 or operator_id <= 0:
            raise ValueError("drug_id, quantity_min_unit, source_id, and operator_id must be positive")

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
                    quantity_delta_min=-allocated,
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