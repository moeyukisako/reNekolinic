from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class DrugCreateRequest(BaseModel):
    generic_name: str = Field(min_length=1, max_length=100)
    product_name: str | None = Field(default=None, max_length=100)
    manufacturer_name: str = Field(min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=50)
    pinyin_code: str | None = Field(default=None, max_length=50)
    dosage_form: str = Field(min_length=1, max_length=50)
    approval_number: str | None = Field(default=None, max_length=100)
    package_unit: str = Field(min_length=1, max_length=20)
    min_unit: str = Field(min_length=1, max_length=20)
    package_size: int = Field(gt=0)
    specification: str = Field(min_length=1, max_length=100)
    retail_price: Decimal = Field(default=Decimal("0"), ge=0)
    dispensing_category: str = Field(default="OTC-GREEN", pattern=r"^(OTC-GREEN|OTC-RED|RX|RX-SPIRIT-1|RX-SPIRIT-2)$")
    reimbursement_category: str = Field(default="CLASS_C", pattern=r"^(CLASS_A|CLASS_B|CLASS_C)$")
    # NONE = not injectable, SOLVENT = infusion carrier, ADDITIVE = injectable
    # added to a carrier or given IM / IV push. Drives the prescription form.
    injection_role: str = Field(default="NONE", pattern=r"^(NONE|SOLVENT|ADDITIVE)$")


class DrugResponse(DrugCreateRequest):
    model_config = {"from_attributes": True}
    id: UUID
    is_active: bool


class InventoryBatchCreateRequest(BaseModel):
    batch_number: str = Field(min_length=1, max_length=50)
    expire_date: date
    purchase_price: Decimal = Field(ge=0)


class InventoryBatchResponse(InventoryBatchCreateRequest):
    model_config = {"from_attributes": True}
    id: UUID
    drug_id: UUID
    available_quantity_min: int
    reserved_quantity_min: int


class DrugRetailPriceUpdateRequest(BaseModel):
    retail_price: Decimal = Field(ge=0)


class DrugClassificationUpdateRequest(BaseModel):
    dispensing_category: str = Field(pattern=r"^(OTC-GREEN|OTC-RED|RX|RX-SPIRIT-1|RX-SPIRIT-2)$")
    reimbursement_category: str = Field(pattern=r"^(CLASS_A|CLASS_B|CLASS_C)$")
    # Optional so existing clients that only edit categories keep working.
    injection_role: str | None = Field(default=None, pattern=r"^(NONE|SOLVENT|ADDITIVE)$")


class InventoryAdjustmentItem(BaseModel):
    batch_id: UUID
    quantity_delta_min_unit: int


class InventoryAdjustmentRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    items: list[InventoryAdjustmentItem] = Field(min_length=1)


class InventoryAdjustmentResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    reason: str
    adjustment_type: str
    status: str
    operator_id: UUID
    operator_name: str | None = None
    created_at: datetime
    reversed_at: datetime | None = None
    reversal_reason: str | None = None


class InventoryAdjustmentReversalRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class InventoryTransactionResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    batch_id: UUID
    transaction_type: str
    quantity_delta_min_unit: int
    source_type: str
    source_id: UUID
    operator_id: UUID
    operator_name: str | None = None
    reason: str | None
    occurred_at: datetime
