from enum import StrEnum

from app.domain.exceptions import InvalidStateTransitionError


class PrescriptionStatus(StrEnum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"
    PAID = "PAID"
    DISPENSED = "DISPENSED"
    CANCELLED = "CANCELLED"


ALLOWED_TRANSITIONS: dict[PrescriptionStatus, frozenset[PrescriptionStatus]] = {
    PrescriptionStatus.DRAFT: frozenset({PrescriptionStatus.CONFIRMED, PrescriptionStatus.CANCELLED}),
    PrescriptionStatus.CONFIRMED: frozenset({PrescriptionStatus.PAID, PrescriptionStatus.CANCELLED}),
    PrescriptionStatus.PAID: frozenset({PrescriptionStatus.DISPENSED}),
    PrescriptionStatus.DISPENSED: frozenset(),
    PrescriptionStatus.CANCELLED: frozenset(),
}


def assert_prescription_transition(current: PrescriptionStatus, target: PrescriptionStatus) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidStateTransitionError(f"Cannot transition prescription from {current} to {target}.")