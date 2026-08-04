# Nekolinic Backend

The source tree follows `api -> application -> domain <- infrastructure`. ORM mappings are isolated in `app/infrastructure/database/models.py`; domain code must not import ORM models.

## Schema

`Drug` is the sellable SKU and includes its manufacturer. Inventory balances and prescription quantities always use the minimum unit. The package conversion is `package_size`.

The first-release prescription lifecycle is `DRAFT -> CONFIRMED -> PAID -> DISPENSED`, with cancellation allowed only before payment. Refunds and reverse inventory are intentionally deferred until their payment integration is defined.

Create the schema and apply PostgreSQL triggers:

```powershell
psql $env:DATABASE_URL -f migrations/0001_initial_schema.sql
psql $env:DATABASE_URL -f migrations/0001_postgresql_extensions.sql
psql $env:DATABASE_URL -f migrations/0002_phase0_idempotency.sql
```

Before an audited operation, the application service must execute `SET LOCAL application.current_operator_id = '...'` and `SET LOCAL application.request_id = '...'` in its transaction.

## Dispensing API

`POST /api/v1/prescriptions/{prescription_id}/dispense` executes the entire dispensing operation in one database transaction. It locks the prescription, accepts only `PAID -> DISPENSED`, locks non-expired inventory batches in FEFO order, deducts minimum-unit balances, and appends immutable inventory transactions. `Idempotency-Key` is required and replays a completed request for the same prescription/operator.

Until authentication is implemented, callers must supply a positive `X-Operator-Id` header. An optional `X-Request-Id` header should contain a UUID and is stored in audit context. Every response includes the generated or supplied request ID and business errors use the `{error: {code, message, details, request_id}}` shape.