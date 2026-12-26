from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.shared.drug_search import drug_initials
from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.inventory_schemas import DrugClassificationUpdateRequest, DrugCreateRequest, DrugResponse, DrugRetailPriceUpdateRequest, InventoryAdjustmentRequest, InventoryAdjustmentResponse, InventoryAdjustmentReversalRequest, InventoryBatchCreateRequest, InventoryBatchResponse, InventoryTransactionResponse
from app.api.schemas.operations_schemas import InventoryAlertSummary, InventoryDrugSummary, InventoryOverviewItem
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.exceptions import DuplicateDrugSkuError, InvalidRequestError, ResourceNotFoundError
from app.domain.access import PERM_DRUG_PRICE_UPDATE, PERM_INVENTORY_ADJUSTMENT_CREATE, PERM_INVENTORY_ADJUSTMENT_REVERSE, PERM_INVENTORY_READ, PERM_SYSTEM_CONFIG
from app.infrastructure.database.models import Drug, InventoryAdjustment, InventoryBatch, InventoryTransaction, User
from app.application.workflow_service import notify_event, record_event

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post("/drugs", response_model=DrugResponse, status_code=status.HTTP_201_CREATED)
def create_drug(request: Request, payload: DrugCreateRequest, session: Session = Depends(get_database_session), admin=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> Drug:
    drug = Drug(**payload.model_dump())
    if not (drug.pinyin_code or '').strip():
        drug.pinyin_code = drug_initials(drug.generic_name, drug.product_name)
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
def list_drugs(
    search: str | None = Query(default=None, max_length=100),
    # Which slot in a prescription the caller is filling. Filtering here rather than
    # in the browser matters: a page of results is capped, so a client-side filter
    # can hide every eligible carrier behind fifty ineligible tablets.
    injection_role: str | None = Query(default=None, max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_INVENTORY_READ)),
) -> PageResponse[DrugResponse]:
    query = select(Drug).where(Drug.is_active.is_(True)).order_by(Drug.generic_name, Drug.id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(Drug.generic_name.ilike(pattern), Drug.product_name.ilike(pattern), Drug.pinyin_code.ilike(pattern), Drug.barcode.ilike(pattern)))
    if injection_role == "SOLVENT":
        query = query.where(Drug.injection_role == "SOLVENT")
    elif injection_role == "ADDITIVE":
        # A carrier can also be a bottle's only content, so it stays eligible.
        query = query.where(Drug.injection_role != "NONE")
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    return PageResponse(items=list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()), total=total, page=page, page_size=page_size)


