from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class PurchaseNewBatchRequest(BaseModel):
    batch_number: str = Field(min_length=1, max_length=50)
    expire_date: date


class PurchaseItemRequest(BaseModel):
    drug_id: UUID
    new_batch: PurchaseNewBatchRequest
    quantity_min_unit: int = Field(gt=0)
    unit_price: Decimal = Field(ge=0)


class PurchaseReceiptRequest(BaseModel):
    receipt_no: str | None = Field(default=None, min_length=1, max_length=50)
    supplier_name: str = Field(min_length=1, max_length=200)
    items: list[PurchaseItemRequest] = Field(min_length=1)


class PurchaseReceiptItemResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    drug_id: UUID
    drug_name: str | None = None
    batch_id: UUID
    batch_number: str | None = None
    quantity_min_unit: int
    unit_price: Decimal


class PurchaseReceiptResponse(BaseModel):
    model_config = {"from_attributes": True}
    receipt_id: UUID
    receipt_no: str
    supplier_name: str
    received_at: datetime
    operator_id: UUID
    operator_name: str | None = None
    status: str
    total_amount: Decimal
    attachments: list[dict] = Field(default_factory=list)
    items: list[PurchaseReceiptItemResponse]


class PurchaseAttachmentResponse(BaseModel):
    name: str
    url: str
    size: int
    content_type: str | None = None
