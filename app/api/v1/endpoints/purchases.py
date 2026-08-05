from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.purchase_schemas import PurchaseReceiptRequest, PurchaseReceiptResponse
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.exceptions import DuplicatePurchaseReceiptError, ResourceNotFoundError
from app.domain.access import PERM_PURCHASE_READ, PERM_PURCHASE_RECEIVE
from app.infrastructure.database.models import InventoryBatch, InventoryTransaction, PurchaseReceipt, PurchaseReceiptItem

router = APIRouter(prefix="/purchase-receipts", tags=["purchases"])


def _purchase_responses(session: Session, receipts: list[PurchaseReceipt]) -> list[dict]:
    if not receipts:
        return []
    receipt_ids = [receipt.id for receipt in receipts]
    items = session.scalars(
        select(PurchaseReceiptItem)
        .where(PurchaseReceiptItem.receipt_id.in_(receipt_ids))
        .order_by(PurchaseReceiptItem.receipt_id, PurchaseReceiptItem.id)
    ).all()
    items_by_receipt = {receipt_id: [] for receipt_id in receipt_ids}
    for item in items:
        items_by_receipt[item.receipt_id].append(item)
    return [
        {
            "receipt_id": receipt.id,
            "receipt_no": receipt.receipt_no,
            "supplier_name": receipt.supplier_name,
            "received_at": receipt.received_at,
            "operator_id": receipt.operator_id,
            "status": receipt.status,
            "items": items_by_receipt[receipt.id],
        }
        for receipt in receipts
    ]


@router.get("", response_model=PageResponse[PurchaseReceiptResponse])
def list_purchase_receipts(
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _user=Depends(require_permission(PERM_PURCHASE_READ)),
) -> PageResponse[PurchaseReceiptResponse]:
    query = select(PurchaseReceipt).order_by(PurchaseReceipt.received_at.desc(), PurchaseReceipt.id.desc())
    if status_filter is not None:
        query = query.where(PurchaseReceipt.status == status_filter)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    return PageResponse(items=_purchase_responses(session, rows), total=total, page=page, page_size=page_size)


@router.get("/{receipt_id}", response_model=PurchaseReceiptResponse)
def get_purchase_receipt(receipt_id: UUID, session: Session = Depends(get_database_session), _user=Depends(require_permission(PERM_PURCHASE_READ))) -> dict:
    receipt = session.get(PurchaseReceipt, receipt_id)
    if receipt is None:
        raise ResourceNotFoundError("Purchase receipt does not exist.")
    items = list(session.scalars(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == receipt_id)).all())
    return {"receipt_id": receipt.id, "receipt_no": receipt.receipt_no, "supplier_name": receipt.supplier_name, "received_at": receipt.received_at, "operator_id": receipt.operator_id, "status": receipt.status, "items": [{"id": item.id, "drug_id": item.drug_id, "batch_id": item.batch_id, "quantity_min_unit": item.quantity_min_unit, "unit_price": item.unit_price} for item in items]}


@router.post("", response_model=PurchaseReceiptResponse, status_code=status.HTTP_201_CREATED)
def receive_purchase(payload: PurchaseReceiptRequest, session: Session = Depends(get_database_session), current_operator=Depends(require_permission(PERM_PURCHASE_RECEIVE))) -> dict:
    receipt = PurchaseReceipt(receipt_no=payload.receipt_no, supplier_name=payload.supplier_name, operator_id=current_operator.id)
    session.add(receipt)
    session.flush()
    for item in payload.items:
        batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == item.batch_id, InventoryBatch.drug_id == item.drug_id).with_for_update())
        if batch is None:
            raise ResourceNotFoundError("Purchase item batch does not exist or does not match the drug.")
        batch.available_quantity_min += item.quantity_min_unit
        batch.purchase_price = item.unit_price
        session.add(PurchaseReceiptItem(receipt_id=receipt.id, drug_id=item.drug_id, batch_id=item.batch_id, quantity_min_unit=item.quantity_min_unit, unit_price=item.unit_price))
        session.add(InventoryTransaction(batch_id=item.batch_id, transaction_type="PURCHASE", quantity_delta_min_unit=item.quantity_min_unit, source_type="PURCHASE_RECEIPT", source_id=receipt.id, operator_id=current_operator.id))
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise DuplicatePurchaseReceiptError("Purchase receipt number already exists.") from error
    items = list(session.scalars(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == receipt.id)).all())
    return {
        "receipt_id": receipt.id,
        "receipt_no": receipt.receipt_no,
        "supplier_name": receipt.supplier_name,
        "received_at": receipt.received_at,
        "operator_id": receipt.operator_id,
        "status": receipt.status,
        "items": items,
    }
