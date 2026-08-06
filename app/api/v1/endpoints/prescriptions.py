from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.prescription_schemas import DispensePrescriptionResponse, PrescriptionCreateRequest, PrescriptionDetailResponse, PrescriptionResponse, PrescriptionUpdateRequest
from app.api.schemas.payment_schemas import PrescriptionCancellationRequest
from app.api.schemas.pagination_schemas import PageResponse
from app.application.services.dispense_service import DispensePrescriptionService
from app.infrastructure.repositories.sqla_inventory_repo import SqlAlchemyInventoryRepository
from app.infrastructure.repositories.sqla_prescription_repo import SqlAlchemyPrescriptionRepository
from app.domain.prescriptions import PrescriptionStatus, assert_cancellation_reason
from app.domain.access import PERM_DRUG_DISPENSE, PERM_PRESCRIPTION_CANCEL, PERM_PRESCRIPTION_CREATE, PERM_PRESCRIPTION_READ
from app.domain.exceptions import InvalidRequestError, InvalidStateTransitionError, OutOfStockError, PatientNotFoundError, ResourceNotFoundError
from app.infrastructure.database.models import InventoryBatch, PaymentOrder, PrescriptionReservation
from app.infrastructure.database.models import Drug, Patient, Prescription, PrescriptionItem, User

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


def _prescription_detail(session: Session, prescription: Prescription) -> PrescriptionDetailResponse:
    items = list(session.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id).order_by(PrescriptionItem.id)).all())
    patient_name = session.scalar(select(Patient.name).where(Patient.id == prescription.patient_id))
    doctor_name = session.scalar(select(User.real_name).where(User.id == prescription.doctor_id))
    return PrescriptionDetailResponse.model_validate({**PrescriptionResponse.model_validate(prescription).model_dump(), "patient_name": patient_name, "doctor_name": doctor_name, "items": items})


def _prescription_details(session: Session, prescriptions: list[Prescription]) -> list[PrescriptionDetailResponse]:
    if not prescriptions:
        return []
    prescription_ids = [prescription.id for prescription in prescriptions]
    items = session.scalars(
        select(PrescriptionItem)
        .where(PrescriptionItem.prescription_id.in_(prescription_ids))
        .order_by(PrescriptionItem.prescription_id, PrescriptionItem.id)
    ).all()
    items_by_prescription: dict[UUID, list[PrescriptionItem]] = {identifier: [] for identifier in prescription_ids}
    for item in items:
        items_by_prescription[item.prescription_id].append(item)
    return [
        PrescriptionDetailResponse.model_validate(
            {
                **PrescriptionResponse.model_validate(prescription).model_dump(),
                "patient_name": session.scalar(select(Patient.name).where(Patient.id == prescription.patient_id)),
                "doctor_name": session.scalar(select(User.real_name).where(User.id == prescription.doctor_id)),
                "items": items_by_prescription[prescription.id],
            }
        )
        for prescription in prescriptions
    ]


def _assert_drug_stock(session: Session, quantities: dict[UUID, int]) -> None:
    for drug_id, quantity in quantities.items():
        available = session.scalar(
            select(func.coalesce(func.sum(InventoryBatch.available_quantity_min - InventoryBatch.reserved_quantity_min), 0)).where(
                InventoryBatch.drug_id == drug_id,
                (InventoryBatch.available_quantity_min - InventoryBatch.reserved_quantity_min) > 0,
                InventoryBatch.expire_date >= func.current_date(),
            )
        ) or 0
        if available < quantity:
            raise OutOfStockError(f"Drug {drug_id} lacks {quantity - available} minimum units for prescription.")


def _reserve_inventory(session: Session, prescription: Prescription, items: list[PrescriptionItem]) -> None:
    if not items:
        raise InvalidRequestError("A prescription must contain at least one item.")
    drug_ids = sorted({item.drug_id for item in items}, key=str)
    batches = session.scalars(
        select(InventoryBatch)
        .where(InventoryBatch.drug_id.in_(drug_ids), InventoryBatch.expire_date >= func.current_date())
        .order_by(InventoryBatch.drug_id, InventoryBatch.expire_date, InventoryBatch.id)
        .with_for_update()
    ).all()
    batches_by_drug: dict[UUID, list[InventoryBatch]] = {drug_id: [] for drug_id in drug_ids}
    for batch in batches:
        batches_by_drug[batch.drug_id].append(batch)
    for item in items:
        remaining = item.quantity_min_unit
        for batch in batches_by_drug[item.drug_id]:
            allocatable = max(batch.available_quantity_min - batch.reserved_quantity_min, 0)
            allocated = min(allocatable, remaining)
            if allocated <= 0:
                continue
            batch.reserved_quantity_min += allocated
            session.add(PrescriptionReservation(prescription_id=prescription.id, prescription_item_id=item.id, batch_id=batch.id, quantity_min_unit=allocated))
            remaining -= allocated
            if remaining == 0:
                break
        if remaining:
            raise OutOfStockError(f"Drug {item.drug_id} lacks {remaining} minimum units for prescription confirmation.")


