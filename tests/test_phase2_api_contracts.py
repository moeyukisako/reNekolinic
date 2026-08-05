from pydantic import ValidationError
import pytest

from app.api.schemas.auth_schemas import UserCreateRequest
from app.api.schemas.inventory_schemas import DrugCreateRequest, InventoryBatchCreateRequest
from app.domain.access import (
    PERM_DRUG_DISPENSE,
    PERM_PAYMENT_READ,
    PERM_PRESCRIPTION_CREATE,
    PERM_SYSTEM_CONFIG,
    has_permission,
)


def test_user_creation_only_allows_clinical_roles():
    assert UserCreateRequest(username="doc1", password="password123", real_name="Doctor", role="doc").role == "doc"
    assert UserCreateRequest(username="nurse1", password="password123", real_name="Nurse", role="nurse").role == "nurse"
    with pytest.raises(ValidationError):
        UserCreateRequest(username="root", password="password123", real_name="Root", role="admin")


def test_rbac_maps_actions_to_roles():
    assert has_permission("doc", PERM_PRESCRIPTION_CREATE)
    assert has_permission("doc", PERM_PAYMENT_READ)
    assert not has_permission("doc", PERM_DRUG_DISPENSE)
    assert has_permission("nurse", PERM_DRUG_DISPENSE)
    assert not has_permission("nurse", PERM_PAYMENT_READ)
    assert has_permission("admin", PERM_SYSTEM_CONFIG)
    assert not has_permission("unknown", PERM_SYSTEM_CONFIG)


def test_inventory_schemas_validate_required_fields():
    drug = DrugCreateRequest(
        generic_name="Amoxicillin", manufacturer_name="Acme", dosage_form="CAPSULE",
        package_unit="BOX", min_unit="CAPSULE", package_size=12, specification="250mg",
    )
    batch = InventoryBatchCreateRequest(batch_number="B-1", expire_date="2030-01-01", purchase_price="1.20", retail_price="2.40")
    assert drug.package_size == 12
    assert batch.quantity_min_unit if hasattr(batch, "quantity_min_unit") else batch.batch_number == "B-1"
    with pytest.raises(ValidationError):
        DrugCreateRequest(generic_name="", manufacturer_name="Acme", dosage_form="CAPSULE", package_unit="BOX", min_unit="CAPSULE", package_size=0, specification="250mg")
