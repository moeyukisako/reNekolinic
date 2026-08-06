from typing import Any


class DomainError(Exception):
    """Base error for a business rule violation with a stable API code."""

    code = "DOMAIN_ERROR"
    http_status = 409

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class OutOfStockError(DomainError):
    code = "INVENTORY_INSUFFICIENT"

    """Raised when FEFO allocation cannot satisfy a dispense request."""


class InvalidStateTransitionError(DomainError):
    code = "PRESCRIPTION_INVALID_STATE"

    """Raised when a prescription is moved through an illegal lifecycle step."""


class PrescriptionNotFoundError(DomainError):
    code = "PRESCRIPTION_NOT_FOUND"
    http_status = 404

    """Raised when an operation targets a missing prescription."""


class PatientNotFoundError(DomainError):
    code = "PATIENT_NOT_FOUND"
    http_status = 404


class InvalidDispenseQuantityError(DomainError):
    code = "DISPENSE_QUANTITY_INVALID"
    http_status = 422

    """Raised when a dispense request contains a non-positive quantity."""


class EmptyPrescriptionError(DomainError):
    code = "PRESCRIPTION_EMPTY"
    http_status = 422
    """Raised when a prescription has no lines to dispense."""


class IdempotencyConflictError(DomainError):
    """Raised when an idempotency key is reused with a different request."""

    code = "IDEMPOTENCY_CONFLICT"


class AuthenticationRequiredError(DomainError):
    code = "AUTHENTICATION_REQUIRED"
    http_status = 401


class PermissionDeniedError(DomainError):
    code = "PERMISSION_DENIED"
    http_status = 403


class OperatorNotFoundError(DomainError):
    code = "OPERATOR_NOT_FOUND"
    http_status = 401


class InvalidRequestError(DomainError):
    code = "INVALID_REQUEST"
    http_status = 422


class DuplicateResourceError(DomainError):
    code = "RESOURCE_ALREADY_EXISTS"
    http_status = 409


class DuplicateUsernameError(DuplicateResourceError):
    code = "USERNAME_ALREADY_EXISTS"


class DuplicateDrugSkuError(DuplicateResourceError):
    code = "DRUG_SKU_ALREADY_EXISTS"


class DuplicatePaymentOrderError(DuplicateResourceError):
    code = "PAYMENT_ORDER_ALREADY_EXISTS"


class DuplicatePurchaseReceiptError(DuplicateResourceError):
    code = "PURCHASE_RECEIPT_ALREADY_EXISTS"


class ResourceNotFoundError(DomainError):
    code = "RESOURCE_NOT_FOUND"
    http_status = 404


class WorkflowTaskConflictError(DomainError):
    code = "WORKFLOW_TASK_CONFLICT"
    http_status = 409


class ConfigurationError(DomainError):
    code = "SERVICE_CONFIGURATION_ERROR"
    http_status = 503
