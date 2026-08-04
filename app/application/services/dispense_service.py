from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    EmptyPrescriptionError,
    IdempotencyConflictError,
    InvalidDispenseQuantityError,
    InvalidRequestError,
    PrescriptionNotFoundError,
)
from app.domain.prescriptions import PrescriptionStatus, assert_prescription_transition
from app.domain.repositories.inventory_repo import InventoryRepository
from app.domain.repositories.prescription_repo import PrescriptionRepository


@dataclass(frozen=True, slots=True)
class DispenseResult:
    prescription_id: int
    dispensed_item_count: int


class DispensePrescriptionService:
    def __init__(
        self,
        session: Session,
        prescriptions: PrescriptionRepository,
        inventory: InventoryRepository,
    ) -> None:
        self._session = session
        self._prescriptions = prescriptions
        self._inventory = inventory

    def execute(
        self,
        *,
        prescription_id: int,
        operator_id: int,
        request_id: UUID | None = None,
        idempotency_key: str | None = None,
    ) -> DispenseResult:
        if prescription_id <= 0 or operator_id <= 0:
            raise InvalidRequestError("prescription_id and operator_id must be positive")
        if idempotency_key is not None and not idempotency_key.strip():
            raise InvalidRequestError("idempotency_key must not be blank")

        with self._session.begin():
            self._set_audit_context(operator_id=operator_id, request_id=request_id)
            # Lock the prescription before reading the idempotency record so a
            # concurrent request observes the committed replay row.
            prescription = self._prescriptions.get_for_dispense(prescription_id)
            if idempotency_key:
                replay = self._get_idempotent_result(idempotency_key, prescription_id, operator_id)
                if replay is not None:
                    return replay
            if prescription is None:
                raise PrescriptionNotFoundError(f"Prescription {prescription_id} does not exist.")

            assert_prescription_transition(prescription.status, PrescriptionStatus.DISPENSED)
            if not prescription.items:
                raise EmptyPrescriptionError(f"Prescription {prescription_id} has no items.")
            for item in prescription.items:
                if item.quantity_min_unit <= 0:
                    raise InvalidDispenseQuantityError(f"Prescription item {item.id} has an invalid quantity.")
                self._inventory.dispense_fefo(
                    drug_id=item.drug_id,
                    quantity_min_unit=item.quantity_min_unit,
                    source_id=item.id,
                    operator_id=operator_id,
                )
            self._prescriptions.mark_dispensed(prescription.id)
            result = DispenseResult(prescription_id=prescription_id, dispensed_item_count=len(prescription.items))
            if idempotency_key:
                self._store_idempotent_result(idempotency_key, prescription_id, operator_id, result)

        return result

    def _get_idempotent_result(self, key: str, prescription_id: int, operator_id: int) -> DispenseResult | None:
        row = self._session.execute(
            text("SELECT prescription_id, operator_id, dispensed_item_count FROM idempotency_keys WHERE idempotency_key = :key FOR UPDATE"),
            {"key": key},
        ).mappings().first()
        if row is None:
            return None
        if row["prescription_id"] != prescription_id or row["operator_id"] != operator_id:
            raise IdempotencyConflictError("Idempotency-Key was already used for another request.")
        return DispenseResult(row["prescription_id"], row["dispensed_item_count"])

    def _store_idempotent_result(self, key: str, prescription_id: int, operator_id: int, result: DispenseResult) -> None:
        inserted = self._session.execute(
            text(
                "INSERT INTO idempotency_keys (idempotency_key, prescription_id, operator_id, dispensed_item_count) "
                "VALUES (:key, :prescription_id, :operator_id, :count) ON CONFLICT (idempotency_key) DO NOTHING"
            ),
            {"key": key, "prescription_id": prescription_id, "operator_id": operator_id, "count": result.dispensed_item_count},
        )
        if inserted.rowcount != 1:
            replay = self._get_idempotent_result(key, prescription_id, operator_id)
            if replay is None:
                raise IdempotencyConflictError("Idempotency-Key could not be recorded.")

    def _set_audit_context(self, *, operator_id: int, request_id: UUID | None) -> None:
        self._session.execute(
            text("SELECT set_config('application.current_operator_id', :operator_id, true)"),
            {"operator_id": str(operator_id)},
        )
        self._session.execute(
            text("SELECT set_config('application.request_id', :request_id, true)"),
            {"request_id": str(request_id) if request_id is not None else ""},
        )