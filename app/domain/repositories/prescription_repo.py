from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.domain.prescriptions import PrescriptionStatus


@dataclass(frozen=True, slots=True)
class PrescriptionLine:
    id: UUID
    drug_id: UUID
    quantity_min_unit: int


@dataclass(frozen=True, slots=True)
class PrescriptionForDispense:
    id: UUID
    status: PrescriptionStatus
    items: tuple[PrescriptionLine, ...]


class PrescriptionRepository(Protocol):
    def get_for_dispense(self, prescription_id: UUID) -> PrescriptionForDispense | None:
        """Lock the prescription and return its immutable dispense view."""

    def mark_dispensed(self, prescription_id: UUID) -> None:
        """Atomically persist PAID -> DISPENSED in the active transaction."""