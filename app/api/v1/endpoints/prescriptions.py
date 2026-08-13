from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_any_permission, require_permission
from app.api.schemas.prescription_schemas import DispensePrescriptionResponse, PrescriptionCreateRequest, PrescriptionDetailResponse, PrescriptionGroupCreateRequest, PrescriptionGroupResponse, PrescriptionItemResponse, PrescriptionResponse, PrescriptionUpdateRequest
from app.api.schemas.payment_schemas import PrescriptionCancellationRequest
from app.api.schemas.return_schemas import PatientReturnRequest, PatientReturnResponse, PaymentRefundOrderResponse, PrescriptionRefundRequest
from app.api.schemas.pagination_schemas import PageResponse
from app.application.services.dispense_service import DispensePrescriptionService
from app.infrastructure.repositories.sqla_inventory_repo import SqlAlchemyInventoryRepository
from app.infrastructure.repositories.sqla_prescription_repo import SqlAlchemyPrescriptionRepository
from app.domain.prescriptions import PrescriptionGroupType, PrescriptionItemRole, PrescriptionStatus, assert_cancellation_reason
from app.domain.access import PERM_DRUG_DISPENSE, PERM_PRESCRIPTION_CANCEL, PERM_PRESCRIPTION_CREATE, PERM_PRESCRIPTION_READ, PERM_PRESCRIPTION_RETURN, PERM_RETAIL_ORDER_CREATE
from app.domain.exceptions import InvalidRequestError, InvalidStateTransitionError, OutOfStockError, PatientNotFoundError, ResourceNotFoundError
from app.infrastructure.database.models import InventoryBatch, InventoryTransaction, PatientReturn, PatientReturnItem, PaymentOrder, PaymentRefundOrder, PrescriptionReservation
from app.infrastructure.database.models import Drug, MedicalRecord, MedicalRecordDiagnosis, Patient, Prescription, PrescriptionGroup, PrescriptionItem, User
from app.shared.ids import uuid7
from app.application.workflow_service import cancel_tasks_for_aggregate, create_task, notify_event, record_event, resolve_tasks_for_aggregate

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


def _order_aggregate_type(prescription: Prescription) -> str:
    return "retail_order" if prescription.order_type == "RETAIL" else "prescription"


def _prescription_item_allocations(session: Session, item_ids: list[UUID]) -> dict[UUID, list[dict]]:
    allocations: dict[UUID, list[dict]] = {item_id: [] for item_id in item_ids}
    if not item_ids:
        return allocations
    reservation_rows = session.execute(
        select(PrescriptionReservation.prescription_item_id, PrescriptionReservation.quantity_min_unit, InventoryBatch)
        .join(InventoryBatch, InventoryBatch.id == PrescriptionReservation.batch_id)
        .where(PrescriptionReservation.prescription_item_id.in_(item_ids))
        .order_by(PrescriptionReservation.prescription_item_id, InventoryBatch.expire_date, InventoryBatch.id)
    ).all()
    for item_id, quantity, batch in reservation_rows:
        allocations[item_id].append({"batch_id": batch.id, "batch_number": batch.batch_number, "expire_date": batch.expire_date, "quantity_min_unit": quantity, "allocation_type": "RESERVED"})
    reserved_item_ids = {item_id for item_id, values in allocations.items() if values}
    dispensed_rows = session.execute(
        select(InventoryTransaction.source_id, InventoryTransaction.quantity_delta_min_unit, InventoryBatch)
        .join(InventoryBatch, InventoryBatch.id == InventoryTransaction.batch_id)
        .where(InventoryTransaction.transaction_type == "DISPENSE", InventoryTransaction.source_id.in_(item_ids))
        .order_by(InventoryTransaction.source_id, InventoryTransaction.occurred_at, InventoryTransaction.id)
    ).all()
    for item_id, quantity_delta, batch in dispensed_rows:
        if item_id in reserved_item_ids:
            continue
        allocations[item_id].append({"batch_id": batch.id, "batch_number": batch.batch_number, "expire_date": batch.expire_date, "quantity_min_unit": -quantity_delta, "allocation_type": "DISPENSED"})
    return allocations


def _ordered_items_query():
    """Items in clinical reading order: by group number, solvent before additives."""
    return (
        select(PrescriptionItem)
        .outerjoin(PrescriptionGroup, PrescriptionGroup.id == PrescriptionItem.group_id)
        .order_by(PrescriptionGroup.group_no.nulls_last(), PrescriptionItem.role.desc(), PrescriptionItem.id)
    )


def _drug_catalogue(session: Session, drug_ids: list[UUID]) -> dict[UUID, Drug]:
    """Live catalogue rows for the drugs on an order, keyed by id.

    A printed sheet has to show the generic name next to the brand and the
    dispensing category that classifies the prescription, none of which are
    snapshotted on the item. They describe the SKU rather than the priced terms of
    the order, so reading the current row is correct.
    """
    if not drug_ids:
        return {}
    return {drug.id: drug for drug in session.scalars(select(Drug).where(Drug.id.in_(set(drug_ids)))).all()}


