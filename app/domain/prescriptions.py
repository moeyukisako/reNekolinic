from enum import StrEnum

from app.domain.exceptions import InvalidStateTransitionError


class PrescriptionGroupType(StrEnum):
    SINGLE = "SINGLE"
    INFUSION = "INFUSION"


class PrescriptionItemRole(StrEnum):
    SINGLE = "SINGLE"
    SOLVENT = "SOLVENT"
    ADDITIVE = "ADDITIVE"


# Administrations per day. Keys are the only frequencies the order form offers;
# PRN/STAT are treated as one administration because their real count is unknown
# at ordering time and the dispensed quantity must stay deterministic.
FREQUENCY_PER_DAY: dict[str, int] = {
    "QD": 1,
    "BID": 2,
    "TID": 3,
    "QID": 4,
    "Q12H": 2,
    "Q8H": 3,
    "Q6H": 4,
    "QOD": 1,
    "QN": 1,
    "PRN": 1,
    "STAT": 1,
}


def frequency_per_day(frequency: str | None) -> int:
    """Administrations per day for a frequency code; unknown codes count as one."""
    if not frequency:
        return 1
    return FREQUENCY_PER_DAY.get(frequency.strip().upper(), 1)


def expected_group_quantity(dose_per_admin: int, frequency: str | None, days: int) -> int:
    return dose_per_admin * frequency_per_day(frequency) * days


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


def assert_cancellation_reason(reason: str | None) -> None:
    if not reason or not reason.strip():
        raise InvalidStateTransitionError("Cancellation reason is required.")


def assert_prescription_transition(current: PrescriptionStatus, target: PrescriptionStatus) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidStateTransitionError(f"Cannot transition prescription from {current} to {target}.")