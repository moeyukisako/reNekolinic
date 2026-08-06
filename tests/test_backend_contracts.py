from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.api.schemas.payment_schemas import PaymentCreateRequest
from app.api.schemas.purchase_schemas import PurchaseItemRequest
from app.domain.access import (
    PERM_AUDIT_READ,
    PERM_INVENTORY_ADJUSTMENT_CREATE,
    PERM_INVENTORY_ADJUSTMENT_READ,
    Role,
    has_permission,
)
from app.shared.config import get_settings


def test_access_token_is_30_minutes():
    assert get_settings().access_token_minutes == 30


def test_audit_is_admin_only_and_adjustment_read_is_scoped():
    assert has_permission(Role.ADMIN, PERM_AUDIT_READ)
    assert not has_permission(Role.NURSE, PERM_AUDIT_READ)
    assert has_permission(Role.NURSE, PERM_INVENTORY_ADJUSTMENT_READ)
    assert has_permission(Role.NURSE, PERM_INVENTORY_ADJUSTMENT_CREATE)


def test_purchase_items_require_new_batch():
    item = PurchaseItemRequest.model_validate({
        "drug_id": "019fd294-6eb0-7b1a-bed8-be3f2341e4ca",
        "new_batch": {"batch_number": "B-1", "expire_date": "2035-01-01"},
        "quantity_min_unit": 2,
        "unit_price": "1.00",
    })
    assert item.new_batch.batch_number == "B-1"
    with pytest.raises(ValidationError):
        PurchaseItemRequest.model_validate({
            "drug_id": str(item.drug_id),
            "batch_id": str(item.drug_id),
            "quantity_min_unit": 2,
            "unit_price": "1.00",
        })


def test_cash_payment_can_omit_internal_order_number_but_platform_payments_need_reference():
    cash = PaymentCreateRequest(amount=Decimal("10.00"), channel="CASH")
    assert cash.order_no is None and cash.platform_order_no is None
    platform = PaymentCreateRequest(amount=Decimal("10.00"), channel="WECHAT", platform_order_no="wx-1")
    assert platform.platform_order_no == "wx-1"