def _item_payload(item: PrescriptionItem, allocations: list[dict], drugs: dict[UUID, Drug]) -> dict:
    drug = drugs.get(item.drug_id)
    return {
        **PrescriptionItemResponse.model_validate(item).model_dump(),
        "batch_allocations": allocations,
        "generic_name": drug.generic_name if drug else None,
        "product_name": drug.product_name if drug else None,
        "dosage_form": drug.dosage_form if drug else None,
        "min_unit": drug.min_unit if drug else None,
        "dispensing_category": drug.dispensing_category if drug else None,
    }


def _order_diagnoses(session: Session, medical_record_ids: list[UUID]) -> dict[UUID, list[dict]]:
    """ICD diagnoses per medical record, primary first, for the prescription header."""
    identifiers = {identifier for identifier in medical_record_ids if identifier is not None}
    if not identifiers:
        return {}
    rows = session.scalars(
        select(MedicalRecordDiagnosis)
        .where(MedicalRecordDiagnosis.medical_record_id.in_(identifiers))
        .order_by(MedicalRecordDiagnosis.medical_record_id, MedicalRecordDiagnosis.sequence_no, MedicalRecordDiagnosis.id)
    ).all()
    diagnoses: dict[UUID, list[dict]] = {}
    for row in rows:
        bucket = diagnoses.setdefault(row.medical_record_id, [])
        # Sequence order is the clinical order, so the first row is the primary one.
        bucket.append({"icd_code": row.icd_code, "disease_name": row.disease_name, "is_primary": not bucket})
    return diagnoses


def _refund_totals(session: Session, prescription_ids: list[UUID]) -> dict[UUID, Decimal]:
    """Completed refunded amount per order, as a positive number.

    Refund orders store a negative amount, and only COMPLETED ones represent money
    actually returned; a PENDING or VOID refund must not mark an order as refunded.
    """
    if not prescription_ids:
        return {}
    rows = session.execute(
        select(PaymentRefundOrder.prescription_id, func.coalesce(func.sum(PaymentRefundOrder.amount), 0))
        .where(PaymentRefundOrder.prescription_id.in_(set(prescription_ids)), PaymentRefundOrder.status == "COMPLETED")
        .group_by(PaymentRefundOrder.prescription_id)
    ).all()
    return {row[0]: -Decimal(row[1]) for row in rows}


def _refund_state(total_amount: Decimal, refunded: Decimal) -> str:
    """NONE / PARTIALLY_REFUNDED / FULLY_REFUNDED, derived from the refund ledger."""
    if refunded <= 0:
        return "NONE"
    # A zero-total order that saw any refund is treated as fully refunded; otherwise
    # rounding at the last item could leave it perpetually "partial".
    if total_amount <= 0 or refunded >= total_amount:
        return "FULLY_REFUNDED"
    return "PARTIALLY_REFUNDED"


def _dispenser_names(session: Session, prescription_ids: list[UUID]) -> dict[UUID, str]:
    """Who actually dispensed each order, for the prescription's dispensing box.

    Taken from the stock movements the dispense wrote, since that is the only place
    the dispensing operator is recorded.
    """
    if not prescription_ids:
        return {}
    rows = session.execute(
        select(PrescriptionItem.prescription_id, User.real_name)
        .join(InventoryTransaction, InventoryTransaction.source_id == PrescriptionItem.id)
        .join(User, User.id == InventoryTransaction.operator_id)
        .where(
            PrescriptionItem.prescription_id.in_(set(prescription_ids)),
            InventoryTransaction.transaction_type == "DISPENSE",
        )
        .order_by(PrescriptionItem.prescription_id, InventoryTransaction.occurred_at, InventoryTransaction.id)
    ).all()
    names: dict[UUID, str] = {}
    for prescription_id, real_name in rows:
        names.setdefault(prescription_id, real_name)
    return names


def _grouped_payloads(session: Session, prescription_ids: list[UUID], item_payloads_by_prescription: dict[UUID, list[dict]]) -> dict[UUID, list[dict]]:
    """Nest item payloads under their group, ordered by group number then solvent first."""
    groups_by_prescription: dict[UUID, list[dict]] = {identifier: [] for identifier in prescription_ids}
    if not prescription_ids:
        return groups_by_prescription
    groups = session.scalars(
        select(PrescriptionGroup)
        .where(PrescriptionGroup.prescription_id.in_(prescription_ids))
        .order_by(PrescriptionGroup.prescription_id, PrescriptionGroup.group_no)
    ).all()
    for group in groups:
        items = [payload for payload in item_payloads_by_prescription.get(group.prescription_id, []) if payload.get("group_id") == group.id]
        groups_by_prescription[group.prescription_id].append({**PrescriptionGroupResponse.model_validate(group).model_dump(exclude={"items"}), "items": items})
    return groups_by_prescription


