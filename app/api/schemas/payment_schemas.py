from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class PaymentCreateRequest(BaseModel):
    order_no: str | None = Field(default=None, min_length=1, max_length=50)
    amount: Decimal = Field(ge=0)
    channel: str = Field(min_length=1, max_length=30)
    platform_order_no: str | None = Field(default=None, max_length=100)


class PaymentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    order_no: str | None
    prescription_id: UUID
    amount: Decimal
    channel: str
    platform_order_no: str | None = None
    status: str
    paid_at: datetime | None
    operator_id: UUID
    operator_name: str | None = None
    order_type: str = "PRESCRIPTION"
    prescription_no: str | None = None
    patient_name: str | None = None
    created_at: datetime


class PrescriptionCancellationRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
