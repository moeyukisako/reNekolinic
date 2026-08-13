from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

DOCUMENT_KINDS = ("PRESCRIPTION", "RETAIL_RECEIPT", "MEDICAL_RECORD")


class ClinicProfileResponse(BaseModel):
    """The clinic identity printed on every document header."""
    model_config = {"from_attributes": True}
    clinic_name: str
    license_no: str
    address: str
    phone: str
    logo_path: str | None = None
    document_language: str
    receipt_footer_note: str


class ClinicProfileUpdateRequest(BaseModel):
    clinic_name: str = Field(default="", max_length=200)
    license_no: str = Field(default="", max_length=100)
    address: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=50)
    # Cleared by sending an empty string; the endpoint normalises that to NULL.
    logo_path: str | None = Field(default=None, max_length=300)
    document_language: str = Field(default="zh-CN", pattern=r"^(zh-CN|en-US|ja-JP)$")
    receipt_footer_note: str = Field(default="", max_length=300)


class PrintRecordResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    document_kind: str
    document_id: UUID
    copy_no: int
    paper: str
    operator_id: UUID
    created_at: datetime
    operator_name: str | None = None


class PrintRecordCreateRequest(BaseModel):
    document_kind: str = Field(pattern=r"^(PRESCRIPTION|RETAIL_RECEIPT|MEDICAL_RECORD)$")
    document_id: UUID
    paper: str = Field(max_length=20)


class PrintRecordSummaryResponse(BaseModel):
    """How many times a document has been printed, and when it was last printed."""
    document_kind: str
    document_id: UUID
    copy_count: int
    last_printed_at: datetime | None = None
