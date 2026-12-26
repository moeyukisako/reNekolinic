from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


class ReturnAction(str, Enum):
    RESTOCK = "RESTOCK"
    DISPOSE = "DISPOSE"


class PatientReturnItemRequest(BaseModel):
    prescription_item_id: UUID
    quantity_to_return: int = Field(gt=0)
    action: str = Field(pattern="^(RESTOCK|DISPOSE)$")
    reason: str | None = Field(default=None, max_length=500)


class PatientReturnRequest(BaseModel):
    return_no: str | None = Field(default=None, min_length=1, max_length=50)
    reason: str = Field(min_length=1, max_length=500)
    items: list[PatientReturnItemRequest] = Field(min_length=1)


class PrescriptionRefundRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    platform_refund_no: str | None = Field(default=None, max_length=100)


class RefundRejectionRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class PatientReturnItemResponse(BaseModel):
    id: UUID
    prescription_item_id: UUID
    drug_id: UUID
    batch_id: UUID | None
    quantity_min_unit: int
    action: str
    unit_price: Decimal
    reason: str | None


class PaymentRefundOrderResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    refund_no: str
    prescription_id: UUID
    original_payment_id: UUID
    patient_return_id: UUID | None
    refund_type: str
    amount: Decimal
    channel: str
    platform_refund_no: str | None = None
    status: str
    operator_id: UUID
    operator_name: str | None = None
    reason: str
    rejection_reason: str | None = None
    created_at: datetime


class PatientReturnResponse(BaseModel):
    id: UUID
    return_no: str
    prescription_id: UUID
    patient_id: UUID | None
    operator_id: UUID
    amount: Decimal
    reason: str
    status: str
    created_at: datetime
    items: list[PatientReturnItemResponse] = Field(default_factory=list)
    refund_order: PaymentRefundOrderResponse | None = None


class SupplierReturnItemRequest(BaseModel):
    receipt_item_id: UUID
    quantity_to_return: int = Field(gt=0)


class SupplierReturnRequest(BaseModel):
    return_no: str | None = Field(default=None, min_length=1, max_length=50)
    reason: str = Field(min_length=1, max_length=500)
    items: list[SupplierReturnItemRequest] = Field(min_length=1)


class SupplierReturnItemResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    receipt_item_id: UUID
    drug_id: UUID
    batch_id: UUID
    quantity_min_unit: int
    unit_price: Decimal


class SupplierReturnResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    return_no: str
    receipt_id: UUID
    operator_id: UUID
    amount: Decimal
    reason: str
    status: str
    created_at: datetime
    items: list[SupplierReturnItemResponse] = Field(default_factory=list)