@router.get("/drugs/{drug_id}", response_model=DrugResponse)
def get_drug(drug_id: UUID, session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> Drug:
    """One drug by id, so a form can label a stored drug_id without searching for it."""
    drug = session.get(Drug, drug_id)
    if drug is None:
        raise ResourceNotFoundError("Drug does not exist.")
    return drug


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


@router.patch("/drugs/{drug_id}/classification", response_model=DrugResponse)
def update_drug_classification(
    drug_id: UUID,
    payload: DrugClassificationUpdateRequest,
    session: Session = Depends(get_database_session),
    _operator=Depends(require_permission(PERM_SYSTEM_CONFIG)),
) -> Drug:
    drug = session.scalar(select(Drug).where(Drug.id == drug_id).with_for_update())
    if drug is None:
        raise ResourceNotFoundError("Drug does not exist.")
    drug.dispensing_category = payload.dispensing_category
    drug.reimbursement_category = payload.reimbursement_category
    if payload.injection_role is not None:
        drug.injection_role = payload.injection_role
    session.commit()
    session.refresh(drug)
    return drug


@router.get("/transactions", response_model=PageResponse[InventoryTransactionResponse])
def list_inventory_transactions(batch_id: UUID | None = None, transaction_type: str | None = Query(default=None, max_length=20), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[InventoryTransactionResponse]:
    query = select(InventoryTransaction).order_by(InventoryTransaction.occurred_at.desc(), InventoryTransaction.id.desc())
    if batch_id is not None:
        query = query.where(InventoryTransaction.batch_id == batch_id)
    if transaction_type is not None:
        query = query.where(InventoryTransaction.transaction_type == transaction_type.upper())
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    operator_ids = {row.operator_id for row in rows}
    operator_names = dict(session.execute(select(User.id, User.real_name).where(User.id.in_(operator_ids))).all()) if operator_ids else {}
    return PageResponse(items=[{**InventoryTransactionResponse.model_validate(row).model_dump(), "operator_name": operator_names.get(row.operator_id)} for row in rows], total=total, page=page, page_size=page_size)


@router.get("/overview", response_model=PageResponse[InventoryOverviewItem])
def inventory_overview(drug_id: UUID | None = None, expiring_before: date | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[InventoryOverviewItem]:
    query = select(Drug, InventoryBatch).join(InventoryBatch, InventoryBatch.drug_id == Drug.id).where(Drug.is_active.is_(True))
    if drug_id is not None:
        query = query.where(Drug.id == drug_id)
    if expiring_before is not None:
        query = query.where(InventoryBatch.expire_date <= expiring_before)
    ordered = query.order_by(InventoryBatch.expire_date, Drug.generic_name, InventoryBatch.id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.execute(ordered.offset((page - 1) * page_size).limit(page_size)).all()
    items = [{"drug_id": drug.id, "generic_name": drug.generic_name, "product_name": drug.product_name, "batch_id": batch.id, "batch_number": batch.batch_number, "expire_date": batch.expire_date, "available_quantity_min": batch.available_quantity_min, "reserved_quantity_min": batch.reserved_quantity_min or 0, "sellable_quantity_min": batch.available_quantity_min - (batch.reserved_quantity_min or 0), "purchase_price": batch.purchase_price, "retail_price": drug.retail_price} for drug, batch in rows]
    return PageResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/drug-summary", response_model=PageResponse[InventoryDrugSummary])
def inventory_drug_summary(
    drug_id: UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _operator=Depends(require_permission(PERM_INVENTORY_READ)),
) -> PageResponse[InventoryDrugSummary]:
    sellable_expr = case(
        (
            and_(
                InventoryBatch.expire_date >= func.current_date(),
                (InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0)) > 0,
            ),
            InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0),
        ),
        else_=0,
    )
    query = (
        select(
            Drug.id.label("drug_id"),
            Drug.generic_name,
            Drug.product_name,
            func.coalesce(func.sum(sellable_expr), 0).label("sellable_quantity_min"),
            func.coalesce(func.sum(InventoryBatch.available_quantity_min), 0).label("available_quantity_min"),
            func.coalesce(func.sum(InventoryBatch.reserved_quantity_min), 0).label("reserved_quantity_min"),
            func.count(InventoryBatch.id).label("batch_count"),
            func.min(InventoryBatch.expire_date).filter(
                InventoryBatch.available_quantity_min > 0,
                InventoryBatch.expire_date >= func.current_date(),
            ).label("next_expiry"),
            func.count(InventoryBatch.id).filter(
                InventoryBatch.available_quantity_min > 0,
                InventoryBatch.expire_date < func.current_date(),
            ).label("expired_batches"),
        )
        .select_from(Drug)
        .outerjoin(InventoryBatch, InventoryBatch.drug_id == Drug.id)
        .where(Drug.is_active.is_(True))
        .group_by(Drug.id, Drug.generic_name, Drug.product_name)
        .order_by(Drug.generic_name, Drug.id)
    )
    if drug_id is not None:
        query = query.where(Drug.id == drug_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.execute(query.offset((page - 1) * page_size).limit(page_size)).mappings().all()
    return PageResponse(items=[dict(row) for row in rows], total=total, page=page, page_size=page_size)


@router.get("/expiring", response_model=PageResponse[InventoryOverviewItem])
def expiring_inventory(days: int = Query(default=90, ge=1, le=3650), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_READ))) -> PageResponse[InventoryOverviewItem]:
    return inventory_overview(expiring_before=date.today() + timedelta(days=days), page=page, page_size=page_size, session=session, operator=operator)


@router.get("/alerts", response_model=InventoryAlertSummary)
def inventory_alerts(
    days: int = Query(default=90, ge=1, le=3650),
    low_stock_threshold: int = Query(default=10, ge=0, le=1_000_000),
    session: Session = Depends(get_database_session),
    _operator=Depends(require_permission(PERM_INVENTORY_READ)),
) -> InventoryAlertSummary:
    """Return drug-level alert counts without page-size truncation."""
    sellable_expr = case(
        (
            and_(
                InventoryBatch.expire_date >= func.current_date(),
                (InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0)) > 0,
            ),
            InventoryBatch.available_quantity_min - func.coalesce(InventoryBatch.reserved_quantity_min, 0),
        ),
        else_=0,
    )
    stock_rows = session.execute(
        select(Drug.id, func.coalesce(func.sum(sellable_expr), 0))
        .outerjoin(InventoryBatch, InventoryBatch.drug_id == Drug.id)
        .where(Drug.is_active.is_(True))
        .group_by(Drug.id)
    ).all()
    low_stock_ids = {drug_id for drug_id, quantity in stock_rows if int(quantity) <= low_stock_threshold}
    active_batch_rows = session.execute(
        select(InventoryBatch.drug_id, InventoryBatch.expire_date).join(Drug).where(Drug.is_active.is_(True), InventoryBatch.available_quantity_min > 0)
    ).all()
    today = session.scalar(select(func.current_date()))
    warning_date = today + timedelta(days=days)
    expired_ids = {drug_id for drug_id, expire_date in active_batch_rows if expire_date < today}
    expiring_ids = {drug_id for drug_id, expire_date in active_batch_rows if today <= expire_date <= warning_date}
    return InventoryAlertSummary(
        low_stock_drug_count=len(low_stock_ids),
        expiring_drug_count=len(expiring_ids),
        expired_drug_count=len(expired_ids),
        total_alert_drug_count=len(low_stock_ids | expiring_ids | expired_ids),
    )