def _release_inventory_reservation(session: Session, prescription_id: UUID) -> None:
    reservations = session.scalars(
        select(PrescriptionReservation)
        .where(PrescriptionReservation.prescription_id == prescription_id)
        .order_by(PrescriptionReservation.batch_id, PrescriptionReservation.id)
        .with_for_update()
    ).all()
    if not reservations:
        return
    batch_ids = sorted({reservation.batch_id for reservation in reservations}, key=str)
    batches = {
        batch.id: batch
        for batch in session.scalars(select(InventoryBatch).where(InventoryBatch.id.in_(batch_ids)).order_by(InventoryBatch.id).with_for_update()).all()
    }
    for reservation in reservations:
        batch = batches.get(reservation.batch_id)
        if batch is None or batch.reserved_quantity_min < reservation.quantity_min_unit:
            raise InvalidRequestError("Inventory reservation is inconsistent with its batch.")
        batch.reserved_quantity_min -= reservation.quantity_min_unit
        session.delete(reservation)


@router.get("", response_model=PageResponse[PrescriptionDetailResponse])
def list_prescriptions(patient_id: UUID | None = None, status_filter: PrescriptionStatus | None = Query(default=None, alias="status"), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_PRESCRIPTION_READ))) -> PageResponse[PrescriptionDetailResponse]:
    query = select(Prescription).order_by(Prescription.created_at.desc(), Prescription.id.desc())
    if patient_id is not None:
        query = query.where(Prescription.patient_id == patient_id)
    if status_filter is not None:
        query = query.where(Prescription.status == status_filter.value)
    if user.role == "doc":
        query = query.where(Prescription.doctor_id == user.id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return PageResponse(items=_prescription_details(session, list(rows)), total=total, page=page, page_size=page_size)


@router.get("/{prescription_id}", response_model=PrescriptionDetailResponse)
def get_prescription(prescription_id: UUID, session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_PRESCRIPTION_READ))) -> PrescriptionDetailResponse:
    prescription = session.get(Prescription, prescription_id)
    if prescription is None or (user.role == "doc" and prescription.doctor_id != user.id):
        raise ResourceNotFoundError("Prescription does not exist or is not accessible.")
    return _prescription_detail(session, prescription)


@router.post("", response_model=PrescriptionResponse, status_code=status.HTTP_201_CREATED)
def create_prescription(request: Request, payload: PrescriptionCreateRequest, session: Session = Depends(get_database_session), doctor=Depends(require_permission(PERM_PRESCRIPTION_CREATE))) -> Prescription:
    if session.scalar(select(Patient).where(Patient.id == payload.patient_id, Patient.is_deleted.is_(False))) is None:
        raise PatientNotFoundError("Patient does not exist.")
    drug_ids = [item.drug_id for item in payload.items]
    drugs = {drug.id: drug for drug in session.scalars(select(Drug).where(Drug.id.in_(drug_ids), Drug.is_active.is_(True))).all()}
    if len(drugs) != len(set(drug_ids)):
        raise ResourceNotFoundError("One or more drugs do not exist or are inactive.")
    _assert_drug_stock(session, {drug_id: sum(item.quantity_min_unit for item in payload.items if item.drug_id == drug_id) for drug_id in set(drug_ids)})
    prescription = Prescription(prescription_no=payload.prescription_no, patient_id=payload.patient_id, doctor_id=doctor.id, status=PrescriptionStatus.DRAFT.value, usage_summary=payload.usage_summary, metadata_=payload.metadata, total_amount=0)
    session.add(prescription)
    session.flush()
    total = 0
    for item in payload.items:
        drug = drugs[item.drug_id]
        price = drug.retail_price
        total += price * item.quantity_min_unit
        session.add(PrescriptionItem(prescription_id=prescription.id, drug_id=drug.id, quantity_min_unit=item.quantity_min_unit, snapshot_unit_price=price, snapshot_name=drug.product_name or drug.generic_name, snapshot_specification=drug.specification, usage=item.usage))
    prescription.total_amount = total
    session.commit()
    session.refresh(prescription)
    return prescription