def _prescription_detail(session: Session, prescription: Prescription) -> PrescriptionDetailResponse:
    items = list(session.scalars(_ordered_items_query().where(PrescriptionItem.prescription_id == prescription.id)).all())
    allocations = _prescription_item_allocations(session, [item.id for item in items])
    drugs = _drug_catalogue(session, [item.drug_id for item in items])
    patient_name = session.scalar(select(Patient.name).where(Patient.id == prescription.patient_id)) if prescription.patient_id else None
    doctor_name = session.scalar(select(User.real_name).where(User.id == prescription.doctor_id))
    payment = session.scalar(select(PaymentOrder).where(PaymentOrder.prescription_id == prescription.id).order_by(PaymentOrder.created_at.desc()))
    refunded = _refund_totals(session, [prescription.id]).get(prescription.id, Decimal("0"))
    item_payloads = [_item_payload(item, allocations[item.id], drugs) for item in items]
    groups = _grouped_payloads(session, [prescription.id], {prescription.id: item_payloads})[prescription.id]
    return PrescriptionDetailResponse.model_validate({
        **PrescriptionResponse.model_validate(prescription).model_dump(),
        "patient_name": patient_name,
        "doctor_name": doctor_name,
        "payment_id": payment.id if payment else None,
        "payment_status": payment.status if payment else None,
        "payment_channel": payment.channel if payment else None,
        "paid_at": payment.paid_at if payment else None,
        "refunded_amount": refunded,
        "refund_state": _refund_state(prescription.total_amount, refunded),
        "dispensed_by_name": _dispenser_names(session, [prescription.id]).get(prescription.id),
        "diagnoses": _order_diagnoses(session, [prescription.medical_record_id]).get(prescription.medical_record_id, []),
        "items": item_payloads,
        "groups": groups,
    })


def _prescription_details(session: Session, prescriptions: list[Prescription]) -> list[PrescriptionDetailResponse]:
    if not prescriptions:
        return []
    prescription_ids = [prescription.id for prescription in prescriptions]
    items = session.scalars(_ordered_items_query().where(PrescriptionItem.prescription_id.in_(prescription_ids))).all()
    items_by_prescription: dict[UUID, list[PrescriptionItem]] = {identifier: [] for identifier in prescription_ids}
    for item in items:
        items_by_prescription[item.prescription_id].append(item)
    allocations = _prescription_item_allocations(session, [item.id for item in items])
    drugs = _drug_catalogue(session, [item.drug_id for item in items])
    item_payloads_by_prescription = {
        identifier: [_item_payload(item, allocations[item.id], drugs) for item in items_by_prescription[identifier]]
        for identifier in prescription_ids
    }
    groups_by_prescription = _grouped_payloads(session, prescription_ids, item_payloads_by_prescription)
    payments = {
        payment.prescription_id: payment
        for payment in session.scalars(
            select(PaymentOrder).where(PaymentOrder.prescription_id.in_(prescription_ids)).order_by(PaymentOrder.created_at.desc())
        ).all()
    }
    refunds = _refund_totals(session, prescription_ids)
    dispensers = _dispenser_names(session, prescription_ids)
    diagnoses = _order_diagnoses(session, [prescription.medical_record_id for prescription in prescriptions])
    return [
        PrescriptionDetailResponse.model_validate(
            {
                **PrescriptionResponse.model_validate(prescription).model_dump(),
                "patient_name": session.scalar(select(Patient.name).where(Patient.id == prescription.patient_id)) if prescription.patient_id else None,
                "doctor_name": session.scalar(select(User.real_name).where(User.id == prescription.doctor_id)),
                "payment_id": payments.get(prescription.id).id if payments.get(prescription.id) else None,
                "payment_status": payments.get(prescription.id).status if payments.get(prescription.id) else None,
                "payment_channel": payments.get(prescription.id).channel if payments.get(prescription.id) else None,
                "paid_at": payments.get(prescription.id).paid_at if payments.get(prescription.id) else None,
                "refunded_amount": refunds.get(prescription.id, Decimal("0")),
                "refund_state": _refund_state(prescription.total_amount, refunds.get(prescription.id, Decimal("0"))),
                "dispensed_by_name": dispensers.get(prescription.id),
                "diagnoses": diagnoses.get(prescription.medical_record_id, []),
                "items": item_payloads_by_prescription[prescription.id],
                "groups": groups_by_prescription[prescription.id],
            }
        )
        for prescription in prescriptions
    ]


def _patient_return_response(session: Session, return_order: PatientReturn) -> PatientReturnResponse:
    refund_order = session.scalar(select(PaymentRefundOrder).where(PaymentRefundOrder.patient_return_id == return_order.id))
    return PatientReturnResponse.model_validate(
        {
            "id": return_order.id,
            "return_no": return_order.return_no,
            "prescription_id": return_order.prescription_id,
            "patient_id": return_order.patient_id,
            "operator_id": return_order.operator_id,
            "amount": return_order.amount,
            "reason": return_order.reason,
            "status": return_order.status,
            "created_at": return_order.created_at,
            "refund_order": PaymentRefundOrderResponse.model_validate(refund_order).model_dump() if refund_order else None,
            "items": [
                {
                    "id": item.id,
                    "prescription_item_id": item.prescription_item_id,
                    "drug_id": item.drug_id,
                    "batch_id": item.batch_id,
                    "quantity_min_unit": item.quantity_min_unit,
                    "action": item.action,
                    "unit_price": item.unit_price,
                    "reason": item.reason,
                }
                for item in session.scalars(
                    select(PatientReturnItem)
                    .where(PatientReturnItem.return_id == return_order.id)
                    .order_by(PatientReturnItem.id)
                ).all()
            ],
        }
    )


