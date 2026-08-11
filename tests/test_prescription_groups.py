from pydantic import ValidationError
import pytest

from app.api.schemas.prescription_schemas import PrescriptionCreateRequest, PrescriptionUpdateRequest
from app.api.schemas.retail_schemas import RetailOrderCreateRequest
from app.domain.prescriptions import PrescriptionGroupType, PrescriptionItemRole, expected_group_quantity

SOLVENT = "019fd000-0000-7000-8000-00000000a001"
ADDITIVE = "019fd000-0000-7000-8000-00000000a002"
OTHER = "019fd000-0000-7000-8000-00000000a003"
PATIENT = "019fd000-0000-7000-8000-00000000b001"


def _group(**overrides) -> dict:
    group = {
        "group_type": "INFUSION",
        "route": "IV_DRIP",
        "frequency": "QD",
        "days": 3,
        "drip_rate": 60,
        "items": [
            {"drug_id": SOLVENT, "quantity_min_unit": 3, "dose_per_admin": 1, "role": "SOLVENT"},
            {"drug_id": ADDITIVE, "quantity_min_unit": 6, "dose_per_admin": 2, "role": "ADDITIVE"},
        ],
    }
    group.update(overrides)
    return group


def _create(**overrides) -> PrescriptionCreateRequest:
    payload = {"prescription_no": "RX-GROUP", "patient_id": PATIENT, "groups": [_group()]}
    payload.update(overrides)
    return PrescriptionCreateRequest.model_validate(payload)


def test_frequency_multiplier_drives_the_dispensed_quantity():
    assert expected_group_quantity(2, "BID", 3) == 12
    assert expected_group_quantity(1, None, 2) == 2
    assert expected_group_quantity(1, "UNKNOWN-CODE", 4) == 4


def test_infusion_group_keeps_solvent_first_and_marks_additives():
    created = _create()
    group = created.groups[0]
    assert group.group_type is PrescriptionGroupType.INFUSION
    assert [item.role for item in group.items] == [PrescriptionItemRole.SOLVENT, PrescriptionItemRole.ADDITIVE]
    assert created.items == []


def test_flat_item_payload_becomes_single_drug_groups():
    created = _create(groups=[], items=[{"drug_id": SOLVENT, "quantity_min_unit": 4}])
    assert len(created.groups) == 1
    assert created.groups[0].group_type is PrescriptionGroupType.SINGLE
    assert created.groups[0].items[0].role is PrescriptionItemRole.SINGLE


def test_the_same_drug_may_repeat_across_infusion_groups():
    created = _create(groups=[_group(), _group(items=[{"drug_id": SOLVENT, "quantity_min_unit": 3, "dose_per_admin": 1, "role": "SOLVENT"}])])
    assert len(created.groups) == 2


def test_a_drug_may_not_repeat_across_single_drug_lines():
    with pytest.raises(ValidationError):
        _create(groups=[
            {"group_type": "SINGLE", "items": [{"drug_id": OTHER, "quantity_min_unit": 1}]},
            {"group_type": "SINGLE", "items": [{"drug_id": OTHER, "quantity_min_unit": 2}]},
        ])


def test_quantity_must_match_dose_frequency_and_days():
    with pytest.raises(ValidationError):
        _create(groups=[_group(frequency="BID", items=[{"drug_id": SOLVENT, "quantity_min_unit": 3, "dose_per_admin": 1, "role": "SOLVENT"}])])


def test_quantity_is_free_when_no_dose_is_given():
    created = _create(groups=[_group(items=[{"drug_id": SOLVENT, "quantity_min_unit": 7, "role": "SOLVENT"}])])
    assert created.groups[0].items[0].quantity_min_unit == 7


