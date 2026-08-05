from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Request, status
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_operator, get_database_session, get_current_user, require_nurse_or_admin
from app.api.errors import request_id_for
from app.api.schemas.prescription_schemas import DispensePrescriptionResponse, PrescriptionCreateRequest, PrescriptionDetailResponse, PrescriptionResponse, PrescriptionUpdateRequest
from app.api.schemas.payment_schemas import PrescriptionCancellationRequest
from app.application.services.dispense_service import DispensePrescriptionService
from app.infrastructure.repositories.sqla_inventory_repo import SqlAlchemyInventoryRepository
from app.infrastructure.repositories.sqla_prescription_repo import SqlAlchemyPrescriptionRepository
from app.domain.prescriptions import PrescriptionStatus, assert_cancellation_reason
from app.domain.exceptions import InvalidRequestError, InvalidStateTransitionError
from app.infrastructure.database.models import InventoryBatch
from app.infrastructure.database.models import Drug, Patient, Prescription, PrescriptionItem

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


def _prescription_detail(session: Session, prescription: Prescription) -> PrescriptionDetailResponse:
    items = list(session.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id).order_by(PrescriptionItem.id)).all())
    return PrescriptionDetailResponse.model_validate({**PrescriptionResponse.model_validate(prescription).model_dump(), "items": items})


@router.get("", response_model=list[PrescriptionDetailResponse])
def list_prescriptions(patient_id: UUID | None = None, status_filter: PrescriptionStatus | None = Query(default=None, alias="status"), session: Session = Depends(get_database_session), user=Depends(get_current_user)) -> list[PrescriptionDetailResponse]:
    query = select(Prescription).order_by(Prescription.created_at.desc(), Prescription.id.desc())
    if patient_id is not None:
        query = query.where(Prescription.patient_id == patient_id)
    if status_filter is not None:
        query = query.where(Prescription.status == status_filter.value)
    if user.role == "doc":
        query = query.where(Prescription.doctor_id == user.id)
    return [_prescription_detail(session, item) for item in session.scalars(query).all()]


@router.get("/{prescription_id}", response_model=PrescriptionDetailResponse)
def get_prescription(prescription_id: UUID, session: Session = Depends(get_database_session), user=Depends(get_current_user)) -> PrescriptionDetailResponse:
    prescription = session.get(Prescription, prescription_id)
    if prescription is None or (user.role == "doc" and prescription.doctor_id != user.id):
        raise InvalidRequestError("Prescription does not exist or is not accessible.")
    return _prescription_detail(session, prescription)


@router.post("", response_model=PrescriptionResponse, status_code=status.HTTP_201_CREATED)
def create_prescription(request: Request, payload: PrescriptionCreateRequest, session: Session = Depends(get_database_session), doctor=Depends(get_current_user)) -> Prescription:
    _set_audit_context(session, doctor.id, request_id_for(request))
    if session.get(Patient, payload.patient_id) is None:
        raise InvalidRequestError("Patient does not exist.")
    drug_ids = [item.drug_id for item in payload.items]
    drugs = {drug.id: drug for drug in session.scalars(select(Drug).where(Drug.id.in_(drug_ids), Drug.is_active.is_(True))).all()}
    if len(drugs) != len(set(drug_ids)):
        raise InvalidRequestError("One or more drugs do not exist or are inactive.")
    prescription = Prescription(prescription_no=payload.prescription_no, patient_id=payload.patient_id, doctor_id=doctor.id, status=PrescriptionStatus.DRAFT.value, usage_summary=payload.usage_summary, metadata_=payload.metadata, total_amount=0)
    session.add(prescription)
    session.flush()
    total = 0
    for item in payload.items:
        drug = drugs[item.drug_id]
        price = session.scalar(select(InventoryBatch.retail_price).where(InventoryBatch.drug_id == drug.id).order_by(InventoryBatch.expire_date).limit(1)) or 0
        total += price * item.quantity_min_unit
        session.add(PrescriptionItem(prescription_id=prescription.id, drug_id=drug.id, quantity_min_unit=item.quantity_min_unit, snapshot_unit_price=price, snapshot_name=drug.product_name or drug.generic_name, snapshot_specification=drug.specification, usage=item.usage))
    prescription.total_amount = total
    session.commit()
    session.refresh(prescription)
    return prescription