def _load_orderable_drugs(session: Session, groups: list[PrescriptionGroupCreateRequest]) -> dict[UUID, Drug]:
    drug_ids = {item.drug_id for group in groups for item in group.items}
    drugs = {drug.id: drug for drug in session.scalars(select(Drug).where(Drug.id.in_(drug_ids), Drug.is_active.is_(True))).all()}
    if len(drugs) != len(drug_ids):
        raise ResourceNotFoundError("One or more drugs do not exist or are inactive.")
    _assert_injection_roles(groups, drugs)
    return drugs


def _assert_injection_roles(groups: list[PrescriptionGroupCreateRequest], drugs: dict[UUID, Drug]) -> None:
    """An infusion bottle may only hold declared injectables.

    The order form filters the drug pickers by Drug.injection_role, but that is
    a convenience; the rule is enforced here so a hand-written payload cannot
    put an oral tablet into a drip.
    """
    for group in groups:
        if group.group_type is not PrescriptionGroupType.INFUSION:
            continue
        for item in group.items:
            role = drugs[item.drug_id].injection_role
            if item.role is PrescriptionItemRole.SOLVENT and role != "SOLVENT":
                raise InvalidRequestError("The solvent of an infusion group must be a drug marked as a solvent.")
            if item.role is PrescriptionItemRole.ADDITIVE and role == "NONE":
                raise InvalidRequestError("Only injectable drugs can be added to an infusion group.")


def _group_quantities(groups: list[PrescriptionGroupCreateRequest]) -> dict[UUID, int]:
    """Total minimum units per drug across every group, since a drug may repeat."""
    quantities: dict[UUID, int] = {}
    for group in groups:
        for item in group.items:
            quantities[item.drug_id] = quantities.get(item.drug_id, 0) + item.quantity_min_unit
    return quantities


def _write_groups(session: Session, prescription: Prescription, groups: list[PrescriptionGroupCreateRequest], drugs: dict[UUID, Drug]) -> Decimal:
    """Persist groups and their items in order, returning the order total."""
    total = Decimal(0)
    for group_no, group in enumerate(groups, start=1):
        record = PrescriptionGroup(
            prescription_id=prescription.id,
            group_no=group_no,
            group_type=group.group_type.value,
            route=group.route,
            frequency=group.frequency,
            days=group.days,
            drip_rate=group.drip_rate,
            group_note=group.group_note,
        )
        session.add(record)
        session.flush()
        for item in group.items:
            drug = drugs[item.drug_id]
            price = drug.retail_price
            total += price * item.quantity_min_unit
            role = item.role.value if item.role else None
            session.add(
                PrescriptionItem(
                    prescription_id=prescription.id,
                    group_id=record.id,
                    drug_id=drug.id,
                    quantity_min_unit=item.quantity_min_unit,
                    role=role,
                    dose_per_admin=item.dose_per_admin,
                    snapshot_unit_price=price,
                    snapshot_name=drug.product_name or drug.generic_name,
                    snapshot_specification=drug.specification,
                    usage=item.usage,
                )
            )
    return total


def _assert_drug_stock(session: Session, quantities: dict[UUID, int]) -> None:
    for drug_id, quantity in sorted(quantities.items(), key=lambda value: str(value[0])):
        available = session.scalar(
            select(func.coalesce(func.sum(InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0)), 0)).where(
                InventoryBatch.drug_id == drug_id,
                (InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0)) > 0,
                InventoryBatch.expire_date >= func.current_date(),
            )
        ) or 0
        if available < quantity:
            raise OutOfStockError(f"Drug {drug_id} lacks {quantity - available} minimum units for prescription.")


def _reserve_inventory(session: Session, prescription: Prescription, items: list[PrescriptionItem]) -> None:
    if not items:
        raise InvalidRequestError("A prescription must contain at least one item.")
    drug_ids = sorted({item.drug_id for item in items}, key=str)
    candidate_ids = list(session.scalars(
        select(InventoryBatch.id)
        .where(
            InventoryBatch.drug_id.in_(drug_ids),
            InventoryBatch.expire_date >= func.current_date(),
                (InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0)) > 0,
        )
        .order_by(InventoryBatch.id)
    ).all())
    # Lock every row in UUID order, then independently apply FEFO ordering.
    # This keeps the deadlock convention without changing business allocation.
    batches = list(session.scalars(
        select(InventoryBatch).where(InventoryBatch.id.in_(candidate_ids)).order_by(InventoryBatch.id).with_for_update()
    ).all()) if candidate_ids else []
    batches_by_drug: dict[UUID, list[InventoryBatch]] = {drug_id: [] for drug_id in drug_ids}
    for batch in batches:
        batches_by_drug[batch.drug_id].append(batch)
    for values in batches_by_drug.values():
        values.sort(key=lambda batch: (batch.expire_date, str(batch.id)))
    for item in sorted(items, key=lambda value: (str(value.drug_id), str(value.id))):
        remaining = item.quantity_min_unit
        for batch in batches_by_drug[item.drug_id]:
            allocatable = max(batch.available_quantity_min - (batch.reserved_quantity_min or 0), 0)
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


