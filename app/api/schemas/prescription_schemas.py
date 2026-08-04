from pydantic import BaseModel, Field
from uuid import UUID

from app.domain.prescriptions import PrescriptionStatus


class DispensePrescriptionResponse(BaseModel):
    prescription_id: UUID
    dispensed_item_count: int = Field(ge=0)
    status: PrescriptionStatus = PrescriptionStatus.DISPENSED