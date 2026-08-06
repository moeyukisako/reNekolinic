from pathlib import Path
import hashlib
import json
from uuid import UUID
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Header, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.purchase_schemas import PurchaseReceiptRequest, PurchaseReceiptResponse
from app.api.schemas.pagination_schemas import PageResponse
from app.domain.exceptions import DuplicatePurchaseReceiptError, InvalidRequestError, ResourceNotFoundError
from app.domain.access import PERM_PURCHASE_READ, PERM_PURCHASE_RECEIVE, PERM_PURCHASE_RETURN
from app.infrastructure.database.models import Drug, InventoryBatch, InventoryTransaction, PurchaseReceipt, PurchaseReceiptItem, SupplierReturn, SupplierReturnItem, User
from app.api.schemas.return_schemas import SupplierReturnRequest, SupplierReturnResponse
from app.shared.ids import uuid7
from app.application.workflow_service import notify_event, record_event

router = APIRouter(prefix="/purchase-receipts", tags=["purchases"])
PURCHASE_ATTACHMENT_DIRECTORY = Path(__file__).resolve().parents[4] / "frontend" / "public" / "purchase-attachments"
ALLOWED_ATTACHMENT_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024


def _purchase_fingerprint(payload: PurchaseReceiptRequest) -> str:
    canonical = payload.model_dump(mode="json", exclude_none=True)
    return hashlib.sha256(json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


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
            "total_amount": receipt.total_amount,
            "attachments": receipt.attachments,
            "items": items_by_receipt[receipt.id],
        }
        for receipt in receipts
    ]


def _supplier_return_response(session: Session, return_order: SupplierReturn) -> SupplierReturnResponse:
    items = session.scalars(
        select(SupplierReturnItem)
        .where(SupplierReturnItem.return_id == return_order.id)
        .order_by(SupplierReturnItem.id)
    ).all()
    return SupplierReturnResponse.model_validate(
        {
            **SupplierReturnResponse.model_validate(return_order).model_dump(),
            "items": [
                {
                    "id": item.id,
                    "receipt_item_id": item.receipt_item_id,
                    "drug_id": item.drug_id,
                    "batch_id": item.batch_id,
                    "quantity_min_unit": item.quantity_min_unit,
                    "unit_price": item.unit_price,
                }
                for item in items
            ],
        }
    )