def _assert_no_pending_refund(session: Session, prescription_id: UUID) -> None:
    pending = session.scalar(
        select(PaymentRefundOrder.id)
        .where(PaymentRefundOrder.prescription_id == prescription_id, PaymentRefundOrder.status == "PENDING")
        .with_for_update()
    )
    if pending is not None:
        raise InvalidStateTransitionError("This order already has a refund awaiting confirmation.")


@router.get("", response_model=PageResponse[PrescriptionDetailResponse])
def list_prescriptions(search: str | None = Query(default=None, max_length=100), patient_id: UUID | None = None, status_filter: PrescriptionStatus | None = Query(default=None, alias="status"), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_PRESCRIPTION_READ))) -> PageResponse[PrescriptionDetailResponse]:
    query = select(Prescription).where(Prescription.order_type == "PRESCRIPTION").order_by(Prescription.created_at.desc(), Prescription.id.desc())
    if search:
        pattern = f"%{search}%"
        try:
            search_uuid = UUID(search.strip())
        except ValueError:
            search_uuid = None
        query = query.where((Prescription.prescription_no.ilike(pattern)) | ((Prescription.id == search_uuid) if search_uuid else False) | ((Prescription.patient_id == search_uuid) if search_uuid else False) | ((Prescription.doctor_id == search_uuid) if search_uuid else False))
    if patient_id is not None:
        query = query.where(Prescription.patient_id == patient_id)
    if status_filter is not None:
        query = query.where(Prescription.status == status_filter.value)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
    return PageResponse(items=_prescription_details(session, list(rows)), total=total, page=page, page_size=page_size)


@router.get("/{prescription_id}", response_model=PrescriptionDetailResponse)
def get_prescription(prescription_id: UUID, session: Session = Depends(get_database_session), user=Depends(require_permission(PERM_PRESCRIPTION_READ))) -> PrescriptionDetailResponse:
    prescription = session.get(Prescription, prescription_id)
    if prescription is None:
        raise ResourceNotFoundError("Prescription does not exist or is not accessible.")
    return _prescription_detail(session, prescription)


@router.post("", response_model=PrescriptionResponse, status_code=status.HTTP_201_CREATED)
def create_prescription(request: Request, payload: PrescriptionCreateRequest, session: Session = Depends(get_database_session), doctor=Depends(require_permission(PERM_PRESCRIPTION_CREATE))) -> Prescription:
    if session.scalar(select(Patient).where(Patient.id == payload.patient_id, Patient.is_deleted.is_(False))) is None:
        raise PatientNotFoundError("Patient does not exist.")
    latest_record_id = session.scalar(
        select(MedicalRecord.id)
        .where(MedicalRecord.patient_id == payload.patient_id)
        .order_by(MedicalRecord.created_at.desc(), MedicalRecord.id.desc())
    )
    medical_record_id = payload.medical_record_id or latest_record_id
    if medical_record_id is None or medical_record_id != latest_record_id:
        raise InvalidRequestError("Prescriptions can only be created for the patient's latest medical record.")
    if session.scalar(select(MedicalRecord.id).where(MedicalRecord.id == medical_record_id, MedicalRecord.patient_id == payload.patient_id)) is None:
        raise InvalidRequestError("A prescription must be linked to a medical record for this patient.")
    drugs = _load_orderable_drugs(session, payload.groups)
    _assert_drug_stock(session, _group_quantities(payload.groups))
    prescription = Prescription(prescription_no=payload.prescription_no, patient_id=payload.patient_id, medical_record_id=medical_record_id, doctor_id=doctor.id, status=PrescriptionStatus.DRAFT.value, usage_summary=payload.usage_summary, metadata_=payload.metadata, total_amount=0)
    session.add(prescription)
    session.flush()
    prescription.total_amount = _write_groups(session, prescription, payload.groups, drugs)
    session.commit()
    session.refresh(prescription)
    return prescription


