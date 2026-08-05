from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from pydantic import BaseModel


class AuditLogResponse(BaseModel):
    id: UUID
    table_name: str
    record_id: UUID
    action: str
    before_data: dict[str, Any] | None
    after_data: dict[str, Any] | None
    operator_id: UUID
    request_id: str | None
    created_at: datetime


class InventoryOverviewItem(BaseModel):
    drug_id: UUID
    generic_name: str
    product_name: str | None
    batch_id: UUID
    batch_number: str
    expire_date: date
    available_quantity_min: int
    purchase_price: Decimal
    retail_price: Decimal