@router.post("/{prescription_id}/confirm", response_model=PrescriptionResponse)
def confirm_prescription(request: Request, prescription_id: UUID, session: Session = Depends(get_database_session), doctor=Depends(get_current_user)) -> Prescription:
    _set_audit_context(session, doctor.id, request_id_for(request))
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.doctor_id != doctor.id or prescription.status != PrescriptionStatus.DRAFT.value:
        raise InvalidStateTransitionError("Only your draft prescription can be confirmed.")
    if prescription.total_amount <= 0:
        raise InvalidRequestError("Every prescription item must have a positive retail price before confirmation.")
    prescription.status = PrescriptionStatus.CONFIRMED.value
    session.commit()
    session.refresh(prescription)
    return prescription


@router.patch("/{prescription_id}", response_model=PrescriptionDetailResponse)
def update_prescription(request: Request, prescription_id: UUID, payload: PrescriptionUpdateRequest, session: Session = Depends(get_database_session), doctor=Depends(get_current_user)) -> PrescriptionDetailResponse:
    _set_audit_context(session, doctor.id, request_id_for(request))
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.doctor_id != doctor.id:
        raise InvalidRequestError("Prescription does not exist or is not accessible.")
    if prescription.status != PrescriptionStatus.DRAFT.value:
        raise InvalidStateTransitionError("Only draft prescriptions can be edited.")
    drugs = {drug.id: drug for drug in session.scalars(select(Drug).where(Drug.id.in_([item.drug_id for item in payload.items]), Drug.is_active.is_(True))).all()}
    if len(drugs) != len({item.drug_id for item in payload.items}):
        raise InvalidRequestError("One or more drugs do not exist or are inactive.")
    session.query(PrescriptionItem).filter(PrescriptionItem.prescription_id == prescription.id).delete(synchronize_session=False)
    total = 0
    for item in payload.items:
        drug = drugs[item.drug_id]
        price = session.scalar(select(InventoryBatch.retail_price).where(InventoryBatch.drug_id == drug.id).order_by(InventoryBatch.expire_date).limit(1)) or 0
        total += price * item.quantity_min_unit
        session.add(PrescriptionItem(prescription_id=prescription.id, drug_id=drug.id, quantity_min_unit=item.quantity_min_unit, snapshot_unit_price=price, snapshot_name=drug.product_name or drug.generic_name, snapshot_specification=drug.specification, usage=item.usage))
    prescription.usage_summary = payload.usage_summary
    prescription.metadata_ = payload.metadata
    prescription.total_amount = total
    session.commit()
    session.refresh(prescription)
    return _prescription_detail(session, prescription)


def _set_audit_context(session: Session, operator_id: UUID, request_id: UUID | None = None) -> None:
    session.execute(
        text("SELECT set_config('application.current_operator_id', :operator_id, true)"),
        {"operator_id": str(operator_id)},
    )
    if request_id is not None:
        session.execute(
            text("SELECT set_config('application.request_id', :request_id, true)"),
            {"request_id": str(request_id)},
        )


@router.post("/{prescription_id}/dispense", response_model=DispensePrescriptionResponse, status_code=status.HTTP_200_OK)
def dispense_prescription(
    prescription_id: UUID,
    request: Request,
    operator = Depends(get_current_operator),
    session: Session = Depends(get_database_session),
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=100),
) -> DispensePrescriptionResponse:
    request_id = request_id_for(request)
    service = DispensePrescriptionService(
        session,
        prescriptions=SqlAlchemyPrescriptionRepository(session),
        inventory=SqlAlchemyInventoryRepository(session),
    )
    result = service.execute(
        prescription_id=prescription_id, operator_id=operator.id, request_id=request_id, idempotency_key=idempotency_key
    )

    return DispensePrescriptionResponse(
        prescription_id=result.prescription_id,
        dispensed_item_count=result.dispensed_item_count,
    )


@router.post("/{prescription_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_prescription(
    prescription_id: UUID,
    payload: PrescriptionCancellationRequest,
    request: Request,
    session: Session = Depends(get_database_session),
    operator=Depends(require_nurse_or_admin),
) -> None:
    _set_audit_context(session, operator.id, request_id_for(request))
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.status not in {PrescriptionStatus.DRAFT.value, PrescriptionStatus.CONFIRMED.value}:
        raise InvalidStateTransitionError("Only draft or confirmed prescriptions can be cancelled.")
    assert_cancellation_reason(payload.reason)
    prescription.status = PrescriptionStatus.CANCELLED.value
    prescription.cancellation_reason = payload.reason
    session.commit()
