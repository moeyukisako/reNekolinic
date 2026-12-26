# Backend Guideline

## Structure

- `app/api/` contains FastAPI dependencies, schemas, and versioned endpoint modules.
- `app/domain/` contains permission points and business rules; `app/domain/access.py` is the RBAC catalog.
- `app/application/` contains transaction-level services and workflow orchestration.
- `app/infrastructure/database/` contains SQLAlchemy models, sessions, and repositories.
- `scripts/` contains one-off data/bootstrap utilities. `scripts/import_icd10.py` is the authoritative ICD-10 import path.
- `logs/` is created at runtime and stores ignored UTF-8 JSONL files named `NekolinicLogs-YYYY-MM-DD.log`; INFO/WARNING/ERROR/CRITICAL records share the dated file and are retained until manually removed. The settings page uses the administrator-only file listing/download API rather than exposing a log table.

## Contracts

- FastAPI endpoints are the authorization boundary. Every exposed operation declares one permission from `access.py`; the permission constant's comment documents the API application domain and must be updated with any route-level permission change.
- Medical-record diagnoses reference `icd_codes.code`; disease names are resolved server-side and snapshots are immutable after a linked prescription leaves `DRAFT`.
- Prescription and retail mutations use one API-owned transaction boundary. FEFO reservation and inventory updates happen inside the same transaction as the state transition.
- Retail orders use `order_type=RETAIL`, `RET-` identifiers, no patient/medical-record binding, and the same payment, FEFO dispensing, refund, audit, and workflow services as prescriptions. RX-controlled drugs are rejected for retail orders.
- Patient and supplier returns are bounded by the remaining returnable quantity. Patient returns require an item-level `RESTOCK` or `DISPOSE` decision; supplier returns remain linked to the purchase receipt.
- Audit triggers redact password, phone, and ID-card fields. Business-level `workflow_events` are operation headers; `audit_logs` are expandable row details.
- Database timestamps use server defaults and SQLAlchemy `onupdate`; endpoints should not assign `updated_at` manually.

## Database Lifecycle

The current pre-release database uses the following migration chain:

- `0001_initial_baseline.py` creates the complete development schema, indexes, extensions, and audit triggers.
- `0002_retail_returns.py` is a compatibility change for existing development databases, allowing anonymous retail return documents by making `patient_returns.patient_id` nullable.

- Revisions 0003–0006 add prescription groups, injection roles, printing and patient age.
- 0007_return_review adds rejection reasons, pending medication returns and missing drug initials. Review posts stock only on approval. Legacy returns already posted on application must not post twice.

A paid order with expired reservations cannot be dispensed. Reallocate through POST /api/v1/prescriptions/{prescription_id}/reallocate, then recheck the new batches before dispensing. Failure must roll back all reservation changes.

New and existing development databases should be upgraded with:

```cmd
alembic upgrade head
```

`alembic upgrade head` applies outstanding revisions in order. After the first production release, do not rewrite or delete an applied revision. Start a new Alembic revision for each deployed schema change. `0002` is intentionally not folded back into `0001` because an already-upgraded development database must remain upgradeable.

## Operational Log API

System diagnostics are written as one JSONL file per local calendar day. The administrator-only endpoints are:

```http
GET /api/v1/system/logs/files
GET /api/v1/system/logs/files/{filename}
```

The first endpoint returns file name, date, byte size, and modification time. The second downloads a UTF-8 log file. There is no automatic retention job yet; remove old files through an operational process when a retention policy is introduced. Audit history is separate, remains in PostgreSQL, and is retained for one year.

## Verification Scope

The PostgreSQL workflow test intentionally leaves its created records available for manual inspection. It covers authentication and token rotation, patient/medical-record creation, prescription and retail flows, FEFO inventory changes, payment confirmation, returns, audit Header–Detail records, workflow tasks, and dated log-file listing/download. Keep API transaction boundaries in the endpoint/service layer and add a regression test whenever a state transition or inventory rule changes.

## Verification

```cmd
python -m pytest -q -m "not postgres"
python -m pytest -q -s tests/test_postgres_workflow.py
```
