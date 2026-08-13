from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


def age_on(birth_date: date, today: date) -> int:
    """Completed years between a birth date and a reference date."""
    had_birthday = (today.month, today.day) >= (birth_date.month, birth_date.day)
    return today.year - birth_date.year - (0 if had_birthday else 1)


def _validate_birth_date(birth_date: date) -> None:
    today = date.today()
    if birth_date > today:
        raise ValueError("Birth date cannot be in the future.")
    if age_on(birth_date, today) >= 200:
        raise ValueError("Birth date is not plausible.")


class PatientCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    gender: str = Field(default="UNKNOWN", pattern="^(UNKNOWN|MALE|FEMALE)$")
    phone: str | None = Field(default=None, max_length=20)
    id_card: str | None = Field(default=None, max_length=20)
    birth_date: date | None = None
    # Required, because a prescription sheet must state an age. When a birth date is
    # supplied it wins and any age sent alongside it is recalculated, so the two can
    # never disagree.
    age: int | None = Field(default=None, ge=0, lt=200)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def resolve_age(self) -> "PatientCreateRequest":
        if self.birth_date is not None:
            _validate_birth_date(self.birth_date)
            self.age = age_on(self.birth_date, date.today())
        elif self.age is None:
            raise ValueError("Provide a birth date or an age.")
        return self


class MedicalRecordCreateRequest(BaseModel):
    chief_complaint: str = Field(min_length=1, max_length=1000)
    diagnosis: str | None = Field(default=None, max_length=2000)
    diagnoses: list["DiagnosisSnapshotRequest"] = Field(min_length=1)
    height_cm: float | None = Field(default=None, gt=0, le=300)
    weight_kg: float | None = Field(default=None, gt=0, le=500)
    temperature_c: float | None = Field(default=None, gt=25, le=45)
    pulse: int | None = Field(default=None, gt=0, le=300)
    systolic_bp: int | None = Field(default=None, gt=0, le=300)
    diastolic_bp: int | None = Field(default=None, gt=0, le=300)
    current_history: str | None = Field(default=None, max_length=4000)
    past_history: str | None = Field(default=None, max_length=4000)
    medical_advice: str | None = Field(default=None, max_length=4000)
    allergy_history: str = Field(default="无已知过敏史", max_length=2000)
    details: dict[str, Any] = Field(default_factory=dict)


class DiagnosisSnapshotRequest(BaseModel):
    icd_code: str = Field(min_length=3, max_length=32)
    description: str = Field(min_length=1, max_length=2000)


class MedicalRecordUpdateRequest(MedicalRecordCreateRequest):
    pass


class MedicalRecordAddendumRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class PatientUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    gender: str | None = Field(default=None, pattern="^(UNKNOWN|MALE|FEMALE)$")
    phone: str | None = Field(default=None, max_length=20)
    id_card: str | None = Field(default=None, max_length=20)
    birth_date: date | None = None
    age: int | None = Field(default=None, ge=0, lt=200)
    metadata: dict[str, Any] | None = None

    @model_validator(mode="after")
    def resolve_age(self) -> "PatientUpdateRequest":
        # A birth date always dictates the age, so editing one updates the other.
        if self.birth_date is not None:
            _validate_birth_date(self.birth_date)
            self.age = age_on(self.birth_date, date.today())
        return self


class PatientResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    name: str
    gender: str
    phone: str | None
    id_card: str | None
    birth_date: date | None = None
    age: int
    metadata: dict[str, Any] = Field(validation_alias="metadata_")


class MedicalRecordResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    patient_id: UUID
    author_id: UUID
    # The record's own author, printed as the attending physician.
    author_name: str | None = None
    chief_complaint: str | None
    diagnosis: str | None
    diagnoses: list["DiagnosisSnapshotResponse"] = Field(default_factory=list)
    height_cm: float | None
    weight_kg: float | None
    temperature_c: float | None
    pulse: int | None
    systolic_bp: int | None
    diastolic_bp: int | None
    current_history: str | None
    past_history: str | None
    medical_advice: str | None
    allergy_history: str
    details: dict[str, Any]
    created_at: datetime
    is_locked: bool = False
    allows_addendum: bool = False
    addenda: list["MedicalRecordAddendumResponse"] = Field(default_factory=list)


class DiagnosisSnapshotResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    sequence_no: int
    icd_code: str
    disease_name: str
    description: str
    is_primary: bool = False


class MedicalRecordAddendumResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    medical_record_id: UUID
    author_id: UUID
    author_name: str | None = None
    content: str
    created_at: datetime
