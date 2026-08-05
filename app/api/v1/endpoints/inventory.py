from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_database_session, require_admin
from app.api.schemas.inventory_schemas import DrugCreateRequest, DrugResponse, InventoryAdjustmentRequest, InventoryBatchCreateRequest, InventoryBatchResponse, InventoryTransactionResponse
from app.domain.exceptions import InvalidRequestError
from app.infrastructure.database.models import Drug, InventoryBatch, InventoryTransaction

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post("/drugs", response_model=DrugResponse, status_code=status.HTTP_201_CREATED)
def create_drug(request: Request, payload: DrugCreateRequest, session: Session = Depends(get_database_session), admin=Depends(require_admin)) -> Drug:
    _set_audit_context(session, admin.id, request)
    drug = Drug(**payload.model_dump())
    session.add(drug)
    try:
        session.commit()
    except Exception as error:
        session.rollback()
        raise InvalidRequestError("Drug SKU already exists or drug data is invalid.") from error
    session.refresh(drug)
    return drug


@router.get("/drugs", response_model=list[DrugResponse])
def list_drugs(session: Session = Depends(get_database_session), operator=Depends(get_current_user)) -> list[Drug]:
    return list(session.scalars(select(Drug).where(Drug.is_active.is_(True)).order_by(Drug.generic_name, Drug.id)).all())


@router.post("/drugs/{drug_id}/batches", response_model=InventoryBatchResponse, status_code=status.HTTP_201_CREATED)
def create_inventory_batch(request: Request, drug_id: UUID, payload: InventoryBatchCreateRequest, session: Session = Depends(get_database_session), admin=Depends(require_admin)) -> InventoryBatch:
    _set_audit_context(session, admin.id, request)
    if session.get(Drug, drug_id) is None:
        raise InvalidRequestError("Drug does not exist.")
    batch = InventoryBatch(drug_id=drug_id, available_quantity_min=0, **payload.model_dump())
    session.add(batch)
    try:
        session.commit()
    except Exception as error:
        session.rollback()
        raise InvalidRequestError("Inventory batch already exists or batch data is invalid.") from error
    session.refresh(batch)
    return batch


@router.get("/drugs/{drug_id}/batches", response_model=list[InventoryBatchResponse])
def list_inventory_batches(drug_id: UUID, session: Session = Depends(get_database_session), operator=Depends(get_current_user)) -> list[InventoryBatch]:
    return list(session.scalars(select(InventoryBatch).where(InventoryBatch.drug_id == drug_id).order_by(InventoryBatch.expire_date, InventoryBatch.id)).all())


@router.get("/transactions", response_model=list[InventoryTransactionResponse])
def list_inventory_transactions(batch_id: UUID | None = None, session: Session = Depends(get_database_session), operator=Depends(get_current_user)) -> list[InventoryTransaction]:
    query = select(InventoryTransaction).order_by(InventoryTransaction.occurred_at.desc(), InventoryTransaction.id.desc())
    if batch_id is not None:
        query = query.where(InventoryTransaction.batch_id == batch_id)
    return list(session.scalars(query).all())


@router.post("/adjustments", status_code=status.HTTP_201_CREATED)
def adjust_inventory(request: Request, payload: InventoryAdjustmentRequest, session: Session = Depends(get_database_session), operator=Depends(require_admin)) -> dict:
    _set_audit_context(session, operator.id, request)
    source_id = operator.id
    for item in payload.items:
        if item.quantity_delta_min == 0:
            raise InvalidRequestError("Adjustment quantity cannot be zero.")
        batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == item.batch_id).with_for_update())
        if batch is None:
            raise InvalidRequestError("Inventory batch does not exist.")
        if batch.available_quantity_min + item.quantity_delta_min < 0:
            raise InvalidRequestError("Adjustment cannot make inventory negative.")
        batch.available_quantity_min += item.quantity_delta_min
        session.add(InventoryTransaction(batch_id=batch.id, transaction_type="ADJUSTMENT", quantity_delta_min=item.quantity_delta_min, source_type="INVENTORY_ADJUSTMENT", source_id=source_id, operator_id=operator.id, reason=payload.reason))
    session.commit()
    return {"reason": payload.reason, "adjusted_item_count": len(payload.items)}


def _set_audit_context(session: Session, operator_id: UUID, request: Request) -> None:
    session.execute(text("SELECT set_config('application.current_operator_id', :operator_id, true)"), {"operator_id": str(operator_id)})
    session.execute(text("SELECT set_config('application.request_id', :request_id, true)"), {"request_id": str(request.state.request_id)})