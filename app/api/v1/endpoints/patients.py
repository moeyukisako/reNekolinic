from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.patient_schemas import DiagnosisSnapshotResponse, MedicalRecordAddendumRequest, MedicalRecordAddendumResponse, MedicalRecordCreateRequest, MedicalRecordResponse, MedicalRecordUpdateRequest, PatientCreateRequest, PatientResponse, PatientUpdateRequest
from app.api.schemas.pagination_schemas import PageResponse
from app.infrastructure.database.models import IcdCode, MedicalRecord, MedicalRecordAddendum, MedicalRecordDiagnosis, Patient, Prescription, User
from app.domain.exceptions import InvalidRequestError, InvalidStateTransitionError, PatientNotFoundError, ResourceNotFoundError
from app.domain.access import (
    PERM_MEDICAL_RECORD_CREATE,
    PERM_MEDICAL_RECORD_UPDATE,
    PERM_MEDICAL_RECORD_READ,
    PERM_PATIENT_CREATE,
    PERM_PATIENT_MERGE,
    PERM_PATIENT_READ,
    PERM_PATIENT_UPDATE,
)

router = APIRouter(prefix="/patients", tags=["patients"])


def _authoritative_diagnoses(session: Session, diagnoses):
    codes = [item.icd_code.strip().upper() for item in diagnoses]
    if len(codes) != len(set(codes)):
        raise InvalidRequestError("A medical record cannot contain the same ICD code more than once.")
    rows = {row.code: row for row in session.scalars(select(IcdCode).where(IcdCode.code.in_(codes), IcdCode.is_active.is_(True))).all()}
    missing = [code for code in codes if code not in rows]
    if missing:
        raise InvalidRequestError("Every diagnosis must be selected from the ICD-10 catalogue.", details={"missing_codes": missing})
    return list(zip(diagnoses, [rows[code] for code in codes]))


def _medical_record_response(session: Session, record: MedicalRecord) -> MedicalRecordResponse:
    linked_non_draft = session.scalar(
        select(Prescription.id).where(
            Prescription.medical_record_id == record.id,
            Prescription.status != "DRAFT",
        )
    ) is not None
    latest_record_id = session.scalar(
        select(MedicalRecord.id)
        .where(MedicalRecord.patient_id == record.patient_id)
        .order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc())
    )
    is_latest = latest_record_id == record.id
    locked = linked_non_draft or not is_latest
    diagnoses = list(session.scalars(select(MedicalRecordDiagnosis).where(MedicalRecordDiagnosis.medical_record_id == record.id).order_by(MedicalRecordDiagnosis.sequence_no, MedicalRecordDiagnosis.id)).all())
    addenda_rows = session.execute(
        select(MedicalRecordAddendum, User.real_name)
        .join(User, User.id == MedicalRecordAddendum.author_id)
        .where(MedicalRecordAddendum.medical_record_id == record.id)
        .order_by(MedicalRecordAddendum.created_at, MedicalRecordAddendum.id)
    ).all()
    return MedicalRecordResponse.model_validate({
        **{column.name: getattr(record, column.name) for column in record.__table__.columns},
        "author_name": session.scalar(select(User.real_name).where(User.id == record.author_id)),
        "diagnosis": diagnoses[0].disease_name if diagnoses else record.diagnosis,
        "diagnoses": [
            {**DiagnosisSnapshotResponse.model_validate(diagnosis).model_dump(), "is_primary": index == 0}
            for index, diagnosis in enumerate(diagnoses)
        ],
        "is_locked": locked,
        # Historical records are immutable, including addenda.  Only the
        # patient's current record may receive a post-confirmation addendum.
        "allows_addendum": linked_non_draft and is_latest,
        "addenda": [
            {**MedicalRecordAddendumResponse.model_validate(addendum).model_dump(), "author_name": author_name}
            for addendum, author_name in addenda_rows
        ],
    })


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
    patient = Patient(name=payload.name, gender=payload.gender, phone=payload.phone, id_card=payload.id_card, birth_date=payload.birth_date, age=payload.age, metadata_=payload.metadata)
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
    for field in ("name", "gender", "phone", "id_card", "birth_date", "age"):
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
    query = select(MedicalRecord).where(MedicalRecord.patient_id == patient_id).order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc())
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    return PageResponse(items=[_medical_record_response(session, row) for row in rows], total=total, page=page, page_size=page_size)