@router.post("/adjustments", status_code=status.HTTP_201_CREATED)
def adjust_inventory(request: Request, payload: InventoryAdjustmentRequest, session: Session = Depends(get_database_session), operator=Depends(require_permission(PERM_INVENTORY_ADJUSTMENT_CREATE))) -> dict:
    adjustment = InventoryAdjustment(operator_id=operator.id, reason=payload.reason)
    session.add(adjustment)
    session.flush()
    for item in sorted(payload.items, key=lambda value: str(value.batch_id)):
        if item.quantity_delta_min_unit == 0:
            raise InvalidRequestError("Adjustment quantity cannot be zero.")
        batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == item.batch_id).with_for_update())
        if batch is None:
            raise ResourceNotFoundError("Inventory batch does not exist.")
        if batch.available_quantity_min + item.quantity_delta_min_unit < batch.reserved_quantity_min:
            raise InvalidRequestError("Adjustment cannot reduce inventory below reserved quantities.")
        batch.available_quantity_min += item.quantity_delta_min_unit
        session.add(InventoryTransaction(batch_id=batch.id, transaction_type="ADJUSTMENT", quantity_delta_min_unit=item.quantity_delta_min_unit, source_type="INVENTORY_ADJUSTMENT", source_id=adjustment.id, operator_id=operator.id, reason=payload.reason))
    event = record_event(session, event_type="inventory_adjustment.created", aggregate_type="inventory_adjustment", aggregate_id=adjustment.id, operator_id=operator.id, payload={"reason": payload.reason, "item_count": len(payload.items)}, dedupe_key=f"inventory_adjustment.created:{adjustment.id}")
    notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "inventory_adjustment", "aggregate_id": str(adjustment.id)})
    session.commit()
    return {"adjustment_id": adjustment.id, "reason": payload.reason, "adjusted_item_count": len(payload.items)}


