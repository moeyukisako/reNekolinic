from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, get_current_user
from app.api.schemas.patient_schemas import MedicalRecordCreateRequest, MedicalRecordResponse, PatientCreateRequest, PatientResponse, PatientUpdateRequest
from app.infrastructure.database.models import MedicalRecord, Patient, Prescription

router = APIRouter(prefix="/patients", tags=["patients"])


def _set_audit_context(session: Session, operator_id: UUID) -> None:
    session.execute(
        text("SELECT set_config('application.current_operator_id', :operator_id, true)"),
        {"operator_id": str(operator_id)},
    )


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
def create_patient(payload: PatientCreateRequest, session: Session = Depends(get_database_session), _user=Depends(get_current_user)) -> Patient:
    _set_audit_context(session, _user.id)
    patient = Patient(name=payload.name, gender=payload.gender, phone=payload.phone, id_card=payload.id_card, metadata_=payload.metadata)
    session.add(patient)
    session.commit()
    session.refresh(patient)
    return patient


@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: UUID, session: Session = Depends(get_database_session), _user=Depends(get_current_user)) -> Patient:
    patient = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)))
    if patient is None:
        from app.domain.exceptions import PatientNotFoundError
        raise PatientNotFoundError("Patient does not exist.")
    return patient


@router.patch("/{patient_id}", response_model=PatientResponse)
def update_patient(patient_id: UUID, payload: PatientUpdateRequest, session: Session = Depends(get_database_session), _user=Depends(get_current_user)) -> Patient:
    _set_audit_context(session, _user.id)
    patient = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)))
    if patient is None:
        from app.domain.exceptions import PatientNotFoundError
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
def merge_patient(patient_id: UUID, duplicate_id: UUID, session: Session = Depends(get_database_session), _user=Depends(get_current_user)) -> Patient:
    _set_audit_context(session, _user.id)
    if patient_id == duplicate_id:
        from app.domain.exceptions import InvalidRequestError
        raise InvalidRequestError("A patient cannot be merged with itself.")
    target = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)).with_for_update())
    duplicate = session.scalar(select(Patient).where(Patient.id == duplicate_id, Patient.is_deleted.is_(False)).with_for_update())
    if target is None or duplicate is None:
        from app.domain.exceptions import PatientNotFoundError
        raise PatientNotFoundError("Both patients must exist and be active.")
    session.query(Prescription).filter(Prescription.patient_id == duplicate_id).update({Prescription.patient_id: patient_id})
    next_version = session.scalar(
        select(MedicalRecord.version)
        .where(MedicalRecord.patient_id == patient_id)
        .order_by(MedicalRecord.version.desc())
        .limit(1)
    ) or 0
    duplicate_records = session.scalars(
        select(MedicalRecord)
        .where(MedicalRecord.patient_id == duplicate_id)
        .order_by(MedicalRecord.version, MedicalRecord.id)
        .with_for_update()
    ).all()
    for record in duplicate_records:
        next_version += 1
        record.patient_id = patient_id
        record.version = next_version
    duplicate.is_deleted = True
    duplicate.merged_into_id = patient_id
    duplicate.deleted_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(target)
    return target


@router.get("/{patient_id}/medical-records", response_model=list[MedicalRecordResponse])
def list_medical_records(patient_id: UUID, session: Session = Depends(get_database_session), _user=Depends(get_current_user)) -> list[MedicalRecord]:
    return list(session.scalars(select(MedicalRecord).where(MedicalRecord.patient_id == patient_id).order_by(MedicalRecord.version)).all())


@router.post("/{patient_id}/medical-records", response_model=MedicalRecordResponse, status_code=status.HTTP_201_CREATED)
def create_medical_record(patient_id: UUID, payload: MedicalRecordCreateRequest, session: Session = Depends(get_database_session), user=Depends(get_current_user)) -> MedicalRecord:
    _set_audit_context(session, user.id)
    patient = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)))
    if patient is None:
        from app.domain.exceptions import PatientNotFoundError
        raise PatientNotFoundError("Patient does not exist.")
    latest = session.scalar(select(MedicalRecord.version).where(MedicalRecord.patient_id == patient_id).order_by(MedicalRecord.version.desc()).limit(1))
    record = MedicalRecord(patient_id=patient_id, version=(latest or 0) + 1, author_id=user.id, chief_complaint=payload.chief_complaint, diagnosis=payload.diagnosis, details=payload.details)
    session.add(record)
    session.commit()
    session.refresh(record)
    return record