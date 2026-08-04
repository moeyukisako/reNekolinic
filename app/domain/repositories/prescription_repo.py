from dataclasses import dataclass
from typing import Protocol

from app.domain.prescriptions import PrescriptionStatus


@dataclass(frozen=True, slots=True)
class PrescriptionLine:
    id: int
    drug_id: int
    quantity_min_unit: int


@dataclass(frozen=True, slots=True)
class PrescriptionForDispense:
    id: int
    status: PrescriptionStatus
    items: tuple[PrescriptionLine, ...]


class PrescriptionRepository(Protocol):
    def get_for_dispense(self, prescription_id: int) -> PrescriptionForDispense | None:
        """Lock the prescription and return its immutable dispense view."""

    def mark_dispensed(self, prescription_id: int) -> None:
        """Atomically persist PAID -> DISPENSED in the active transaction."""