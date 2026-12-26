from enum import StrEnum


class Role(StrEnum):
    DOC = "doc"
    NURSE = "nurse"
    ADMIN = "admin"


# Permission points are the stable authorization contract used by API dependencies.
PERM_PRESCRIPTION_CREATE = "prescription:create"  # Create prescription
PERM_PRESCRIPTION_CANCEL = "prescription:cancel"  # Cancel prescription
PERM_DRUG_DISPENSE = "drug:dispense"  # Dispense paid orders and reallocate expired reservations.
PERM_PAYMENT_READ = "payment:read"  # Read payment details
PERM_PAYMENT_CREATE = "payment:create"  # Create/confirm payments and confirm/reject refunds
PERM_PURCHASE_READ = "purchase:read"  # Read purchase details
PERM_PURCHASE_RECEIVE = "purchase:receive"  # Receive stock
PERM_PURCHASE_RETURN = "purchase:return"  # Return stock to supplier
PERM_SYSTEM_CONFIG = "system:config"  # Manage system configuration
PERM_PATIENT_READ = "patient:read"
PERM_PATIENT_CREATE = "patient:create"
PERM_PATIENT_UPDATE = "patient:update"
PERM_PATIENT_MERGE = "patient:merge"
PERM_MEDICAL_RECORD_READ = "medical_record:read"
PERM_MEDICAL_RECORD_CREATE = "medical_record:create"
PERM_MEDICAL_RECORD_UPDATE = "medical_record:update"  # Edit unlocked medical records and add addenda
PERM_PRESCRIPTION_READ = "prescription:read"  # GET /prescriptions and /prescriptions/{id}; full prescription scope
PERM_INVENTORY_READ = "inventory:read"
PERM_DRUG_PRICE_UPDATE = "drug:price_update"
PERM_PRESCRIPTION_RETURN = "prescription:return"  # Process patient medication returns/refunds
PERM_INVENTORY_ADJUSTMENT_READ = "inventory:adjustment_read"  # Read inventory adjustment history
PERM_INVENTORY_ADJUSTMENT_CREATE = "inventory:adjustment_create"  # Create inventory adjustments
PERM_INVENTORY_ADJUSTMENT_REVERSE = "inventory:adjustment_reverse"  # Reverse an inventory adjustment
PERM_AUDIT_READ = "audit:read"  # Read immutable audit history
PERM_USER_MANAGE = "user:manage"  # Create, activate, and authorize users
PERM_WORKFLOW_READ = "workflow:read"  # GET /workflow/tasks, /workflow/tasks/{id}, /workflow/stream; full task scope
PERM_WORKFLOW_CLAIM = "workflow:claim"  # POST /workflow/tasks/{id}/claim
PERM_WORKFLOW_RESOLVE = "workflow:resolve"  # POST /workflow/tasks/{id}/resolve and /cancel
PERM_RETAIL_ORDER_READ = "retail_order:read"  # Read retail orders and details.
PERM_RETAIL_ORDER_CREATE = "retail_order:create"  # Create OTC retail orders.
PERM_ICD_READ = "icd:read"  # Search authoritative ICD-10 catalogue.
PERM_LOG_READ = "log:read"  # List and download dated application log files from administrator settings.


ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    # Patient/record/read mappings preserve the pre-RBAC authenticated behavior.
    # Narrow these role grants here without changing endpoint declarations.
    Role.DOC: frozenset(
        {
            PERM_PRESCRIPTION_CREATE,
            PERM_PRESCRIPTION_READ,
            PERM_PAYMENT_READ,
            PERM_PURCHASE_READ,
            PERM_PATIENT_READ,
            PERM_PATIENT_CREATE,
            PERM_PATIENT_UPDATE,
            PERM_PATIENT_MERGE,
            PERM_MEDICAL_RECORD_READ,
            PERM_MEDICAL_RECORD_CREATE,
            PERM_MEDICAL_RECORD_UPDATE,
            PERM_INVENTORY_READ,
            PERM_INVENTORY_ADJUSTMENT_READ,
            PERM_WORKFLOW_READ,
            PERM_WORKFLOW_CLAIM,
            PERM_WORKFLOW_RESOLVE,
            PERM_RETAIL_ORDER_READ,
            PERM_RETAIL_ORDER_CREATE,
            PERM_ICD_READ,
        }
    ),
    Role.NURSE: frozenset(
        {
            PERM_PRESCRIPTION_CANCEL,
            PERM_PRESCRIPTION_READ,
            PERM_DRUG_DISPENSE,
            PERM_PAYMENT_CREATE,
            PERM_PURCHASE_RECEIVE,
            PERM_PURCHASE_RETURN,
            PERM_PATIENT_READ,
            PERM_PATIENT_CREATE,
            PERM_PATIENT_UPDATE,
            PERM_PATIENT_MERGE,
            PERM_MEDICAL_RECORD_READ,
            PERM_MEDICAL_RECORD_CREATE,
            PERM_MEDICAL_RECORD_UPDATE,
            PERM_INVENTORY_READ,
            PERM_PRESCRIPTION_RETURN,
            PERM_INVENTORY_ADJUSTMENT_READ,
            PERM_INVENTORY_ADJUSTMENT_CREATE,
            PERM_INVENTORY_ADJUSTMENT_REVERSE,
            PERM_WORKFLOW_READ,
            PERM_WORKFLOW_CLAIM,
            PERM_WORKFLOW_RESOLVE,
            PERM_RETAIL_ORDER_READ,
            PERM_RETAIL_ORDER_CREATE,
            PERM_ICD_READ,
        }
    ),
    Role.ADMIN: frozenset(
        {
            PERM_PRESCRIPTION_CREATE,
            PERM_PRESCRIPTION_CANCEL,
            PERM_DRUG_DISPENSE,
            PERM_PAYMENT_READ,
            PERM_PAYMENT_CREATE,
            PERM_PURCHASE_READ,
            PERM_PURCHASE_RECEIVE,
            PERM_PURCHASE_RETURN,
            PERM_SYSTEM_CONFIG,
            PERM_PATIENT_READ,
            PERM_PATIENT_CREATE,
            PERM_PATIENT_UPDATE,
            PERM_PATIENT_MERGE,
            PERM_MEDICAL_RECORD_READ,
            PERM_MEDICAL_RECORD_CREATE,
            PERM_MEDICAL_RECORD_UPDATE,
            PERM_PRESCRIPTION_READ,
            PERM_INVENTORY_READ,
            PERM_DRUG_PRICE_UPDATE,
            PERM_PRESCRIPTION_RETURN,
            PERM_INVENTORY_ADJUSTMENT_READ,
            PERM_INVENTORY_ADJUSTMENT_CREATE,
            PERM_INVENTORY_ADJUSTMENT_REVERSE,
            PERM_AUDIT_READ,
            PERM_USER_MANAGE,
            PERM_WORKFLOW_READ,
            PERM_WORKFLOW_CLAIM,
            PERM_WORKFLOW_RESOLVE,
            PERM_RETAIL_ORDER_READ,
            PERM_RETAIL_ORDER_CREATE,
            PERM_ICD_READ,
            PERM_LOG_READ,
        }
    ),
}