@pytest.mark.parametrize(
    "group",
    [
        _group(items=[{"drug_id": ADDITIVE, "quantity_min_unit": 1, "role": "ADDITIVE"}]),
        _group(items=[{"drug_id": SOLVENT, "quantity_min_unit": 1, "role": "SOLVENT"}, {"drug_id": ADDITIVE, "quantity_min_unit": 1, "role": "SOLVENT"}]),
        _group(items=[{"drug_id": ADDITIVE, "quantity_min_unit": 1, "role": "ADDITIVE"}, {"drug_id": SOLVENT, "quantity_min_unit": 1, "role": "SOLVENT"}]),
        _group(items=[{"drug_id": SOLVENT, "quantity_min_unit": 1, "role": "SOLVENT"}, {"drug_id": SOLVENT, "quantity_min_unit": 1, "role": "ADDITIVE"}]),
    ],
    ids=["no-solvent", "two-solvents", "solvent-not-first", "duplicate-in-group"],
)
def test_infusion_group_shape_is_enforced(group):
    with pytest.raises(ValidationError):
        _create(groups=[group])


def test_single_group_holds_one_drug_without_a_drip_rate():
    with pytest.raises(ValidationError):
        _create(groups=[{"group_type": "SINGLE", "items": [{"drug_id": SOLVENT, "quantity_min_unit": 1}, {"drug_id": ADDITIVE, "quantity_min_unit": 1}]}])
    with pytest.raises(ValidationError):
        _create(groups=[{"group_type": "SINGLE", "drip_rate": 40, "items": [{"drug_id": SOLVENT, "quantity_min_unit": 1}]}])


def test_mixing_flat_items_and_groups_is_ambiguous():
    with pytest.raises(ValidationError):
        _create(items=[{"drug_id": OTHER, "quantity_min_unit": 1}])


def test_an_order_must_contain_at_least_one_drug():
    with pytest.raises(ValidationError):
        _create(groups=[])
    with pytest.raises(ValidationError):
        PrescriptionUpdateRequest.model_validate({"items": [], "groups": []})


def test_update_accepts_groups_and_normalises_legacy_items():
    updated = PrescriptionUpdateRequest.model_validate({"groups": [_group()]})
    assert len(updated.groups[0].items) == 2
    legacy = PrescriptionUpdateRequest.model_validate({"items": [{"drug_id": SOLVENT, "quantity_min_unit": 2}]})
    assert legacy.groups[0].group_type is PrescriptionGroupType.SINGLE


def test_retail_orders_reject_infusion_grouping_fields():
    with pytest.raises(ValidationError):
        RetailOrderCreateRequest.model_validate({"items": [{"drug_id": SOLVENT, "quantity_min_unit": 1, "role": "SOLVENT"}]})
    with pytest.raises(ValidationError):
        RetailOrderCreateRequest.model_validate({"items": [{"drug_id": SOLVENT, "quantity_min_unit": 1, "dose_per_admin": 1}]})
    assert RetailOrderCreateRequest.model_validate({"items": [{"drug_id": SOLVENT, "quantity_min_unit": 1}]}).items[0].role is None


class _FakeDrug:
    def __init__(self, injection_role: str) -> None:
        self.injection_role = injection_role


def _roles(solvent: str, additive: str) -> dict:
    from uuid import UUID

    return {UUID(SOLVENT): _FakeDrug(solvent), UUID(ADDITIVE): _FakeDrug(additive)}


def test_infusion_group_requires_a_declared_solvent_and_injectables():
    from app.api.v1.endpoints.prescriptions import _assert_injection_roles
    from app.domain.exceptions import InvalidRequestError

    groups = _create().groups
    _assert_injection_roles(groups, _roles("SOLVENT", "ADDITIVE"))
    # A carrier may also be mixed into another bottle, so SOLVENT is accepted there.
    _assert_injection_roles(groups, _roles("SOLVENT", "SOLVENT"))
    with pytest.raises(InvalidRequestError):
        _assert_injection_roles(groups, _roles("NONE", "ADDITIVE"))
    with pytest.raises(InvalidRequestError):
        _assert_injection_roles(groups, _roles("ADDITIVE", "ADDITIVE"))
    with pytest.raises(InvalidRequestError):
        _assert_injection_roles(groups, _roles("SOLVENT", "NONE"))


def test_single_drug_groups_ignore_the_injection_role_gate():
    from app.api.v1.endpoints.prescriptions import _assert_injection_roles

    single = _create(groups=[{"group_type": "SINGLE", "route": "PO", "frequency": "TID", "days": 1, "items": [{"drug_id": SOLVENT, "quantity_min_unit": 3, "dose_per_admin": 1}]}])
    _assert_injection_roles(single.groups, _roles("NONE", "NONE"))
