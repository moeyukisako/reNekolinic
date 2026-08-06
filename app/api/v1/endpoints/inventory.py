from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.inventory_schemas import DrugCreateRequest, DrugResponse, DrugRetailPriceUpdateRequest, InventoryAdjustmentRequest, InventoryBatchCreateRequest, InventoryBatchResponse, InventoryTransactionResponse
from app.api.schemas.operations_schemas import InventoryOverviewItem
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.exceptions import DuplicateDrugSkuError, InvalidRequestError, ResourceNotFoundError
from app.domain.access import PERM_DRUG_PRICE_UPDATE, PERM_INVENTORY_READ, PERM_SYSTEM_CONFIG
from app.infrastructure.database.models import Drug, InventoryBatch, InventoryTransaction

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post("/drugs", response_model=DrugResponse, status_code=status.HTTP_201_CREATED)
def create_drug(request: Request, payload: DrugCreateRequest, session: Session = Depends(get_database_session), admin=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> Drug:
    drug = Drug(**payload.model_dump())
    session.add(drug)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if "drug_sku_identity" in str(error.orig).lower() or "barcode" in str(error.orig).lower():
            raise DuplicateDrugSkuError("Drug SKU already exists.") from error
        raise InvalidRequestError("Drug data violates a database constraint.") from error
    session.refresh(drug)
    return drug


@router.get("/drugs", response_model=PageResponse[DrugResponse])
def list_drugs(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[DrugResponse]:
    query = select(Drug).where(Drug.is_active.is_(True)).order_by(Drug.generic_name, Drug.id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return PageResponse(items=list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()), total=total, page=page, page_size=page_size)


@router.post("/drugs/{drug_id}/batches", response_model=InventoryBatchResponse, status_code=status.HTTP_201_CREATED)
def create_inventory_batch(request: Request, drug_id: UUID, payload: InventoryBatchCreateRequest, session: Session = Depends(get_database_session), admin=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> InventoryBatch:
    if session.get(Drug, drug_id) is None:
        raise ResourceNotFoundError("Drug does not exist.")
    batch = InventoryBatch(drug_id=drug_id, available_quantity_min=0, **payload.model_dump())
    session.add(batch)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise InvalidRequestError("Inventory batch identity already exists or batch data violates a constraint.") from error
    session.refresh(batch)
    return batch


@router.get("/drugs/{drug_id}/batches", response_model=PageResponse[InventoryBatchResponse])
def list_inventory_batches(drug_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[InventoryBatchResponse]:
    if session.get(Drug, drug_id) is None:
        raise ResourceNotFoundError("Drug does not exist.")
    query = select(InventoryBatch).where(InventoryBatch.drug_id == drug_id).order_by(InventoryBatch.expire_date, InventoryBatch.id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return PageResponse(items=list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()), total=total, page=page, page_size=page_size)


@router.patch("/drugs/{drug_id}/retail-price")
def update_drug_retail_price(
    drug_id: UUID,
    payload: DrugRetailPriceUpdateRequest,
    session: Session = Depends(get_database_session),
    _operator=Depends(require_permission(PERM_DRUG_PRICE_UPDATE)),
) -> dict:
    drug = session.scalar(select(Drug).where(Drug.id == drug_id).with_for_update())
    if drug is None:
        raise ResourceNotFoundError("Drug does not exist.")
    drug.retail_price = payload.retail_price
    session.commit()
    return {"drug_id": drug_id, "retail_price": payload.retail_price}


@router.get("/transactions", response_model=PageResponse[InventoryTransactionResponse])
def list_inventory_transactions(batch_id: UUID | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[InventoryTransactionResponse]:
    query = select(InventoryTransaction).order_by(InventoryTransaction.occurred_at.desc(), InventoryTransaction.id.desc())
    if batch_id is not None:
        query = query.where(InventoryTransaction.batch_id == batch_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return PageResponse(items=list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()), total=total, page=page, page_size=page_size)


@router.get("/overview", response_model=PageResponse[InventoryOverviewItem])
def inventory_overview(drug_id: UUID | None = None, expiring_before: date | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[InventoryOverviewItem]:
    query = select(Drug, InventoryBatch).join(InventoryBatch, InventoryBatch.drug_id == Drug.id).where(Drug.is_active.is_(True))
    if drug_id is not None:
        query = query.where(Drug.id == drug_id)
    if expiring_before is not None:
        query = query.where(InventoryBatch.expire_date <= expiring_before)
    ordered = query.order_by(InventoryBatch.expire_date, Drug.generic_name)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.execute(ordered.offset((page - 1) * page_size).limit(page_size)).all()
    items = [{"drug_id": drug.id, "generic_name": drug.generic_name, "product_name": drug.product_name, "batch_id": batch.id, "batch_number": batch.batch_number, "expire_date": batch.expire_date, "available_quantity_min": batch.available_quantity_min, "reserved_quantity_min": batch.reserved_quantity_min, "sellable_quantity_min": batch.available_quantity_min - batch.reserved_quantity_min, "purchase_price": batch.purchase_price, "retail_price": drug.retail_price} for drug, batch in rows]
    return PageResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/expiring", response_model=PageResponse[InventoryOverviewItem])
def expiring_inventory(days: int = Query(default=90, ge=1, le=3650), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[InventoryOverviewItem]:
    return inventory_overview(expiring_before=date.today() + timedelta(days=days), page=page, page_size=page_size, session=session, operator=operator)


@router.post("/adjustments", status_code=status.HTTP_201_CREATED)
def adjust_inventory(request: Request, payload: InventoryAdjustmentRequest, session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> dict:
    source_id = operator.id
    for item in payload.items:
        if item.quantity_delta_min_unit == 0:
            raise InvalidRequestError("Adjustment quantity cannot be zero.")
        batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == item.batch_id).with_for_update())
        if batch is None:
            raise ResourceNotFoundError("Inventory batch does not exist.")
        if batch.available_quantity_min + item.quantity_delta_min_unit < batch.reserved_quantity_min:
            raise InvalidRequestError("Adjustment cannot reduce inventory below reserved quantities.")
        batch.available_quantity_min += item.quantity_delta_min_unit
        session.add(InventoryTransaction(batch_id=batch.id, transaction_type="ADJUSTMENT", quantity_delta_min_unit=item.quantity_delta_min_unit, source_type="INVENTORY_ADJUSTMENT", source_id=source_id, operator_id=operator.id, reason=payload.reason))
    session.commit()
    return {"reason": payload.reason, "adjusted_item_count": len(payload.items)}