@router.get("", response_model=PageResponse[PurchaseReceiptResponse])
def list_purchase_receipts(
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _user=Depends(require_permission(PERM_PURCHASE_READ)),
) -> PageResponse[PurchaseReceiptResponse]:
    query = select(PurchaseReceipt).order_by(PurchaseReceipt.received_at.desc(), PurchaseReceipt.id.desc())
    if search:
        pattern = f"%{search}%"
        try:
            search_uuid = UUID(search.strip())
        except ValueError:
            search_uuid = None
        query = query.where(or_(PurchaseReceipt.receipt_no.ilike(pattern), PurchaseReceipt.supplier_name.ilike(pattern), (PurchaseReceipt.id == search_uuid) if search_uuid else False, (PurchaseReceipt.operator_id == search_uuid) if search_uuid else False))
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
def receive_purchase(
    payload: PurchaseReceiptRequest,
    session: Session = Depends(get_database_session),
    current_operator=Depends(require_permission(PERM_PURCHASE_RECEIVE)),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", min_length=1, max_length=100),
) -> dict:
    receipt_no = payload.receipt_no or f"PO-{uuid7().hex[:16].upper()}"
    fingerprint = _purchase_fingerprint(payload)
    if idempotency_key:
        existing = session.scalar(select(PurchaseReceipt).where(PurchaseReceipt.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.idempotency_fingerprint and existing.idempotency_fingerprint != fingerprint:
                raise InvalidRequestError("Idempotency-Key was already used with different purchase data.")
            return _purchase_responses(session, [existing])[0]
    existing_by_no = session.scalar(select(PurchaseReceipt).where(PurchaseReceipt.receipt_no == receipt_no))
    if existing_by_no is not None:
        if idempotency_key and existing_by_no.idempotency_key == idempotency_key:
            return _purchase_responses(session, [existing_by_no])[0]
        raise DuplicatePurchaseReceiptError("Purchase receipt number already exists.")
    try:
        receipt = PurchaseReceipt(
            receipt_no=receipt_no,
            supplier_name=payload.supplier_name,
            operator_id=current_operator.id,
            idempotency_key=idempotency_key,
            idempotency_fingerprint=fingerprint if idempotency_key else None,
            total_amount=sum(item.unit_price * item.quantity_min_unit for item in payload.items),
        )
        session.add(receipt)
        session.flush()
        for item in sorted(payload.items, key=lambda value: str(value.drug_id)):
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
            batch.available_quantity_min += item.quantity_min_unit
            session.add(PurchaseReceiptItem(receipt_id=receipt.id, drug_id=item.drug_id, batch_id=batch.id, quantity_min_unit=item.quantity_min_unit, unit_price=item.unit_price))
            session.add(InventoryTransaction(batch_id=batch.id, transaction_type="PURCHASE", quantity_delta_min_unit=item.quantity_min_unit, source_type="PURCHASE_RECEIPT", source_id=receipt.id, operator_id=current_operator.id))
        event = record_event(session, event_type="purchase.received", aggregate_type="purchase_receipt", aggregate_id=receipt.id, operator_id=current_operator.id, payload={"receipt_no": receipt.receipt_no, "total_amount": str(receipt.total_amount)}, dedupe_key=f"purchase.received:{receipt.id}")
        notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "purchase_receipt", "aggregate_id": str(receipt.id)})
        session.commit()
    except IntegrityError as error:
        session.rollback()
        message = str(error.orig).lower()
        if "purchase_receipts_receipt_no" in message or "receipt_no" in message:
            raise DuplicatePurchaseReceiptError("Purchase receipt number already exists.") from error
        if "idempotency" in message:
            existing = session.scalar(select(PurchaseReceipt).where(PurchaseReceipt.idempotency_key == idempotency_key)) if idempotency_key else None
            if existing is not None and existing.idempotency_fingerprint == fingerprint:
                return _purchase_responses(session, [existing])[0]
            raise InvalidRequestError("Idempotency-Key was already used with different purchase data.") from error
        raise InvalidRequestError("Purchase batch identity already exists or purchase data violates a database constraint.") from error
    except Exception:
        session.rollback()
        raise
    return _purchase_responses(session, [receipt])[0]


@router.post("/{receipt_id}/attachments", status_code=status.HTTP_201_CREATED)
async def upload_purchase_attachment(
    receipt_id: UUID,
    file: UploadFile = File(...),
    session: Session = Depends(get_database_session),
    _operator=Depends(require_permission(PERM_PURCHASE_RECEIVE)),
) -> dict:
    receipt = session.get(PurchaseReceipt, receipt_id)
    if receipt is None:
        raise ResourceNotFoundError("Purchase receipt does not exist.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_ATTACHMENT_EXTENSIONS:
        raise InvalidRequestError("Only PDF and image attachments are supported.")
    content = await file.read(MAX_ATTACHMENT_BYTES + 1)
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise InvalidRequestError("Purchase attachments must be 20 MB or smaller.")
    directory = PURCHASE_ATTACHMENT_DIRECTORY / str(receipt_id)
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid7().hex}{suffix}"
    target = directory / filename
    target.write_bytes(content)
    item = {
        "name": file.filename or filename,
        "url": f"/purchase-attachments/{receipt_id}/{filename}",
        "size": len(content),
        "content_type": file.content_type,
    }
    receipt.attachments = [*receipt.attachments, item]
    session.commit()
    return item


