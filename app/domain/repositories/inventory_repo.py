from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class BatchAllocation:
    batch_id: int
    quantity_min_unit: int


class InventoryRepository(Protocol):
    def dispense_fefo(
        self,
        *,
        drug_id: int,
        quantity_min_unit: int,
        source_id: int,
        operator_id: int,
    ) -> tuple[BatchAllocation, ...]:
        """Lock FEFO batches, deduct their balances, and record dispense transactions."""