@router.post("/{patient_id}/medical-records", response_model=MedicalRecordResponse, status_code=status.HTTP_201_CREATED)
def create_medical_record(request: Request, patient_id: UUID, payload: MedicalRecordCreateRequest, session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_MEDICAL_RECORD_CREATE))) -> MedicalRecordResponse:
    patient = session.scalar(select(Patient).where(Patient.id == patient_id, Patient.is_deleted.is_(False)))
    if patient is None:
        raise PatientNotFoundError("Patient does not exist.")
    authoritative = _authoritative_diagnoses(session, payload.diagnoses)
    record = MedicalRecord(
        patient_id=patient_id,
        author_id=user.id,
        chief_complaint=payload.chief_complaint,
        diagnosis=authoritative[0][1].disease_name,
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        temperature_c=payload.temperature_c,
        pulse=payload.pulse,
        systolic_bp=payload.systolic_bp,
        diastolic_bp=payload.diastolic_bp,
        current_history=payload.current_history,
        past_history=payload.past_history,
        medical_advice=payload.medical_advice,
        allergy_history=payload.allergy_history or "无已知过敏史",
        details=payload.details,
    )
    session.add(record)
    session.flush()
    for sequence_no, (diagnosis, icd) in enumerate(authoritative, start=1):
        session.add(MedicalRecordDiagnosis(medical_record_id=record.id, sequence_no=sequence_no, icd_code=icd.code, disease_name=icd.disease_name, description=diagnosis.description))
    session.commit()
    session.refresh(record)
    return _medical_record_response(session, record)


@router.patch("/{patient_id}/medical-records/{record_id}", response_model=MedicalRecordResponse)
def update_medical_record(request: Request, patient_id: UUID, record_id: UUID, payload: MedicalRecordUpdateRequest, session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_MEDICAL_RECORD_UPDATE))) -> MedicalRecordResponse:
    record = session.scalar(select(MedicalRecord).where(MedicalRecord.id == record_id, MedicalRecord.patient_id == patient_id).with_for_update())
    if record is None:
        raise ResourceNotFoundError("Medical record does not exist.")
    latest_record_id = session.scalar(
        select(MedicalRecord.id)
        .where(MedicalRecord.patient_id == patient_id)
        .order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc())
    )
    if latest_record_id != record.id:
        raise InvalidStateTransitionError("Historical medical records are read-only.")
    if session.scalar(select(Prescription.id).where(Prescription.medical_record_id == record.id, Prescription.status != "DRAFT")) is not None:
        raise InvalidStateTransitionError("Medical records cannot be edited after a prescription is confirmed.")
    authoritative = _authoritative_diagnoses(session, payload.diagnoses)
    record.chief_complaint = payload.chief_complaint
    record.diagnosis = authoritative[0][1].disease_name
    record.height_cm = payload.height_cm
    record.weight_kg = payload.weight_kg
    record.temperature_c = payload.temperature_c
    record.pulse = payload.pulse
    record.systolic_bp = payload.systolic_bp
    record.diastolic_bp = payload.diastolic_bp
    record.current_history = payload.current_history
    record.past_history = payload.past_history
    record.medical_advice = payload.medical_advice
    record.allergy_history = payload.allergy_history or "无已知过敏史"
    record.details = payload.details
    session.query(MedicalRecordDiagnosis).filter(MedicalRecordDiagnosis.medical_record_id == record.id).delete(synchronize_session=False)
    for sequence_no, (diagnosis, icd) in enumerate(authoritative, start=1):
        session.add(MedicalRecordDiagnosis(medical_record_id=record.id, sequence_no=sequence_no, icd_code=icd.code, disease_name=icd.disease_name, description=diagnosis.description))
    session.commit()
    session.refresh(record)
    return _medical_record_response(session, record)


@router.post("/{patient_id}/medical-records/{record_id}/addenda", response_model=MedicalRecordAddendumResponse, status_code=status.HTTP_201_CREATED)
def create_medical_record_addendum(request: Request, patient_id: UUID, record_id: UUID, payload: MedicalRecordAddendumRequest, session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_MEDICAL_RECORD_UPDATE))) -> MedicalRecordAddendumResponse:
    record = session.scalar(select(MedicalRecord).where(MedicalRecord.id == record_id, MedicalRecord.patient_id == patient_id))
    if record is None:
        raise ResourceNotFoundError("Medical record does not exist.")
    latest_record_id = session.scalar(
        select(MedicalRecord.id)
        .where(MedicalRecord.patient_id == patient_id)
        .order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc())
    )
    if latest_record_id != record.id:
        raise InvalidStateTransitionError("Historical medical records are read-only.")
    if session.scalar(select(Prescription.id).where(Prescription.medical_record_id == record_id, Prescription.status != "DRAFT")) is None:
        raise InvalidStateTransitionError("Use direct editing while the medical record is unlocked.")
    addendum = MedicalRecordAddendum(medical_record_id=record_id, author_id=user.id, content=payload.content)
    session.add(addendum)
    session.commit()
    session.refresh(addendum)
    return MedicalRecordAddendumResponse.model_validate({**MedicalRecordAddendumResponse.model_validate(addendum).model_dump(), "author_name": user.real_name})
