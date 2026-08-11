from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class PatientCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    gender: str = Field(default="UNKNOWN", pattern="^(UNKNOWN|MALE|FEMALE)$")
    phone: str | None = Field(default=None, max_length=20)
    id_card: str | None = Field(default=None, max_length=20)
    metadata: dict[str, Any] = Field(default_factory=dict)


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
    metadata: dict[str, Any] | None = None


class PatientResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    name: str
    gender: str
    phone: str | None
    id_card: str | None
    metadata: dict[str, Any] = Field(validation_alias="metadata_")


class MedicalRecordResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    patient_id: UUID
    author_id: UUID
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