PERMISSION_DESCRIPTIONS: dict[str, str] = {
    PERM_PRESCRIPTION_CREATE: "Create and edit prescriptions.",
    PERM_PRESCRIPTION_CANCEL: "Cancel draft and confirmed prescriptions.",
    PERM_DRUG_DISPENSE: "Dispense paid orders or replace expired batch reservations.",
    PERM_PAYMENT_READ: "Read prescription payment details.",
    PERM_PAYMENT_CREATE: "Create and confirm payments, and confirm or reject pending refunds.",
    PERM_PURCHASE_READ: "Read purchase receipt details.",
    PERM_PURCHASE_RECEIVE: "Receive purchase stock.",
    PERM_PURCHASE_RETURN: "Return received stock to a supplier.",
    PERM_SYSTEM_CONFIG: "Manage users, drug classifications, and system configuration.",
    PERM_PATIENT_READ: "Read active patient records.",
    PERM_PATIENT_CREATE: "Create patient records.",
    PERM_PATIENT_UPDATE: "Update active patient records.",
    PERM_PATIENT_MERGE: "Merge duplicate patient records.",
    PERM_MEDICAL_RECORD_READ: "Read medical records for active patients.",
    PERM_MEDICAL_RECORD_CREATE: "Create medical records for active patients.",
    PERM_MEDICAL_RECORD_UPDATE: "Edit unlocked medical records and append addenda.",
    PERM_PRESCRIPTION_READ: "Read all prescription records and details.",
    PERM_INVENTORY_READ: "Read drugs, batches, inventory balances, and transactions.",
    PERM_DRUG_PRICE_UPDATE: "Update one drug's retail price across all batches.",
    PERM_PRESCRIPTION_RETURN: "Process patient medication returns and refunds.",
    PERM_INVENTORY_ADJUSTMENT_READ: "Read all inventory adjustment history.",
    PERM_INVENTORY_ADJUSTMENT_CREATE: "Create inventory adjustments with a recorded reason.",
    PERM_INVENTORY_ADJUSTMENT_REVERSE: "Reverse an inventory adjustment with a reason.",
    PERM_AUDIT_READ: "Read and filter immutable audit history.",
    PERM_USER_MANAGE: "Create users and manage their status and permissions.",
    PERM_WORKFLOW_READ: "Read all current workflow tasks and subscribe to task updates.",
    PERM_WORKFLOW_CLAIM: "Atomically claim an open workflow task for the current operator.",
    PERM_WORKFLOW_RESOLVE: "Resolve or cancel a workflow task after its business action is complete.",
    PERM_RETAIL_ORDER_READ: "Read OTC retail orders.",
    PERM_RETAIL_ORDER_CREATE: "Create OTC retail orders without a medical record.",
    PERM_ICD_READ: "Search the authoritative ICD-10 catalogue.",
    PERM_LOG_READ: "List and download dated Nekolinic application log files.",
}


ALL_PERMISSIONS = frozenset(PERMISSION_DESCRIPTIONS)

# These permissions protect administrative control planes. They are never
# granted through a non-admin user's mutable override.
ADMIN_ONLY_PERMISSIONS = frozenset(
    {PERM_SYSTEM_CONFIG, PERM_AUDIT_READ, PERM_USER_MANAGE, PERM_LOG_READ}
)
ASSIGNABLE_PERMISSIONS = ALL_PERMISSIONS - ADMIN_ONLY_PERMISSIONS


def effective_permissions(
    role: str | Role,
    permission_overrides: list[str] | None = None,
) -> frozenset[str]:
    try:
        normalized_role = Role(role)
    except (ValueError, KeyError):
        return frozenset()

    if normalized_role is Role.ADMIN:
        return ROLE_PERMISSIONS[Role.ADMIN]
    if permission_overrides is None:
        return ROLE_PERMISSIONS[normalized_role]
    return frozenset(permission_overrides) & ASSIGNABLE_PERMISSIONS


def has_permission(
    role: str | Role,
    permission: str,
    permission_overrides: list[str] | None = None,
) -> bool:
    return permission in effective_permissions(role, permission_overrides)


DISPENSE_ROLES = frozenset({Role.NURSE.value, Role.ADMIN.value})
