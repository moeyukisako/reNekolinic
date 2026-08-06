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
    prescription_id: UUID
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
        prescription_id: UUID,
        operator_id: UUID,
        idempotency_key: str | None = None,
    ) -> DispenseResult:
        if idempotency_key is not None and not idempotency_key.strip():
            raise InvalidRequestError("idempotency_key must not be blank")

        return self._execute_in_transaction(
            prescription_id=prescription_id,
            operator_id=operator_id,
            idempotency_key=idempotency_key,
        )

    def _execute_in_transaction(
        self,
        *,
        prescription_id: UUID,
        operator_id: UUID,
        idempotency_key: str | None,
    ) -> DispenseResult:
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
        for item in sorted(prescription.items, key=lambda value: (str(value.drug_id), str(value.id))):
            if item.quantity_min_unit <= 0:
                raise InvalidDispenseQuantityError(f"Prescription item {item.id} has an invalid quantity.")
            reserved_dispense = getattr(self._inventory, "dispense_reserved", None)
            if reserved_dispense is not None:
                allocations = reserved_dispense(
                    prescription_item_id=item.id,
                    quantity_min_unit=item.quantity_min_unit,
                    source_id=item.id,
                    operator_id=operator_id,
                )
                if not allocations:
                    self._inventory.dispense_fefo(
                        drug_id=item.drug_id,
                        quantity_min_unit=item.quantity_min_unit,
                        source_id=item.id,
                        operator_id=operator_id,
                    )
            else:
                reserved_dispense = self._inventory.dispense_fefo
                reserved_dispense(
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

    def _get_idempotent_result(self, key: str, prescription_id: UUID, operator_id: UUID) -> DispenseResult | None:
        row = self._session.execute(
            text("SELECT prescription_id, operator_id, dispensed_item_count FROM idempotency_keys WHERE idempotency_key = :key FOR UPDATE"),
            {"key": key},
        ).mappings().first()
        if row is None:
            return None
        if row["prescription_id"] != prescription_id or row["operator_id"] != operator_id:
            raise IdempotencyConflictError("Idempotency-Key was already used for another request.")
        return DispenseResult(row["prescription_id"], row["dispensed_item_count"])

    def _store_idempotent_result(self, key: str, prescription_id: UUID, operator_id: UUID, result: DispenseResult) -> None:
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

