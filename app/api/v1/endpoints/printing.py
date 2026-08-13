"""Clinic identity and print bookkeeping for printed clinical documents.

Documents are rendered in the browser, so this module owns only the two things
the browser cannot: the clinic-wide header data, and the durable record of what
was printed. `print_records` carries the audit trigger, so an INSERT here is what
puts a print into the audit trail.
"""

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_any_permission, require_permission
from app.api.schemas.printing_schemas import (
    ClinicProfileResponse,
    ClinicProfileUpdateRequest,
    PrintRecordCreateRequest,
    PrintRecordResponse,
    PrintRecordSummaryResponse,
)
from app.domain.access import (
    PERM_MEDICAL_RECORD_READ,
    PERM_PRESCRIPTION_READ,
    PERM_RETAIL_ORDER_READ,
    PERM_SYSTEM_CONFIG,
)
from app.domain.access import has_permission
from app.domain.exceptions import InvalidRequestError, PermissionDeniedError, ResourceNotFoundError
from app.infrastructure.database.models import ClinicProfile, MedicalRecord, Prescription, PrintRecord, User
from app.shared.uploads import IMAGE_EXTENSIONS, read_upload, store_upload, unique_filename

router = APIRouter(prefix="/system", tags=["printing"])

LOGO_DIRECTORY = Path(__file__).resolve().parents[4] / "frontend" / "public" / "clinic"
MAX_LOGO_MEGABYTES = 2

# Each document kind is gated by the permission that already governs reading it,
# so printing never becomes a way around an existing read restriction.
DOCUMENT_READ_PERMISSIONS = {
    "PRESCRIPTION": PERM_PRESCRIPTION_READ,
    "RETAIL_RECEIPT": PERM_RETAIL_ORDER_READ,
    "MEDICAL_RECORD": PERM_MEDICAL_RECORD_READ,
}


def _load_profile(session: Session) -> ClinicProfile:
    """Return the singleton profile, creating the empty row on first access.

    Creating it lazily keeps the migration free of seed data and means a fresh
    deployment can read the profile before an administrator has filled it in.
    """
    profile = session.scalar(select(ClinicProfile).limit(1))
    if profile is None:
        profile = ClinicProfile(singleton=True)
        session.add(profile)
        session.commit()
        session.refresh(profile)
    return profile


def _assert_document_exists(session: Session, document_kind: str, document_id: UUID) -> None:
    """Refuse to record a print for something that does not exist."""
    if document_kind == "MEDICAL_RECORD":
        if session.get(MedicalRecord, document_id) is None:
            raise ResourceNotFoundError("Medical record does not exist.")
        return
    expected_order_type = "RETAIL" if document_kind == "RETAIL_RECEIPT" else "PRESCRIPTION"
    order = session.scalar(select(Prescription).where(Prescription.id == document_id, Prescription.order_type == expected_order_type))
    if order is None:
        raise ResourceNotFoundError("The document to print does not exist.")


@router.get("/clinic-profile", response_model=ClinicProfileResponse)
def get_clinic_profile(
    session: Session = Depends(get_database_session),
    _operator=Depends(
        require_any_permission(PERM_PRESCRIPTION_READ, PERM_RETAIL_ORDER_READ, PERM_MEDICAL_RECORD_READ, PERM_SYSTEM_CONFIG)
    ),
) -> ClinicProfile:
    # Readable by anyone who can print a document, since every header needs it.
    return _load_profile(session)


@router.put("/clinic-profile", response_model=ClinicProfileResponse)
def update_clinic_profile(
    payload: ClinicProfileUpdateRequest,
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_SYSTEM_CONFIG)),
) -> ClinicProfile:
    profile = _load_profile(session)
    profile.clinic_name = payload.clinic_name.strip()
    profile.license_no = payload.license_no.strip()
    profile.address = payload.address.strip()
    profile.phone = payload.phone.strip()
    profile.logo_path = (payload.logo_path or "").strip() or None
    profile.document_language = payload.document_language
    profile.receipt_footer_note = payload.receipt_footer_note.strip()
    session.commit()
    session.refresh(profile)
    return profile


@router.post("/clinic-profile/logo", status_code=status.HTTP_201_CREATED)
async def upload_clinic_logo(
    file: UploadFile = File(...),
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_SYSTEM_CONFIG)),
) -> dict:
    content = await read_upload(file, IMAGE_EXTENSIONS, MAX_LOGO_MEGABYTES)
    filename = unique_filename(file.filename, IMAGE_EXTENSIONS, fallback="logo")
    store_upload(LOGO_DIRECTORY, filename, content)
    profile = _load_profile(session)
    profile.logo_path = f"/clinic/{filename}"
    session.commit()
    return {"logo_path": profile.logo_path}


