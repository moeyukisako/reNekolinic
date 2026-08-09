from decimal import Decimal
from datetime import date, datetime
from pydantic import BaseModel, Field, model_validator
from uuid import UUID

from app.domain.prescriptions import PrescriptionStatus


class DispensePrescriptionResponse(BaseModel):
    prescription_id: UUID
    dispensed_item_count: int = Field(ge=0)
    status: PrescriptionStatus = PrescriptionStatus.DISPENSED


class PrescriptionItemCreateRequest(BaseModel):
    drug_id: UUID
    quantity_min_unit: int = Field(gt=0)
    usage: str | None = Field(default=None, max_length=255)


class PrescriptionCreateRequest(BaseModel):
    prescription_no: str = Field(min_length=1, max_length=50)
    patient_id: UUID
    medical_record_id: UUID | None = None
    items: list[PrescriptionItemCreateRequest] = Field(min_length=1)
    usage_summary: str | None = Field(default=None, max_length=1000)
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def reject_duplicate_drugs(self) -> "PrescriptionCreateRequest":
        drug_ids = [item.drug_id for item in self.items]
        if len(drug_ids) != len(set(drug_ids)):
            raise ValueError("A prescription cannot contain the same drug more than once.")
        return self


class PrescriptionResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    prescription_no: str
    patient_id: UUID | None
    doctor_id: UUID
    medical_record_id: UUID | None = None
    status: PrescriptionStatus
    total_amount: Decimal
    usage_summary: str | None
    cancellation_reason: str | None
    created_at: datetime
    patient_name: str | None = None
    doctor_name: str | None = None
    payment_id: UUID | None = None
    payment_status: str | None = None
    order_type: str = "PRESCRIPTION"


class PrescriptionItemResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    drug_id: UUID
    quantity_min_unit: int
    snapshot_unit_price: Decimal
    snapshot_name: str
    snapshot_specification: str
    usage: str | None
    batch_allocations: list["PrescriptionBatchAllocationResponse"] = Field(default_factory=list)


class PrescriptionBatchAllocationResponse(BaseModel):
    batch_id: UUID
    batch_number: str
    expire_date: date
    quantity_min_unit: int
    allocation_type: str


class PrescriptionDetailResponse(PrescriptionResponse):
    items: list[PrescriptionItemResponse]


class PrescriptionUpdateRequest(BaseModel):
    items: list[PrescriptionItemCreateRequest] = Field(min_length=1)
    usage_summary: str | None = Field(default=None, max_length=1000)
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def reject_duplicate_drugs(self) -> "PrescriptionUpdateRequest":
        drug_ids = [item.drug_id for item in self.items]
        if len(drug_ids) != len(set(drug_ids)):
            raise ValueError("A prescription cannot contain the same drug more than once.")
        return self
