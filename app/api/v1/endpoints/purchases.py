from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_database_session, require_nurse_or_admin
from app.api.schemas.purchase_schemas import PurchaseReceiptRequest
from app.domain.exceptions import InvalidRequestError
from app.infrastructure.database.models import InventoryBatch, InventoryTransaction, PurchaseReceipt, PurchaseReceiptItem

router = APIRouter(prefix="/purchase-receipts", tags=["purchases"])


@router.get("/{receipt_id}")
def get_purchase_receipt(receipt_id: UUID, session: Session = Depends(get_database_session), user=Depends(get_current_user)) -> dict:
    receipt = session.get(PurchaseReceipt, receipt_id)
    if receipt is None:
        raise InvalidRequestError("Purchase receipt does not exist.")
    items = list(session.scalars(select(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id == receipt_id)).all())
    return {"receipt_id": receipt.id, "receipt_no": receipt.receipt_no, "supplier_name": receipt.supplier_name, "status": receipt.status, "items": [{"id": item.id, "drug_id": item.drug_id, "batch_id": item.batch_id, "quantity_min_unit": item.quantity_min_unit, "unit_price": item.unit_price} for item in items]}


@router.post("", status_code=status.HTTP_201_CREATED)
def receive_purchase(payload: PurchaseReceiptRequest, session: Session = Depends(get_database_session), operator=Depends(require_nurse_or_admin)) -> dict[str, UUID | str]:
    session.execute(text("SELECT set_config('application.current_operator_id', :operator_id, true)"), {"operator_id": str(operator.id)})
    receipt = PurchaseReceipt(receipt_no=payload.receipt_no, supplier_name=payload.supplier_name, operator_id=operator.id)
    session.add(receipt)
    session.flush()
    for item in payload.items:
        batch = session.scalar(select(InventoryBatch).where(InventoryBatch.id == item.batch_id, InventoryBatch.drug_id == item.drug_id).with_for_update())
        if batch is None:
            raise InvalidRequestError("Purchase item batch does not exist or does not match the drug.")
        batch.available_quantity_min += item.quantity_min_unit
        batch.purchase_price = item.unit_price
        session.add(PurchaseReceiptItem(receipt_id=receipt.id, drug_id=item.drug_id, batch_id=item.batch_id, quantity_min_unit=item.quantity_min_unit, unit_price=item.unit_price))
        session.add(InventoryTransaction(batch_id=item.batch_id, transaction_type="PURCHASE", quantity_delta_min=item.quantity_min_unit, source_type="PURCHASE_RECEIPT", source_id=receipt.id, operator_id=operator.id))
    session.commit()
    return {"receipt_id": receipt.id, "receipt_no": receipt.receipt_no}