@router.get("/print-records", response_model=list[PrintRecordResponse])
def list_print_records(
    document_kind: str = Query(pattern=r"^(PRESCRIPTION|RETAIL_RECEIPT|MEDICAL_RECORD)$"),
    document_id: UUID = Query(),
    session: Session = Depends(get_database_session),
    operator: User = Depends(
        require_any_permission(PERM_PRESCRIPTION_READ, PERM_RETAIL_ORDER_READ, PERM_MEDICAL_RECORD_READ)
    ),
) -> list[PrintRecordResponse]:
    _require_document_permission(operator, document_kind)
    rows = list(
        session.scalars(
            select(PrintRecord)
            .where(PrintRecord.document_kind == document_kind, PrintRecord.document_id == document_id)
            .order_by(PrintRecord.copy_no)
        ).all()
    )
    names = _operator_names(session, [row.operator_id for row in rows])
    return [PrintRecordResponse.model_validate(row).model_copy(update={"operator_name": names.get(row.operator_id)}) for row in rows]


@router.get("/print-records/summary", response_model=PrintRecordSummaryResponse)
def get_print_record_summary(
    document_kind: str = Query(pattern=r"^(PRESCRIPTION|RETAIL_RECEIPT|MEDICAL_RECORD)$"),
    document_id: UUID = Query(),
    session: Session = Depends(get_database_session),
    operator: User = Depends(
        require_any_permission(PERM_PRESCRIPTION_READ, PERM_RETAIL_ORDER_READ, PERM_MEDICAL_RECORD_READ)
    ),
) -> PrintRecordSummaryResponse:
    """Cheap count used by detail views to label a document as already printed."""
    _require_document_permission(operator, document_kind)
    row = session.execute(
        select(func.count(PrintRecord.id), func.max(PrintRecord.created_at)).where(
            PrintRecord.document_kind == document_kind, PrintRecord.document_id == document_id
        )
    ).one()
    return PrintRecordSummaryResponse(document_kind=document_kind, document_id=document_id, copy_count=row[0] or 0, last_printed_at=row[1])


@router.post("/print-records", response_model=PrintRecordResponse, status_code=status.HTTP_201_CREATED)
def create_print_record(
    payload: PrintRecordCreateRequest,
    session: Session = Depends(get_database_session),
    operator: User = Depends(
        require_any_permission(PERM_PRESCRIPTION_READ, PERM_RETAIL_ORDER_READ, PERM_MEDICAL_RECORD_READ)
    ),
) -> PrintRecordResponse:
    """Record one sheet sent to a printer and return its copy number.

    Copy 1 is the original; anything higher is a reprint, which matters because a
    reprinted prescription can be dispensed twice. The count is taken under a row
    lock on the document so two concurrent prints cannot claim the same copy_no.
    """
    _require_document_permission(operator, payload.document_kind)
    _assert_document_exists(session, payload.document_kind, payload.document_id)
    # Serialise concurrent prints of the same document. Medical records are not
    # lockable through Prescription, so they fall back to the unique constraint.
    if payload.document_kind != "MEDICAL_RECORD":
        session.scalar(select(Prescription.id).where(Prescription.id == payload.document_id).with_for_update())
    used = session.scalar(
        select(func.coalesce(func.max(PrintRecord.copy_no), 0)).where(
            PrintRecord.document_kind == payload.document_kind, PrintRecord.document_id == payload.document_id
        )
    )
    record = PrintRecord(
        document_kind=payload.document_kind,
        document_id=payload.document_id,
        copy_no=(used or 0) + 1,
        paper=payload.paper,
        operator_id=operator.id,
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return PrintRecordResponse.model_validate(record).model_copy(update={"operator_name": operator.real_name})


def _require_document_permission(operator: User, document_kind: str) -> None:
    """Match the print permission to the document's own read permission.

    The route dependency only proves the caller can read *some* printable
    document; this narrows it to the kind actually being printed.
    """
    permission = DOCUMENT_READ_PERMISSIONS.get(document_kind)
    if permission is None:
        raise InvalidRequestError("Unknown document kind.")
    if not has_permission(operator.role, permission, operator.permission_overrides):
        raise PermissionDeniedError(f"Permission '{permission}' is required to print this document.")


def _operator_names(session: Session, operator_ids: list[UUID]) -> dict[UUID, str]:
    if not operator_ids:
        return {}
    rows = session.execute(select(User.id, User.real_name).where(User.id.in_(set(operator_ids)))).all()
    return {row[0]: row[1] for row in rows}
