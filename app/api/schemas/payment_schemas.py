from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class PaymentCreateRequest(BaseModel):
    order_no: str = Field(min_length=1, max_length=50)
    amount: Decimal = Field(ge=0)
    channel: str = Field(min_length=1, max_length=30)


class PaymentResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    order_no: str
    prescription_id: UUID
    amount: Decimal
    channel: str
    status: str
    paid_at: datetime | None
    operator_id: UUID
    operator_name: str | None = None
    created_at: datetime


class PrescriptionCancellationRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
