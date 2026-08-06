from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.patient_schemas import MedicalRecordCreateRequest, MedicalRecordResponse, PatientCreateRequest, PatientResponse, PatientUpdateRequest
from app.api.schemas.pagination_schemas import PageResponse
from app.infrastructure.database.models import MedicalRecord, Patient, Prescription
from app.domain.exceptions import InvalidRequestError, PatientNotFoundError
from app.domain.access import (
    PERM_MEDICAL_RECORD_CREATE,
    PERM_MEDICAL_RECORD_READ,
    PERM_PATIENT_CREATE,
    PERM_PATIENT_MERGE,
    PERM_PATIENT_READ,
    PERM_PATIENT_UPDATE,
)

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("", response_model=PageResponse[PatientResponse])
def list_patients(search: str | None = Query(default=None, max_length=100), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_PATIENT_READ))) -> PageResponse[PatientResponse]:
    query = select(Patient).where(Patient.is_deleted.is_(False)).order_by(Patient.created_at.desc(), Patient.id.desc())
    if search:
        pattern = f"%{search}%"
        try:
            search_uuid = UUID(search.strip())
        except ValueError:
            search_uuid = None
        query = query.where((Patient.name.ilike(pattern)) | (Patient.phone.ilike(pattern)) | (Patient.id_card.ilike(pattern)) | ((Patient.id == search_uuid) if search_uuid else False))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return PageResponse(items=list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()), total=total, page=page, page_size=page_size)


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
def create_patient(request: Request, payload: PatientCreateRequest, session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_PATIENT_CREATE))) -> Patient:
    patient = Patient(name=payload.name, gender=payload.gender, phone=payload.phone, id_card=payload.id_card, metadata_=payload.metadata)
    session.add(patient)
    session.commit()
    session.refresh(patient)
    return patient


@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: UUID, session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_PATIENT_READ))) -> Patient:
    patient = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)))
    if patient is None:
        raise PatientNotFoundError("Patient does not exist.")
    return patient


@router.patch("/{patient_id}", response_model=PatientResponse)
def update_patient(request: Request, patient_id: UUID, payload: PatientUpdateRequest, session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_PATIENT_UPDATE))) -> Patient:
    patient = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)))
    if patient is None:
        raise PatientNotFoundError("Patient does not exist.")
    for field in ("name", "gender", "phone", "id_card"):
        value = getattr(payload, field)
        if value is not None:
            setattr(patient, field, value)
    if payload.metadata is not None:
        patient.metadata_ = payload.metadata
    session.commit()
    session.refresh(patient)
    return patient


@router.post("/{patient_id}/merge/{duplicate_id}", response_model=PatientResponse)
def merge_patient(request: Request, patient_id: UUID, duplicate_id: UUID, session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_PATIENT_MERGE))) -> Patient:
    if patient_id == duplicate_id:
        raise InvalidRequestError("A patient cannot be merged with itself.")
    locked = session.scalars(
        select(Patient)
        .where(Patient.id.in_([patient_id, duplicate_id]))
        .order_by(Patient.id)
        .with_for_update()
    ).all()
    patients_by_id = {patient.id: patient for patient in locked}
    target = patients_by_id.get(patient_id)
    duplicate = patients_by_id.get(duplicate_id)
    if target is not None and target.is_deleted:
        target = None
    if duplicate is not None and duplicate.is_deleted:
        duplicate = None
    if target is None or duplicate is None:
        raise PatientNotFoundError("Both patients must exist and be active.")
    session.query(Prescription).filter(Prescription.patient_id == duplicate_id).update({Prescription.patient_id: patient_id})
    duplicate_records = session.scalars(
        select(MedicalRecord)
        .where(MedicalRecord.patient_id == duplicate_id)
        .order_by(MedicalRecord.id)
        .with_for_update()
    ).all()
    for record in duplicate_records:
        record.patient_id = patient_id
    duplicate.is_deleted = True
    duplicate.merged_into_id = patient_id
    duplicate.deleted_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(target)
    return target


@router.get("/{patient_id}/medical-records", response_model=PageResponse[MedicalRecordResponse])
def list_medical_records(patient_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_MEDICAL_RECORD_READ))) -> PageResponse[MedicalRecordResponse]:
    if session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False))) is None:
        raise PatientNotFoundError("Patient does not exist.")
    query = select(MedicalRecord).where(MedicalRecord.patient_id == patient_id).order_by(MedicalRecord.id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return PageResponse(items=list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()), total=total, page=page, page_size=page_size)


@router.post("/{patient_id}/medical-records", response_model=MedicalRecordResponse, status_code=status.HTTP_201_CREATED)
def create_medical_record(request: Request, patient_id: UUID, payload: MedicalRecordCreateRequest, session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_MEDICAL_RECORD_CREATE))) -> MedicalRecord:
    patient = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)))
    if patient is None:
        raise PatientNotFoundError("Patient does not exist.")
    record = MedicalRecord(patient_id=patient_id, author_id=user.id, chief_complaint=payload.chief_complaint, diagnosis=payload.diagnosis, details=payload.details)
    session.add(record)
    session.commit()
    session.refresh(record)
    return record
