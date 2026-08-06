from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class BatchAllocation:
    batch_id: UUID
    quantity_min_unit: int


class InventoryRepository(Protocol):
    def dispense_fefo(
        self,
        *,
        drug_id: UUID,
        quantity_min_unit: int,
        source_id: UUID,
        operator_id: UUID,
    ) -> tuple[BatchAllocation, ...]:
        """Lock FEFO batches, deduct their balances, and record dispense transactions."""

    def dispense_reserved(
        self,
        *,
        prescription_item_id: UUID,
        quantity_min_unit: int,
        source_id: UUID,
        operator_id: UUID,
    ) -> tuple[BatchAllocation, ...]:
        """Consume the batches reserved for a confirmed prescription item."""
