from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.pagination_schemas import PageResponse
from app.api.schemas.prescription_schemas import PrescriptionDetailResponse, PrescriptionResponse
from app.api.schemas.retail_schemas import RetailOrderCreateRequest
from app.api.schemas.return_schemas import PatientReturnRequest, PatientReturnResponse, PaymentRefundOrderResponse, PrescriptionRefundRequest
from app.domain.access import PERM_PRESCRIPTION_RETURN, PERM_RETAIL_ORDER_CREATE, PERM_RETAIL_ORDER_READ
from app.domain.exceptions import InvalidRequestError, ResourceNotFoundError
from app.infrastructure.database.models import Drug, Prescription, PrescriptionItem
from app.shared.ids import uuid7
from app.api.v1.endpoints.prescriptions import _assert_drug_stock, _prescription_details, _prescription_detail, list_patient_returns, refund_before_dispense, return_prescription_medication

router = APIRouter(prefix="/retail-orders", tags=["retail-orders"])


@router.get("", response_model=PageResponse[PrescriptionDetailResponse])
def list_retail_orders(
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _operator=Depends(require_permission(PERM_RETAIL_ORDER_READ)),
) -> PageResponse[PrescriptionDetailResponse]:
    query = select(Prescription).where(Prescription.order_type == "RETAIL").order_by(Prescription.created_at.desc(), Prescription.id.desc())
    if search:
        pattern = f"%{search}%"
        try:
            search_uuid = UUID(search.strip())
        except ValueError:
            search_uuid = None
        query = query.where((Prescription.prescription_no.ilike(pattern)) | ((Prescription.id == search_uuid) if search_uuid else False))
    if status_filter:
        query = query.where(Prescription.status == status_filter.upper())
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    return PageResponse(items=_prescription_details(session, rows), total=total, page=page, page_size=page_size)


@router.get("/{order_id}", response_model=PrescriptionDetailResponse)
def get_retail_order(order_id: UUID, session: Session = Depends(get_database_session), _operator=Depends(require_permission(PERM_RETAIL_ORDER_READ))) -> PrescriptionDetailResponse:
    order = session.scalar(select(Prescription).where(Prescription.id == order_id, Prescription.order_type == "RETAIL"))
    if order is None:
        raise ResourceNotFoundError("Retail order does not exist.")
    return _prescription_detail(session, order)


@router.post("", response_model=PrescriptionResponse, status_code=status.HTTP_201_CREATED)
def create_retail_order(
    _request: Request,
    payload: RetailOrderCreateRequest,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_RETAIL_ORDER_CREATE)),
) -> Prescription:
    drug_ids = [item.drug_id for item in payload.items]
    if len(drug_ids) != len(set(drug_ids)):
        raise InvalidRequestError("A retail order cannot contain the same drug more than once.")
    drugs = {drug.id: drug for drug in session.scalars(select(Drug).where(Drug.id.in_(drug_ids), Drug.is_active.is_(True))).all()}
    if len(drugs) != len(set(drug_ids)):
        raise ResourceNotFoundError("One or more drugs do not exist or are inactive.")
    restricted = [drug for drug in drugs.values() if drug.dispensing_category.startswith("RX")]
    if restricted:
        raise InvalidRequestError("Retail orders cannot contain prescription-only drugs.")
    quantities = {drug_id: next(item.quantity_min_unit for item in payload.items if item.drug_id == drug_id) for drug_id in set(drug_ids)}
    _assert_drug_stock(session, quantities)
    order = Prescription(
        prescription_no=f"RET-{uuid7().hex[:16].upper()}",
        patient_id=None,
        medical_record_id=None,
        doctor_id=operator.id,
        status="DRAFT",
        order_type="RETAIL",
        usage_summary=payload.usage_summary,
        metadata_=payload.metadata,
        total_amount=0,
    )
    session.add(order)
    session.flush()
    total = 0
    for item in sorted(payload.items, key=lambda value: str(value.drug_id)):
        drug = drugs[item.drug_id]
        total += drug.retail_price * item.quantity_min_unit
        session.add(PrescriptionItem(prescription_id=order.id, drug_id=drug.id, quantity_min_unit=item.quantity_min_unit, snapshot_unit_price=drug.retail_price, snapshot_name=drug.product_name or drug.generic_name, snapshot_specification=drug.specification, usage=item.usage))
    order.total_amount = total
    session.commit()
    session.refresh(order)
    return order


@router.post("/{order_id}/refunds", response_model=PaymentRefundOrderResponse, status_code=status.HTTP_201_CREATED)
def refund_retail_order(
    order_id: UUID,
    payload: PrescriptionRefundRequest,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_PRESCRIPTION_RETURN)),
):
    order = session.scalar(select(Prescription).where(Prescription.id == order_id, Prescription.order_type == "RETAIL"))
    if order is None:
        raise ResourceNotFoundError("Retail order does not exist.")
    return refund_before_dispense(order_id, payload, session, operator)


@router.get("/{order_id}/returns", response_model=list[PatientReturnResponse])
def list_retail_returns(
    order_id: UUID,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_RETAIL_ORDER_READ)),
):
    order = session.scalar(select(Prescription).where(Prescription.id == order_id, Prescription.order_type == "RETAIL"))
    if order is None:
        raise ResourceNotFoundError("Retail order does not exist.")
    return list_patient_returns(order_id, session, operator)


@router.post("/{order_id}/returns", response_model=PatientReturnResponse, status_code=status.HTTP_201_CREATED)
def return_retail_order(
    order_id: UUID,
    payload: PatientReturnRequest,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_PRESCRIPTION_RETURN)),
):
    order = session.scalar(select(Prescription).where(Prescription.id == order_id, Prescription.order_type == "RETAIL"))
    if order is None:
        raise ResourceNotFoundError("Retail order does not exist.")
    return return_prescription_medication(order_id, payload, session, operator)
