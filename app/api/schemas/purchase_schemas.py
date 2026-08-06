from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class PurchaseNewBatchRequest(BaseModel):
    batch_number: str = Field(min_length=1, max_length=50)
    expire_date: date


class PurchaseItemRequest(BaseModel):
    drug_id: UUID
    batch_id: UUID | None = None
    new_batch: PurchaseNewBatchRequest | None = None
    quantity_min_unit: int = Field(gt=0)
    unit_price: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def require_one_batch_source(self):
        if (self.batch_id is None) == (self.new_batch is None):
            raise ValueError("Provide exactly one of batch_id or new_batch.")
        return self


class PurchaseReceiptRequest(BaseModel):
    receipt_no: str = Field(min_length=1, max_length=50)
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
    items: list[PurchaseReceiptItemResponse]