@router.post("/{prescription_id}/confirm", response_model=PrescriptionResponse)
def confirm_prescription(request: Request, prescription_id: UUID, session: Session = Depends(get_database_session), doctor=Depends(require_any_permission(PERM_PRESCRIPTION_CREATE, PERM_RETAIL_ORDER_CREATE))) -> Prescription:
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.status != PrescriptionStatus.DRAFT.value or (prescription.order_type == "PRESCRIPTION" and prescription.doctor_id != doctor.id) or (prescription.order_type == "RETAIL" and prescription.doctor_id != doctor.id):
        raise InvalidStateTransitionError("Only your draft prescription can be confirmed.")
    items = list(session.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id).order_by(PrescriptionItem.id)).all())
    if not items or any(item.snapshot_unit_price < 0 for item in items):
        raise InvalidRequestError("Every prescription item must have a valid non-negative retail price before confirmation.")
    try:
        _reserve_inventory(session, prescription, items)
        prescription.status = PrescriptionStatus.CONFIRMED.value
        aggregate_type = _order_aggregate_type(prescription)
        event_type = "retail_order.confirmed" if aggregate_type == "retail_order" else "prescription.confirmed"
        event = record_event(session, event_type=event_type, aggregate_type=aggregate_type, aggregate_id=prescription.id, operator_id=doctor.id, request_id=str(getattr(request.state, "request_id", "")), payload={"order_no": prescription.prescription_no, "order_type": prescription.order_type})
        create_task(session, event, task_type="PAYMENT_REQUIRED", audience_role="nurse", priority=50, dedupe_key=f"PAYMENT_REQUIRED:{prescription.id}")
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
    drugs = _load_orderable_drugs(session, payload.groups)
    _assert_drug_stock(session, _group_quantities(payload.groups))
    # Items reference groups, so items go first; a draft holds no reservations yet.
    session.query(PrescriptionItem).filter(PrescriptionItem.prescription_id == prescription.id).delete(synchronize_session=False)
    session.query(PrescriptionGroup).filter(PrescriptionGroup.prescription_id == prescription.id).delete(synchronize_session=False)
    session.flush()
    prescription.usage_summary = payload.usage_summary
    prescription.metadata_ = payload.metadata
    prescription.total_amount = _write_groups(session, prescription, payload.groups, drugs)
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
        order = session.get(Prescription, prescription_id)
        aggregate_type = _order_aggregate_type(order) if order else "prescription"
        event_type = "retail_order.dispensed" if aggregate_type == "retail_order" else "prescription.dispensed"
        event = record_event(session, event_type=event_type, aggregate_type=aggregate_type, aggregate_id=prescription_id, operator_id=current_operator.id, payload={"dispensed_item_count": result.dispensed_item_count}, dedupe_key=f"{event_type}:{prescription_id}")
        resolve_tasks_for_aggregate(session, aggregate_type, prescription_id, task_types={"DISPENSE_PENDING"}, note="Order dispensed")
        notify_event(session, event, {"event_type": event.event_type, "aggregate_type": aggregate_type, "aggregate_id": str(prescription_id)})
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
            cancel_tasks_for_aggregate(session, "payment", pending_payment.id, note=f"Payment task cancelled with prescription: {payload.reason}")
        prescription.status = PrescriptionStatus.CANCELLED.value
        prescription.cancellation_reason = payload.reason
        event = record_event(session, event_type="prescription.cancelled", aggregate_type="prescription", aggregate_id=prescription.id, operator_id=current_operator.id, payload={"reason": payload.reason}, dedupe_key=f"prescription.cancelled:{prescription.id}")
        cancel_tasks_for_aggregate(session, "prescription", prescription.id, note=f"Prescription cancelled: {payload.reason}")
        notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "prescription", "aggregate_id": str(prescription.id)})
        session.commit()
    except Exception:
        session.rollback()
        raise


