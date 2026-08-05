from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class PurchaseItemRequest(BaseModel):
    drug_id: UUID
    batch_id: UUID
    quantity_min_unit: int = Field(gt=0)
    unit_price: Decimal = Field(ge=0)


class PurchaseReceiptRequest(BaseModel):
    receipt_no: str = Field(min_length=1, max_length=50)
    supplier_name: str = Field(min_length=1, max_length=200)
    items: list[PurchaseItemRequest] = Field(min_length=1)