@router.get("/adjustments", response_model=PageResponse[InventoryAdjustmentResponse])
def list_adjustments(
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_INVENTORY_READ)),
) -> PageResponse[InventoryAdjustmentResponse]:
    query = select(InventoryAdjustment).order_by(InventoryAdjustment.created_at.desc(), InventoryAdjustment.id.desc())
    if status_filter:
        query = query.where(InventoryAdjustment.status == status_filter.upper())
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    operator_ids = {row.operator_id for row in rows}
    names = dict(session.execute(select(User.id, User.real_name).where(User.id.in_(operator_ids))).all()) if operator_ids else {}
    return PageResponse(
        items=[
            {
                "id": row.id,
                "reason": row.reason,
                "adjustment_type": row.adjustment_type,
                "status": row.status,
                "operator_id": row.operator_id,
                "operator_name": names.get(row.operator_id),
                "created_at": row.created_at,
                "reversed_at": row.reversed_at,
                "reversal_reason": row.reversal_reason,
            }
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/adjustments/{adjustment_id}/reverse", response_model=InventoryAdjustmentResponse)
def reverse_adjustment(
    adjustment_id: UUID,
    payload: InventoryAdjustmentReversalRequest,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_INVENTORY_ADJUSTMENT_REVERSE)),
) -> InventoryAdjustment:
    adjustment = session.scalar(select(InventoryAdjustment).where(InventoryAdjustment.id == adjustment_id).with_for_update())
    if adjustment is None:
        raise ResourceNotFoundError("Inventory adjustment does not exist.")
    if adjustment.status != "ACTIVE" or adjustment.adjustment_type != "ADJUSTMENT":
        raise InvalidRequestError("Only active manual adjustments can be reversed.")
    transactions = session.scalars(select(InventoryTransaction).where(InventoryTransaction.source_type == "INVENTORY_ADJUSTMENT", InventoryTransaction.source_id == adjustment.id).order_by(InventoryTransaction.batch_id, InventoryTransaction.id).with_for_update()).all()
    for transaction in transactions:
        batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == transaction.batch_id).with_for_update())
        if batch is None or batch.available_quantity_min + (-transaction.quantity_delta_min_unit) < batch.reserved_quantity_min:
            raise InvalidRequestError("Reversal would violate reserved inventory.")
        batch.available_quantity_min -= transaction.quantity_delta_min_unit
        session.add(InventoryTransaction(batch_id=batch.id, transaction_type="ADJUSTMENT", quantity_delta_min_unit=-transaction.quantity_delta_min_unit, source_type="INVENTORY_ADJUSTMENT_REVERSAL", source_id=adjustment.id, operator_id=operator.id, reason=payload.reason))
    adjustment.status = "REVERSED"
    adjustment.reversed_at = datetime.now(timezone.utc)
    adjustment.reversed_by_id = operator.id
    adjustment.reversal_reason = payload.reason
    event = record_event(session, event_type="inventory_adjustment.reversed", aggregate_type="inventory_adjustment", aggregate_id=adjustment.id, operator_id=operator.id, payload={"reason": payload.reason}, dedupe_key=f"inventory_adjustment.reversed:{adjustment.id}")
    notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "inventory_adjustment", "aggregate_id": str(adjustment.id)})
    session.commit()
    session.refresh(adjustment)
    return adjustment


@router.post("/batches/{batch_id}/expire", response_model=InventoryAdjustmentResponse)
def expire_batch(
    batch_id: UUID,
    session: Session = Depends(get_database_session),
    operator=Depends(require_permission(PERM_SYSTEM_CONFIG)),
) -> InventoryAdjustment:
    batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == batch_id).with_for_update())
    if batch is None:
        raise ResourceNotFoundError("Inventory batch does not exist.")
    if batch.expire_date >= date.today():
        raise InvalidRequestError("Only expired batches can be processed.")
    if batch.reserved_quantity_min > 0:
        raise InvalidRequestError("Expired batch still has reserved inventory.")
    if batch.available_quantity_min <= 0:
        raise InvalidRequestError("Expired batch has no inventory to process.")
    drug = session.get(Drug, batch.drug_id)
    quantity = batch.available_quantity_min
    adjustment = InventoryAdjustment(operator_id=operator.id, adjustment_type="EXPIRE", reason=f"Drug {drug.product_name or drug.generic_name if drug else batch.drug_id}, batch {batch.batch_number} expired on {batch.expire_date:%Y%m%d}; destroy strictly after processing.")
    batch.available_quantity_min = 0
    session.add(adjustment)
    session.flush()
    session.add(InventoryTransaction(batch_id=batch.id, transaction_type="EXPIRE", quantity_delta_min_unit=-quantity, source_type="INVENTORY_EXPIRY", source_id=adjustment.id, operator_id=operator.id, reason=adjustment.reason))
    event = record_event(session, event_type="inventory_batch.expired", aggregate_type="inventory_batch", aggregate_id=batch.id, operator_id=operator.id, payload={"adjustment_id": str(adjustment.id), "reason": adjustment.reason}, dedupe_key=f"inventory_batch.expired:{batch.id}:{adjustment.id}")
    notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "inventory_batch", "aggregate_id": str(batch.id)})
    session.commit()
    session.refresh(adjustment)
    return adjustment


