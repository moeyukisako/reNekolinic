# Nekolinic Backend

The source tree follows `api -> application -> domain <- infrastructure`. ORM mappings are isolated in `app/infrastructure/database/models.py`; domain code must not import ORM models.

## Schema

Before starting Uvicorn, create a local `.env` from `.env.example` and set at least
`DATABASE_URL` and a private `JWT_SECRET` (do not commit `.env`). The API dependencies
are initialized on the first database-backed request, so a missing `.env` will surface
as a server configuration error rather than a patient validation error.

`Drug` is the sellable SKU and includes its manufacturer. Inventory balances and prescription quantities always use the minimum unit. The package conversion is `package_size`.

The first-release prescription lifecycle is `DRAFT -> CONFIRMED -> PAID -> DISPENSED`, with cancellation allowed only before payment. Refunds and reverse inventory are intentionally deferred until their payment integration is defined.

Create the schema and apply PostgreSQL triggers:

```powershell
python -m alembic upgrade head
```

Before an audited operation, the application service must execute `SET LOCAL application.current_operator_id = '...'` and `SET LOCAL application.request_id = '...'` in its transaction.

## Dispensing API

`POST /api/v1/prescriptions/{prescription_id}/dispense` executes the entire dispensing operation in one database transaction. It locks the prescription, accepts only `PAID -> DISPENSED`, locks non-expired inventory batches in FEFO order, deducts minimum-unit balances, and appends immutable inventory transactions. `Idempotency-Key` is required and replays a completed request for the same prescription/operator.

Authentication is implemented with `POST /api/v1/auth/login`, bcrypt password hashes,
four-hour Bearer access tokens and refresh-token rotation through
`POST /api/v1/auth/refresh`. Patient endpoints require `Authorization: Bearer <access_token>`.
The dispensing compatibility path still accepts a UUID `X-Operator-Id` header until the
operator dependency is migrated fully to Bearer authorization. An optional `X-Request-Id`
header should contain a UUID and is stored in audit context. Every response includes the
generated or supplied request ID and business errors use the
`{error: {code, message, details, request_id}}` shape.

Create a patient after authentication:

```powershell
$body = @{name="Test Patient"; gender="UNKNOWN"; metadata=@{}} | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8765/api/v1/patients `
  -Method Post -Headers @{Authorization="Bearer $accessToken"} `
  -ContentType "application/json" -Body $body
```