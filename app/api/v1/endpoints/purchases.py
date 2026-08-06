from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.purchase_schemas import PurchaseReceiptRequest, PurchaseReceiptResponse
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.exceptions import DuplicatePurchaseReceiptError, InvalidRequestError, ResourceNotFoundError
from app.domain.access import PERM_PURCHASE_READ, PERM_PURCHASE_RECEIVE
from app.infrastructure.database.models import Drug, InventoryBatch, InventoryTransaction, PurchaseReceipt, PurchaseReceiptItem, User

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
    drug_ids = {item.drug_id for item in items}
    batch_ids = {item.batch_id for item in items}
    drug_names = {
        drug_id: product_name or generic_name
        for drug_id, generic_name, product_name in session.execute(
            select(Drug.id, Drug.generic_name, Drug.product_name).where(Drug.id.in_(drug_ids))
        ).all()
    } if drug_ids else {}
    batch_numbers = dict(
        session.execute(select(InventoryBatch.id, InventoryBatch.batch_number).where(InventoryBatch.id.in_(batch_ids))).all()
    ) if batch_ids else {}
    for item in items:
        items_by_receipt[item.receipt_id].append(
            {
                "id": item.id,
                "drug_id": item.drug_id,
                "drug_name": drug_names.get(item.drug_id),
                "batch_id": item.batch_id,
                "batch_number": batch_numbers.get(item.batch_id),
                "quantity_min_unit": item.quantity_min_unit,
                "unit_price": item.unit_price,
            }
        )
    operator_ids = {receipt.operator_id for receipt in receipts}
    operator_names = dict(session.execute(select(User.id, User.real_name).where(User.id.in_(operator_ids))).all()) if operator_ids else {}
    return [
        {
            "receipt_id": receipt.id,
            "receipt_no": receipt.receipt_no,
            "supplier_name": receipt.supplier_name,
            "received_at": receipt.received_at,
            "operator_id": receipt.operator_id,
            "operator_name": operator_names.get(receipt.operator_id),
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
    return _purchase_responses(session, [receipt])[0]


@router.post("", response_model=PurchaseReceiptResponse, status_code=status.HTTP_201_CREATED)
def receive_purchase(payload: PurchaseReceiptRequest, session: Session = Depends(get_database_session), current_operator=Depends(require_permission(PERM_PURCHASE_RECEIVE))) -> dict:
    try:
        receipt = PurchaseReceipt(receipt_no=payload.receipt_no, supplier_name=payload.supplier_name, operator_id=current_operator.id)
        session.add(receipt)
        session.flush()
        for item in payload.items:
            if item.new_batch is not None:
                if session.get(Drug, item.drug_id) is None:
                    raise ResourceNotFoundError("Purchase item drug does not exist.")
                batch = InventoryBatch(
                    drug_id=item.drug_id,
                    batch_number=item.new_batch.batch_number,
                    expire_date=item.new_batch.expire_date,
                    available_quantity_min=0,
                    reserved_quantity_min=0,
                    purchase_price=item.unit_price,
                )
                session.add(batch)
                session.flush()
            else:
                batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == item.batch_id, InventoryBatch.drug_id == item.drug_id).with_for_update())
                if batch is None:
                    raise ResourceNotFoundError("Purchase item batch does not exist or does not match the drug.")
                batch.purchase_price = item.unit_price
            batch.available_quantity_min += item.quantity_min_unit
            session.add(PurchaseReceiptItem(receipt_id=receipt.id, drug_id=item.drug_id, batch_id=batch.id, quantity_min_unit=item.quantity_min_unit, unit_price=item.unit_price))
            session.add(InventoryTransaction(batch_id=batch.id, transaction_type="PURCHASE", quantity_delta_min_unit=item.quantity_min_unit, source_type="PURCHASE_RECEIPT", source_id=receipt.id, operator_id=current_operator.id))
        session.commit()
    except IntegrityError as error:
        session.rollback()
        message = str(error.orig).lower()
        if "purchase_receipts_receipt_no" in message or "receipt_no" in message:
            raise DuplicatePurchaseReceiptError("Purchase receipt number already exists.") from error
        raise InvalidRequestError("Purchase batch identity already exists or purchase data violates a database constraint.") from error
    except Exception:
        session.rollback()
        raise
    return _purchase_responses(session, [receipt])[0]
