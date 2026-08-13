from decimal import Decimal
from datetime import date, datetime
from pydantic import BaseModel, Field, model_validator
from uuid import UUID

from app.domain.prescriptions import PrescriptionGroupType, PrescriptionItemRole, PrescriptionStatus, expected_group_quantity


class DispensePrescriptionResponse(BaseModel):
    prescription_id: UUID
    dispensed_item_count: int = Field(ge=0)
    status: PrescriptionStatus = PrescriptionStatus.DISPENSED


class PrescriptionItemCreateRequest(BaseModel):
    drug_id: UUID
    quantity_min_unit: int = Field(gt=0)
    usage: str | None = Field(default=None, max_length=255)
    role: PrescriptionItemRole | None = None
    dose_per_admin: int | None = Field(default=None, gt=0)


class PrescriptionGroupCreateRequest(BaseModel):
    group_type: PrescriptionGroupType = PrescriptionGroupType.SINGLE
    route: str | None = Field(default=None, max_length=30)
    frequency: str | None = Field(default=None, max_length=20)
    days: int = Field(default=1, gt=0, le=90)
    drip_rate: int | None = Field(default=None, gt=0, le=999)
    group_note: str | None = Field(default=None, max_length=255)
    items: list[PrescriptionItemCreateRequest] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_group_shape(self) -> "PrescriptionGroupCreateRequest":
        drug_ids = [item.drug_id for item in self.items]
        if len(drug_ids) != len(set(drug_ids)):
            raise ValueError("A group cannot contain the same drug more than once.")
        if self.group_type is PrescriptionGroupType.SINGLE:
            if len(self.items) != 1:
                raise ValueError("A single-drug group must contain exactly one drug.")
            if self.items[0].role not in (None, PrescriptionItemRole.SINGLE):
                raise ValueError("A single-drug group cannot contain solvents or additives.")
            if self.drip_rate is not None:
                raise ValueError("Drip rate only applies to infusion groups.")
        else:
            solvents = [item for item in self.items if item.role is PrescriptionItemRole.SOLVENT]
            if len(solvents) != 1:
                raise ValueError("An infusion group must contain exactly one solvent.")
            if any(item.role is PrescriptionItemRole.SINGLE for item in self.items):
                raise ValueError("Infusion items must be marked as solvent or additive.")
            if self.items[0].role is not PrescriptionItemRole.SOLVENT:
                raise ValueError("The solvent must be the first item of an infusion group.")
        for item in self.items:
            if item.dose_per_admin is None:
                continue
            expected = expected_group_quantity(item.dose_per_admin, self.frequency, self.days)
            if item.quantity_min_unit != expected:
                raise ValueError("Item quantity must equal dose per administration multiplied by frequency and days.")
        return self


class PrescriptionCreateRequest(BaseModel):
    prescription_no: str = Field(min_length=1, max_length=50)
    patient_id: UUID
    medical_record_id: UUID | None = None
    items: list[PrescriptionItemCreateRequest] = Field(default_factory=list)
    groups: list[PrescriptionGroupCreateRequest] = Field(default_factory=list)
    usage_summary: str | None = Field(default=None, max_length=1000)
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def normalize_groups(self) -> "PrescriptionCreateRequest":
        self.groups = _normalize_groups(self.items, self.groups)
        self.items = []
        return self


