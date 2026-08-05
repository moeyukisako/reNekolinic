import pytest

from app.api.schemas.payment_schemas import PaymentCreateRequest, PrescriptionCancellationRequest
from pydantic import ValidationError

from app.api.schemas.purchase_schemas import PurchaseReceiptRequest
from app.domain.exceptions import InvalidStateTransitionError
from app.domain.prescriptions import assert_cancellation_reason


def test_cancellation_requires_a_reason():
    try:
        assert_cancellation_reason("   ")
    except InvalidStateTransitionError:
        pass
    else:
        raise AssertionError("blank cancellation reason must be rejected")


def test_phase2_schemas_validate_payment_and_purchase_inputs():
    payment = PaymentCreateRequest(order_no="PAY-1", amount="12.50", channel="cash")
    with pytest.raises(ValidationError):
        PurchaseReceiptRequest(receipt_no="REC-1", supplier_name="Supplier", items=[])
    cancellation = PrescriptionCancellationRequest(reason="duplicate prescription")
    assert str(payment.amount) == "12.50"
    assert cancellation.reason.startswith("duplicate")