@router.post("/{prescription_id}/refunds", response_model=PaymentRefundOrderResponse, status_code=status.HTTP_201_CREATED)
def refund_before_dispense(
    prescription_id: UUID,
    payload: PrescriptionRefundRequest,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_PRESCRIPTION_RETURN)),
) -> PaymentRefundOrder:
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.status != PrescriptionStatus.PAID.value:
        raise InvalidStateTransitionError("Only paid, undispensed prescriptions can be refunded without a medication return.")
    payment_order = session.scalar(select(PaymentOrder).where(PaymentOrder.prescription_id == prescription_id).with_for_update())
    if payment_order is None or payment_order.status != "PAID":
        raise InvalidStateTransitionError("A completed payment order is required for a refund.")
    _assert_no_pending_refund(session, prescription_id)
    existing_refund = session.scalar(
        select(PaymentRefundOrder)
        .where(
            PaymentRefundOrder.prescription_id == prescription_id,
            PaymentRefundOrder.refund_type == "PRE_DISPENSE",
            PaymentRefundOrder.status != "VOID",
        )
        .with_for_update()
    )
    if existing_refund is not None:
        raise InvalidStateTransitionError("This prescription already has an active pre-dispense refund order.")
    if payment_order.channel == "CASH" and payload.platform_refund_no:
        raise InvalidRequestError("Cash refunds must not include a platform refund number.")
    try:
        _release_inventory_reservation(session, prescription.id)
        refund_order = PaymentRefundOrder(
            refund_no=f"RF-{uuid7().hex[:16].upper()}",
            prescription_id=prescription.id,
            original_payment_id=payment_order.id,
            refund_type="PRE_DISPENSE",
            amount=-payment_order.amount,
            channel=payment_order.channel,
            platform_refund_no=payload.platform_refund_no,
            status="PENDING",
            operator_id=operator.id,
            reason=payload.reason,
        )
        session.add(refund_order)
        session.flush()
        prescription.status = PrescriptionStatus.CANCELLED.value
        prescription.cancellation_reason = payload.reason
        event = record_event(session, event_type="refund.pending", aggregate_type="refund", aggregate_id=refund_order.id, operator_id=operator.id, payload={"prescription_id": str(prescription.id), "amount": str(refund_order.amount)}, dedupe_key=f"refund.pending:{refund_order.id}")
        create_task(session, event, task_type="REFUND_CONFIRM_PENDING", audience_role="nurse", priority=60, dedupe_key=f"REFUND_CONFIRM:{refund_order.id}")
        source_aggregate_type = _order_aggregate_type(prescription)
        cancelled_event_type = "retail_order.cancelled" if source_aggregate_type == "retail_order" else "prescription.cancelled"
        cancelled_event = record_event(session, event_type=cancelled_event_type, aggregate_type=source_aggregate_type, aggregate_id=prescription.id, operator_id=operator.id, payload={"reason": payload.reason}, dedupe_key=f"{cancelled_event_type}:{prescription.id}")
        cancel_tasks_for_aggregate(session, source_aggregate_type, prescription.id, note="Order refunded before dispense")
        notify_event(session, cancelled_event, {"event_type": cancelled_event.event_type, "aggregate_type": source_aggregate_type, "aggregate_id": str(prescription.id)})
        session.commit()
        session.refresh(refund_order)
        return refund_order
    except Exception:
        session.rollback()
        raise


