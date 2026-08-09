from pydantic import ValidationError
import pytest

from app.api.schemas.auth_schemas import UserCreateRequest, UserPermissionsUpdateRequest
from app.api.schemas.inventory_schemas import DrugCreateRequest, InventoryBatchCreateRequest
from app.api.schemas.prescription_schemas import PrescriptionCreateRequest, PrescriptionItemCreateRequest
from app.api.schemas.patient_schemas import MedicalRecordCreateRequest
from app.domain.access import (
    PERM_AUDIT_READ,
    PERM_DRUG_DISPENSE,
    PERM_PAYMENT_READ,
    PERM_PRESCRIPTION_CREATE,
    PERM_SYSTEM_CONFIG,
    ROLE_PERMISSIONS,
    Role,
    effective_permissions,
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
    assert has_permission("admin", PERM_AUDIT_READ)
    assert not has_permission("doc", PERM_AUDIT_READ)
    assert not has_permission("nurse", PERM_AUDIT_READ)
    assert not has_permission("unknown", PERM_SYSTEM_CONFIG)


def test_user_permission_overrides_are_effective_but_admin_is_immutable():
    override = [PERM_DRUG_DISPENSE]
    assert effective_permissions("doc", override) == frozenset(override)
    assert has_permission("doc", PERM_DRUG_DISPENSE, override)
    assert not has_permission("doc", PERM_PRESCRIPTION_CREATE, override)
    assert effective_permissions("admin", []) == ROLE_PERMISSIONS[Role.ADMIN]


def test_user_permission_payload_rejects_admin_only_and_unknown_permissions():
    payload = UserPermissionsUpdateRequest(
        permissions=[PERM_DRUG_DISPENSE, PERM_DRUG_DISPENSE]
    )
    assert payload.permissions == [PERM_DRUG_DISPENSE]
    with pytest.raises(ValidationError):
        UserPermissionsUpdateRequest(permissions=[PERM_SYSTEM_CONFIG])
    with pytest.raises(ValidationError):
        UserPermissionsUpdateRequest(permissions=["unknown:permission"])


def test_inventory_schemas_validate_required_fields():
    drug = DrugCreateRequest(
        generic_name="Amoxicillin", manufacturer_name="Acme", dosage_form="CAPSULE",
        package_unit="BOX", min_unit="CAPSULE", package_size=12, specification="250mg",
    )
    batch = InventoryBatchCreateRequest(batch_number="B-1", expire_date="2030-01-01", purchase_price="1.20")
    assert drug.package_size == 12
    assert batch.quantity_min_unit if hasattr(batch, "quantity_min_unit") else batch.batch_number == "B-1"
    with pytest.raises(ValidationError):
        DrugCreateRequest(generic_name="", manufacturer_name="Acme", dosage_form="CAPSULE", package_unit="BOX", min_unit="CAPSULE", package_size=0, specification="250mg")


def test_prescription_rejects_duplicate_drug_rows_and_medical_record_defaults_allergy():
    drug_id = "019fd000-0000-7000-8000-000000000001"
    with pytest.raises(ValidationError):
        PrescriptionCreateRequest(
            prescription_no="RX-DUPLICATE",
            patient_id="019fd000-0000-7000-8000-000000000002",
            items=[
                PrescriptionItemCreateRequest(drug_id=drug_id, quantity_min_unit=1),
                PrescriptionItemCreateRequest(drug_id=drug_id, quantity_min_unit=2),
            ],
        )
    record = MedicalRecordCreateRequest(
        chief_complaint="Cough",
        diagnoses=[{"icd_code": "J00.000", "disease_name": "Acute nasopharyngitis", "description": "Cold"}],
        medical_advice="Rest",
    )
    assert record.allergy_history == "无已知过敏史"