@router.post("/{receipt_id}/returns", response_model=SupplierReturnResponse, status_code=status.HTTP_201_CREATED)
def return_to_supplier(
    receipt_id: UUID,
    payload: SupplierReturnRequest,
    session: Session = Depends(get_database_session),
    current_operator=Depends(require_permission(PERM_PURCHASE_RETURN)),
) -> SupplierReturn:
    receipt = session.scalar(select(PurchaseReceipt).where(PurchaseReceipt.id == receipt_id).with_for_update())
    if receipt is None:
        raise ResourceNotFoundError("Purchase receipt does not exist.")
    receipt_items = {
        item.id: item
        for item in session.scalars(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == receipt_id).order_by(PurchaseReceiptItem.id).with_for_update()).all()
    }
    if not receipt_items:
        raise InvalidRequestError("Purchase receipt has no items.")
    requested_items = sorted(payload.items, key=lambda value: str(value.receipt_item_id))
    requested_ids = [item.receipt_item_id for item in requested_items]
    if len(requested_ids) != len(set(requested_ids)):
        raise InvalidRequestError("Each purchase receipt item can appear only once per return order.")
    requested_receipt_items = [receipt_items[item.receipt_item_id] for item in requested_items if item.receipt_item_id in receipt_items]
    batch_ids = sorted({item.batch_id for item in requested_receipt_items}, key=str)
    locked_batches = {
        batch.id: batch
        for batch in session.scalars(
            select(InventoryBatch).where(InventoryBatch.id.in_(batch_ids)).order_by(InventoryBatch.id).with_for_update()
        ).all()
    } if batch_ids else {}
    return_no = payload.return_no or f"RT-{uuid7().hex[:16].upper()}"
    total = Decimal("0")
    return_order = SupplierReturn(return_no=return_no, receipt_id=receipt_id, operator_id=current_operator.id, amount=Decimal("0"), reason=payload.reason)
    session.add(return_order)
    session.flush()
    for item in requested_items:
        receipt_item = receipt_items.get(item.receipt_item_id)
        if receipt_item is None:
            raise ResourceNotFoundError("Purchase receipt item does not exist.")
        returned = session.scalar(
            select(func.coalesce(func.sum(SupplierReturnItem.quantity_min_unit), 0))
            .join(SupplierReturn, SupplierReturn.id == SupplierReturnItem.return_id)
            .where(
                SupplierReturnItem.receipt_item_id == receipt_item.id,
                SupplierReturn.status == "COMPLETED",
            )
        ) or 0
        remaining_returnable = receipt_item.quantity_min_unit - returned
        if item.quantity_to_return > remaining_returnable:
            raise InvalidRequestError(
                f"Supplier return quantity exceeds the remaining returnable quantity ({remaining_returnable})."
            )
        batch = locked_batches.get(receipt_item.batch_id)
        if batch is None or batch.available_quantity_min - batch.reserved_quantity_min < item.quantity_to_return:
            raise InvalidRequestError("Supplier return quantity exceeds sellable stock.")
        batch.available_quantity_min -= item.quantity_to_return
        total += receipt_item.unit_price * item.quantity_to_return
        session.add(SupplierReturnItem(return_id=return_order.id, receipt_item_id=receipt_item.id, drug_id=receipt_item.drug_id, batch_id=receipt_item.batch_id, quantity_min_unit=item.quantity_to_return, unit_price=receipt_item.unit_price))
        session.add(InventoryTransaction(batch_id=batch.id, transaction_type="SUPPLIER_RETURN", quantity_delta_min_unit=-item.quantity_to_return, source_type="SUPPLIER_RETURN", source_id=return_order.id, operator_id=current_operator.id, reason=payload.reason))
    return_order.amount = -total
    event = record_event(session, event_type="supplier_return.created", aggregate_type="supplier_return", aggregate_id=return_order.id, operator_id=current_operator.id, payload={"receipt_id": str(receipt_id), "amount": str(return_order.amount)}, dedupe_key=f"supplier_return.created:{return_order.id}")
    notify_event(session, event, {"event_type": event.event_type, "aggregate_type": "supplier_return", "aggregate_id": str(return_order.id)})
    session.commit()
    session.refresh(return_order)
    return _supplier_return_response(session, return_order)


@router.get("/{receipt_id}/returns", response_model=list[SupplierReturnResponse])
def list_supplier_returns(
    receipt_id: UUID,
    session: Session = Depends(get_database_session),
    _user=Depends(require_permission(PERM_PURCHASE_READ)),
) -> list[SupplierReturnResponse]:
    if session.get(PurchaseReceipt, receipt_id) is None:
        raise ResourceNotFoundError("Purchase receipt does not exist.")
    rows = session.scalars(
        select(SupplierReturn)
        .where(SupplierReturn.receipt_id == receipt_id)
        .order_by(SupplierReturn.created_at.desc(), SupplierReturn.id.desc())
    ).all()
    return [_supplier_return_response(session, row) for row in rows]
