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
    chief_complaint: str | None = Field(default=None, max_length=1000)
    diagnosis: str | None = Field(default=None, max_length=2000)
    details: dict[str, Any] = Field(default_factory=dict)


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
    details: dict[str, Any]
    created_at: datetime