@router.post("/{prescription_id}/confirm", response_model=PrescriptionResponse)
def confirm_prescription(request: Request, prescription_id: UUID, session: Session = Depends(get_database_session), doctor=Depends(require_permission(PERM_PRESCRIPTION_CREATE))) -> Prescription:
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.doctor_id != doctor.id or prescription.status != PrescriptionStatus.DRAFT.value:
        raise InvalidStateTransitionError("Only your draft prescription can be confirmed.")
    items = list(session.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id).order_by(PrescriptionItem.id)).all())
    if not items or any(item.snapshot_unit_price <= 0 for item in items):
        raise InvalidRequestError("Every prescription item must have a positive retail price before confirmation.")
    try:
        _reserve_inventory(session, prescription, items)
        prescription.status = PrescriptionStatus.CONFIRMED.value
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(prescription)
    return prescription


@router.patch("/{prescription_id}", response_model=PrescriptionDetailResponse)
def update_prescription(request: Request, prescription_id: UUID, payload: PrescriptionUpdateRequest, session: Session = Depends(get_database_session), doctor=Depends(require_permission(PERM_PRESCRIPTION_CREATE))) -> PrescriptionDetailResponse:
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.doctor_id != doctor.id:
        raise ResourceNotFoundError("Prescription does not exist or is not accessible.")
    if prescription.status != PrescriptionStatus.DRAFT.value:
        raise InvalidStateTransitionError("Only draft prescriptions can be edited.")
    drugs = {drug.id: drug for drug in session.scalars(select(Drug).where(Drug.id.in_([item.drug_id for item in payload.items]), Drug.is_active.is_(True))).all()}
    if len(drugs) != len({item.drug_id for item in payload.items}):
        raise ResourceNotFoundError("One or more drugs do not exist or are inactive.")
    _assert_drug_stock(session, {drug_id: sum(item.quantity_min_unit for item in payload.items if item.drug_id == drug_id) for drug_id in {item.drug_id for item in payload.items}})
    session.query(PrescriptionItem).filter(PrescriptionItem.prescription_id == prescription.id).delete(synchronize_session=False)
    total = 0
    for item in payload.items:
        drug = drugs[item.drug_id]
        price = drug.retail_price
        total += price * item.quantity_min_unit
        session.add(PrescriptionItem(prescription_id=prescription.id, drug_id=drug.id, quantity_min_unit=item.quantity_min_unit, snapshot_unit_price=price, snapshot_name=drug.product_name or drug.generic_name, snapshot_specification=drug.specification, usage=item.usage))
    prescription.usage_summary = payload.usage_summary
    prescription.metadata_ = payload.metadata
    prescription.total_amount = total
    session.commit()
    session.refresh(prescription)
    return _prescription_detail(session, prescription)


@router.post("/{prescription_id}/dispense", response_model=DispensePrescriptionResponse, status_code=status.HTTP_200_OK)
def dispense_prescription(
    prescription_id: UUID,
    current_operator=Depends(require_permission(PERM_DRUG_DISPENSE)),
    session: Session = Depends(get_database_session),
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=100),
) -> DispensePrescriptionResponse:
    service = DispensePrescriptionService(
        session,
        prescriptions=SqlAlchemyPrescriptionRepository(session),
        inventory=SqlAlchemyInventoryRepository(session),
    )
    try:
        result = service.execute(
            prescription_id=prescription_id,
            operator_id=current_operator.id,
            idempotency_key=idempotency_key,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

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
    current_operator=Depends(require_permission(PERM_PRESCRIPTION_CANCEL)),
) -> None:
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.status not in {PrescriptionStatus.DRAFT.value, PrescriptionStatus.CONFIRMED.value}:
        raise InvalidStateTransitionError("Only draft or confirmed prescriptions can be cancelled.")
    assert_cancellation_reason(payload.reason)
    try:
        _release_inventory_reservation(session, prescription.id)
        pending_payment = session.scalar(select(PaymentOrder).where(PaymentOrder.prescription_id == prescription.id, PaymentOrder.status == "PENDING").with_for_update())
        if pending_payment is not None:
            pending_payment.status = "VOID"
        prescription.status = PrescriptionStatus.CANCELLED.value
        prescription.cancellation_reason = payload.reason
        session.commit()
    except Exception:
        session.rollback()
        raise