@router.post("/{prescription_id}/returns", response_model=PatientReturnResponse, status_code=status.HTTP_201_CREATED)
def return_prescription_medication(
    prescription_id: UUID,
    payload: PatientReturnRequest,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_PRESCRIPTION_RETURN)),
) -> PatientReturn:
    prescription = session.scalar(select(Prescription).where(Prescription.id == prescription_id).with_for_update())
    if prescription is None or prescription.status != PrescriptionStatus.DISPENSED.value:
        raise InvalidStateTransitionError("Only dispensed prescriptions can be returned.")
    payment_order = session.scalar(select(PaymentOrder).where(PaymentOrder.prescription_id == prescription_id).with_for_update())
    if payment_order is None or payment_order.status != "PAID":
        raise InvalidStateTransitionError("A paid payment order is required before processing a medication return.")
    _assert_no_pending_refund(session, prescription_id)
    items = {
        item.id: item
        for item in session.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription_id).order_by(PrescriptionItem.id).with_for_update()).all()
    }
    if not items:
        raise InvalidRequestError("Prescription has no items.")
    requested_item_ids = [item.prescription_item_id for item in payload.items]
    if len(requested_item_ids) != len(set(requested_item_ids)):
        raise InvalidRequestError("Each prescription item can appear only once per return order.")
    item_ids = sorted(items, key=str)
    allocation_rows = session.scalars(
        select(InventoryTransaction)
        .where(
            InventoryTransaction.transaction_type == "DISPENSE",
            InventoryTransaction.source_id.in_(item_ids),
        )
        .order_by(InventoryTransaction.batch_id, InventoryTransaction.occurred_at, InventoryTransaction.id)
        .with_for_update()
    ).all()
    allocation_batch_ids = sorted({row.batch_id for row in allocation_rows}, key=str)
    locked_batches = {
        batch.id: batch
        for batch in session.scalars(
            select(InventoryBatch).where(InventoryBatch.id.in_(allocation_batch_ids)).order_by(InventoryBatch.id).with_for_update()
        ).all()
    } if allocation_batch_ids else {}
    allocations_by_item: dict[UUID, list[InventoryTransaction]] = {item_id: [] for item_id in item_ids}
    for allocation in allocation_rows:
        allocations_by_item.setdefault(allocation.source_id, []).append(allocation)
    return_no = payload.return_no or f"PR-{uuid7().hex[:16].upper()}"
    return_order = PatientReturn(return_no=return_no, prescription_id=prescription_id, patient_id=prescription.patient_id, medical_record_id=prescription.medical_record_id, operator_id=operator.id, amount=0, reason=payload.reason)
    session.add(return_order)
    session.flush()
    total_refund = 0
    # Sort all requested prescription items before locking their source batches.
    # Every multi-row write therefore acquires locks in the same UUID order.
    for request_item in sorted(payload.items, key=lambda value: str(value.prescription_item_id)):
        prescription_item = items.get(request_item.prescription_item_id)
        if prescription_item is None:
            raise ResourceNotFoundError("Prescription item does not exist.")
        allocations = allocations_by_item.get(prescription_item.id, [])
        if not allocations:
            raise InvalidRequestError("This prescription item has no recorded dispense batches.")
        dispensed_total = sum(-row.quantity_delta_min_unit for row in allocations)
        returned_total = session.scalar(select(func.coalesce(func.sum(PatientReturnItem.quantity_min_unit), 0)).join(PatientReturn, PatientReturn.id == PatientReturnItem.return_id).where(PatientReturnItem.prescription_item_id == prescription_item.id, PatientReturn.status == "COMPLETED")) or 0
        remaining_returnable = max(dispensed_total - returned_total, 0)
        if request_item.quantity_to_return > remaining_returnable:
            raise InvalidRequestError(
                f"Return quantity exceeds the remaining returnable quantity ({remaining_returnable})."
            )
        remaining = request_item.quantity_to_return
        for allocation in allocations:
            if remaining <= 0:
                break
            batch = locked_batches.get(allocation.batch_id)
            if batch is None:
                raise InvalidRequestError("A dispensed inventory batch no longer exists.")
            already_returned_batch = session.scalar(select(func.coalesce(func.sum(PatientReturnItem.quantity_min_unit), 0)).join(PatientReturn, PatientReturn.id == PatientReturnItem.return_id).where(PatientReturnItem.prescription_item_id == prescription_item.id, PatientReturnItem.batch_id == allocation.batch_id, PatientReturn.status == "COMPLETED")) or 0
            available_from_allocation = max(-allocation.quantity_delta_min_unit - already_returned_batch, 0)
            quantity = min(available_from_allocation, remaining)
            if quantity <= 0:
                continue
            if request_item.action == "RESTOCK" and batch.expire_date < datetime.now(timezone.utc).date():
                raise InvalidRequestError("Expired medication must be disposed of instead of restocked.")
            session.add(PatientReturnItem(return_id=return_order.id, prescription_item_id=prescription_item.id, drug_id=prescription_item.drug_id, batch_id=batch.id, quantity_min_unit=quantity, action=request_item.action, unit_price=prescription_item.snapshot_unit_price, reason=request_item.reason))
            session.add(InventoryTransaction(batch_id=batch.id, transaction_type="RETURN", quantity_delta_min_unit=quantity, source_type="PATIENT_RETURN", source_id=return_order.id, operator_id=operator.id, reason=payload.reason))
            if request_item.action == "RESTOCK":
                batch.available_quantity_min += quantity
            else:
                session.add(InventoryTransaction(batch_id=batch.id, transaction_type="ADJUSTMENT", quantity_delta_min_unit=-quantity, source_type="PATIENT_RETURN_DISPOSAL", source_id=return_order.id, operator_id=operator.id, reason=request_item.reason or payload.reason))
            total_refund += prescription_item.snapshot_unit_price * quantity
            remaining -= quantity
        if remaining:
            raise InvalidRequestError("Return quantity cannot be allocated to the original dispense batches.")
    return_order.amount = -total_refund
    refunded_before = session.scalar(
        select(func.coalesce(func.sum(-PaymentRefundOrder.amount), 0))
        .where(
            PaymentRefundOrder.original_payment_id == payment_order.id,
            PaymentRefundOrder.status != "VOID",
        )
    ) or 0
    if refunded_before + total_refund > payment_order.amount:
        raise InvalidRequestError("The refund amount exceeds the original payment amount.")
    refund_order = PaymentRefundOrder(
        refund_no=f"RF-{uuid7().hex[:16].upper()}",
        prescription_id=prescription_id,
        original_payment_id=payment_order.id,
        patient_return_id=return_order.id,
        refund_type="MEDICATION_RETURN",
        amount=-total_refund,
        channel=payment_order.channel,
        status="PENDING",
        operator_id=operator.id,
        reason=payload.reason,
    )
    session.add(refund_order)
    session.flush()
    event = record_event(session, event_type="refund.pending", aggregate_type="refund", aggregate_id=refund_order.id, operator_id=operator.id, payload={"prescription_id": str(prescription.id), "amount": str(refund_order.amount)}, dedupe_key=f"refund.pending:{refund_order.id}")
    create_task(session, event, task_type="REFUND_CONFIRM_PENDING", audience_role="nurse", priority=60, dedupe_key=f"REFUND_CONFIRM:{refund_order.id}")
    notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "refund", "aggregate_id": str(refund_order.id)})
    session.commit()
    session.refresh(return_order)
    return _patient_return_response(session, return_order)


@router.get("/{prescription_id}/returns", response_model=list[PatientReturnResponse])
def list_patient_returns(
    prescription_id: UUID,
    session: Session = Depends(get_database_session),
    user=Depends(require_permission(PERM_PRESCRIPTION_READ)),
) -> list[PatientReturnResponse]:
    prescription = session.get(Prescription, prescription_id)
    if prescription is None:
        raise ResourceNotFoundError("Prescription does not exist or is not accessible.")
    rows = session.scalars(
        select(PatientReturn)
        .where(PatientReturn.prescription_id == prescription_id)
        .order_by(PatientReturn.created_at.desc(), PatientReturn.id.desc())
    ).all()
    return [_patient_return_response(session, row) for row in rows]
