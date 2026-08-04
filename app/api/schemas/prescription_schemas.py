from pydantic import BaseModel, Field

from app.domain.prescriptions import PrescriptionStatus


class DispensePrescriptionResponse(BaseModel):
    prescription_id: int = Field(gt=0)
    dispensed_item_count: int = Field(ge=0)
    status: PrescriptionStatus = PrescriptionStatus.DISPENSED