def _normalize_groups(items: list[PrescriptionItemCreateRequest], groups: list[PrescriptionGroupCreateRequest]) -> list[PrescriptionGroupCreateRequest]:
    """Fold the legacy flat `items` payload into single-drug groups.

    Older clients (and retail-style callers) post a flat item list. Each of those
    items becomes its own SINGLE group so the rest of the pipeline only ever sees
    groups. Mixing both shapes in one request is rejected as ambiguous.
    """
    if items and groups:
        raise ValueError("Provide either a flat item list or grouped items, not both.")
    if groups:
        # A drug may repeat across infusion groups (the same solvent in every bottle),
        # but two single-drug lines for the same drug are a data-entry mistake.
        single_drug_ids = [item.drug_id for group in groups if group.group_type is PrescriptionGroupType.SINGLE for item in group.items]
        if len(single_drug_ids) != len(set(single_drug_ids)):
            raise ValueError("A drug may appear in only one single-drug line; adjust its quantity instead.")
        return groups
    if not items:
        raise ValueError("A prescription must contain at least one drug.")
    legacy_drug_ids = [item.drug_id for item in items]
    if len(legacy_drug_ids) != len(set(legacy_drug_ids)):
        raise ValueError("A prescription cannot contain the same drug more than once.")
    return [
        PrescriptionGroupCreateRequest(group_type=PrescriptionGroupType.SINGLE, items=[item.model_copy(update={"role": PrescriptionItemRole.SINGLE})])
        for item in items
    ]


class PrescriptionResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    prescription_no: str
    patient_id: UUID | None
    doctor_id: UUID
    medical_record_id: UUID | None = None
    status: PrescriptionStatus
    total_amount: Decimal
    usage_summary: str | None
    cancellation_reason: str | None
    created_at: datetime
    patient_name: str | None = None
    doctor_name: str | None = None
    payment_id: UUID | None = None
    payment_status: str | None = None
    payment_channel: str | None = None
    paid_at: datetime | None = None
    # Refunds are recorded as their own orders, so a refund state is derived from
    # them rather than stored on the prescription: the status column stays a pure
    # fulfilment state and cannot fall out of step with the refund ledger.
    refunded_amount: Decimal = Decimal("0")
    refund_state: str = "NONE"
    dispensed_by_name: str | None = None
    order_type: str = "PRESCRIPTION"


class PrescriptionItemResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    drug_id: UUID
    group_id: UUID | None = None
    quantity_min_unit: int
    role: str | None = None
    dose_per_admin: int | None = None
    snapshot_unit_price: Decimal
    snapshot_name: str
    snapshot_specification: str
    usage: str | None
    # Read from the live drug record rather than snapshotted: a printed sheet must
    # name the generic drug alongside the brand, and the dispensing category decides
    # how the prescription is classified. These are catalogue facts about the SKU,
    # not priced terms of the order, so the current value is the correct one.
    generic_name: str | None = None
    product_name: str | None = None
    dosage_form: str | None = None
    min_unit: str | None = None
    dispensing_category: str | None = None
    batch_allocations: list["PrescriptionBatchAllocationResponse"] = Field(default_factory=list)


class PrescriptionBatchAllocationResponse(BaseModel):
    batch_id: UUID
    batch_number: str
    expire_date: date
    quantity_min_unit: int
    allocation_type: str


class PrescriptionGroupResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    group_no: int
    group_type: str
    route: str | None = None
    frequency: str | None = None
    days: int
    drip_rate: int | None = None
    group_note: str | None = None
    items: list[PrescriptionItemResponse] = Field(default_factory=list)


class PrescriptionDiagnosisResponse(BaseModel):
    """A diagnosis copied from the linked medical record onto the prescription."""
    icd_code: str
    disease_name: str
    is_primary: bool = False


class PrescriptionDetailResponse(PrescriptionResponse):
    items: list[PrescriptionItemResponse]
    groups: list[PrescriptionGroupResponse] = Field(default_factory=list)
    # A prescription sheet carries the diagnosis it was written against, which lives
    # on the linked medical record rather than the order itself.
    diagnoses: list[PrescriptionDiagnosisResponse] = Field(default_factory=list)


class PrescriptionUpdateRequest(BaseModel):
    items: list[PrescriptionItemCreateRequest] = Field(default_factory=list)
    groups: list[PrescriptionGroupCreateRequest] = Field(default_factory=list)
    usage_summary: str | None = Field(default=None, max_length=1000)
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def normalize_groups(self) -> "PrescriptionUpdateRequest":
        self.groups = _normalize_groups(self.items, self.groups)
        self.items = []
        return self
