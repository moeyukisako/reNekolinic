from sqlalchemy import update, select
from sqlalchemy.orm import Session
from uuid import UUID

from app.domain.prescriptions import PrescriptionStatus
from app.domain.exceptions import InvalidStateTransitionError
from app.domain.repositories.prescription_repo import PrescriptionForDispense, PrescriptionLine
from app.infrastructure.database.models import Prescription, PrescriptionItem


class SqlAlchemyPrescriptionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_for_dispense(self, prescription_id: UUID) -> PrescriptionForDispense | None:
        prescription = self._session.scalar(
            select(Prescription).where(Prescription.id == prescription_id).with_for_update()
        )
        if prescription is None:
            return None

        items = self._session.scalars(
            select(PrescriptionItem)
            .where(PrescriptionItem.prescription_id == prescription_id)
            .order_by(PrescriptionItem.drug_id, PrescriptionItem.id)
        ).all()
        return PrescriptionForDispense(
            id=prescription.id,
            status=PrescriptionStatus(prescription.status),
            items=tuple(
                PrescriptionLine(id=item.id, drug_id=item.drug_id, quantity_min_unit=item.quantity_min_unit)
                for item in items
            ),
        )

    def mark_dispensed(self, prescription_id: UUID) -> None:
        result = self._session.execute(
            update(Prescription)
            .where(Prescription.id == prescription_id, Prescription.status == PrescriptionStatus.PAID.value)
            .values(status=PrescriptionStatus.DISPENSED.value)
        )
        if result.rowcount != 1:
            raise InvalidStateTransitionError(f"Prescription {prescription_id} is no longer eligible for dispensing.")