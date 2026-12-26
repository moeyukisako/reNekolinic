from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from pydantic import BaseModel


class AuditLogResponse(BaseModel):
    id: UUID
    event_id: UUID | None = None
    table_name: str
    record_id: UUID
    action: str
    before_data: dict[str, Any] | None
    after_data: dict[str, Any] | None
    operator_id: UUID
    operator_name: str | None = None
    request_id: str | None
    created_at: datetime


class AuditOperationResponse(BaseModel):
    id: UUID
    event_type: str
    aggregate_type: str
    aggregate_id: UUID
    operator_id: UUID | None
    operator_name: str | None = None
    request_id: str | None
    payload: dict[str, Any]
    occurred_at: datetime
    detail_count: int


class AuditOperatorOption(BaseModel):
    id: UUID
    name: str


class AuditLogFiltersResponse(BaseModel):
    tables: list[str]
    actions: list[str]
    operators: list[AuditOperatorOption]


class InventoryOverviewItem(BaseModel):
    drug_id: UUID
    generic_name: str
    product_name: str | None
    batch_id: UUID
    batch_number: str
    expire_date: date
    available_quantity_min: int
    reserved_quantity_min: int
    sellable_quantity_min: int
    purchase_price: Decimal
    retail_price: Decimal


class InventoryDrugSummary(BaseModel):
    drug_id: UUID
    generic_name: str
    product_name: str | None
    sellable_quantity_min: int
    available_quantity_min: int
    reserved_quantity_min: int
    batch_count: int
    next_expiry: date | None = None
    expired_batches: int = 0


class InventoryAlertSummary(BaseModel):
    low_stock_drug_count: int
    expiring_drug_count: int
    expired_drug_count: int
    total_alert_drug_count: int
