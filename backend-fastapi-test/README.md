# Sinday Store FastAPI test backend

This isolated test backend connects only to the `sinday_store_pos_test`
database. It provides health checks, JWT authentication and refresh, Admin
product management and protected product images, Staff inventory, and
Admin/Staff checkout endpoints.

## Install

Use Python 3.11 or newer. The development/test dependency `httpx2` requires
Python 3.11+.

1. Open PowerShell in `backend-fastapi-test` and create a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

   This installs production dependencies only. For development and tests,
   install the development set instead; it includes the production
   dependencies:

   ```powershell
   python -m pip install -r requirements-dev.txt
   ```

2. Make a private configuration file outside the Apache document root:

   ```powershell
   New-Item -ItemType Directory -Force C:\xampp\private
   Copy-Item .env.example C:\xampp\private\sinday-fastapi-test.env
   ```

3. Configure `C:\xampp\private\sinday-fastapi-test.env` with the isolated test
   database settings, the dedicated `sinday_fastapi_test` account, and a
   unique JWT signing key of at least 32 bytes. Generate the JWT key locally
   and keep the real value only in this private file. The application refuses
   to start unless database and JWT settings pass validation. Do not reuse
   production database credentials or signing keys.

## Run

From `backend-fastapi-test`, start the isolated test server:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --reload --env-file C:\xampp\private\sinday-fastapi-test.env --app-dir "C:\xampp\htdocs\POS SYSTEM\backend-fastapi-test"
```

The isolated test server listens on `http://127.0.0.1:8010`.

## Test

Run the complete automated suite from this directory with the workspace-local
temporary directory:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp .pytest-tmp
```

The tests use isolated fixtures and the test-only configuration; do not point
them at the production PHP database.

In a second PowerShell window:

```powershell
curl.exe http://127.0.0.1:8010/api/health
curl.exe http://127.0.0.1:8010/api/health/database
```

The first request checks that FastAPI is running. The second runs only
`SELECT 1` against the configured database. It returns HTTP 200 when the
connection works, or HTTP 503 with a generic error if it cannot connect.

FastAPI's interactive endpoint page is available at
`http://127.0.0.1:8010/docs`.

## Authentication model

Active Admin and Staff API routes use Bearer JWTs and check the account's
current role and active status in the isolated test database. The PHP session
bridge module is retained in the codebase but no active API route depends on
it, so its optional configuration is not required for this JWT deployment.

### Read-only identity endpoints

The API exposes two read-only endpoints protected by role-specific Bearer
dependencies:

- `GET /api/admin/me` uses `require_admin`.
- `GET /api/staff/me` uses `require_staff`.

Successful responses contain only fields available for that authenticated
account:

```json
{
  "user_id": 17,
  "full_name": "Test Admin",
  "username": "test-admin",
  "role": "admin"
}
```

`full_name` and `username` are omitted if unavailable. Passwords, cookies,
refresh tokens, and other account data are not returned. Missing or invalid
Bearer tokens return HTTP 401; wrong-role or inactive accounts return HTTP
403; authentication database outages return a generic HTTP 503. PHP role
session cookies alone cannot authenticate these endpoints. These endpoints
perform no writes.

## ITE 315 Bearer authentication

The API issues short-lived JWT access tokens at `POST /api/auth/token`. Submit
`application/x-www-form-urlencoded` fields `username` and `password`; the
`username` field accepts either the account email or username. The login checks
the existing PHP-generated password hash, and inactive accounts are rejected
with the same generic response used for invalid credentials.

The token response contains `access_token`, `token_type` (`bearer`), and
`expires_in`. Login also sets a role-specific HttpOnly, Secure, SameSite=Strict
refresh cookie. Access tokens remain short-lived (15 minutes by default); the
refresh-session lifetime is controlled by `JWT_REFRESH_TOKEN_DAYS` (14 days by
default, with a validated range of 1–90 days). Refresh token values are random,
rotated after each successful refresh, and stored only as SHA-256 hashes in the
test database.

Admin clients refresh through `POST /api/auth/admin/refresh` and Staff clients
through `POST /api/auth/staff/refresh`. Each endpoint requires the matching
role-specific cookie and the existing same-origin CSRF check. Logout through
`POST /api/auth/admin/logout` or `POST /api/auth/staff/logout` revokes that
refresh session and clears its cookie. Refresh and logout cookies use separate
names and paths for Admin and Staff.

Send access tokens as `Authorization: Bearer <access-token>` when calling:

- `GET /api/admin/products`, `POST /api/admin/products`,
  `PUT /api/admin/products/{product_id}`, `DELETE
  /api/admin/products/{product_id}`, and `POST
  /api/admin/products/{product_id}/restore` (Admin only).
- `GET /api/admin/products/{product_id}/image` (Admin only; served only for
  stored product images under the backend uploads directory).
- `GET /api/staff/inventory` (Staff only).
- `POST /api/staff/checkout` and `POST /api/admin/checkout` (matching role
  only; receipt responses omit costs and profit fields).

JWT verification uses a fixed HS256 algorithm and validates signature,
expiration, issuer, and audience. Protected endpoints recheck the user's
current role and active status in the test database, so deactivated accounts
and role changes invalidate existing tokens. The API rejects requests that
combine a Bearer token with either PHP role-session cookie. `/api/admin/me`
and `/api/staff/me` use the Admin and Staff Bearer dependencies respectively.

The real `JWT_SECRET_KEY` must be set in
`C:\xampp\private\sinday-fastapi-test.env`; `.env.example` contains only a
placeholder. Never place the real key in source control, frontend code, logs,
or API responses. CORS allows the `Authorization` header only for the
configured frontend origin. Access tokens remain in session storage, not
persistent browser storage. Admin and Staff use separate session-storage keys.
Protected Bearer requests omit ambient cookies; login, refresh, and logout
include credentials so the browser can manage the role-specific HttpOnly
refresh cookie.

The product endpoints and refresh-session table use the isolated test
database. Login persists a hashed refresh session; successful refresh rotates
it, and logout revokes it. Product creation continues to require the database
permissions already provisioned for the test account; this implementation
does not change grants.

The Docker Compose API port is bound to loopback at `http://127.0.0.1:8012`.
The current Admin and Staff browser clients use `http://localhost:8012`, with
`http://localhost` as the configured CORS and CSRF frontend origin. The direct
Uvicorn command above uses port 8010 and is a separate local run option.
Compose mounts only `backend-fastapi-test/uploads` into the test API. Keep
test product images there; do not mount the project-level PHP `uploads`
directory into the test container. After changing this mount, recreate only
the `api` service with the same private Compose environment used for the test
stack; leave the database service and its volume untouched. Existing test DB
rows whose image files are not present in the isolated test upload directory
will not have a served image until a test-only copy is staged there.

The active FastAPI integration covers Admin product management and images,
Staff inventory, POS checkout, and the Staff stock notification list and
badge. Admin inventory stock adjustments, Admin POS, Admin dashboard, earnings,
sales and reports, Staff dashboard and sales history, and Admin backup/restore
still use legacy PHP endpoints. Those pages are not backed by this isolated
API and should not be tested until a separate PHP test deployment is configured
to use the test database.

## Checkout endpoints

The test backend provides Bearer-authenticated checkout endpoints:

- `POST /api/staff/checkout` requires an active Staff account.
- `POST /api/admin/checkout` requires an active Admin account.

Send a JSON body with one or more items, the amount tendered, and a supported
payment method. Product IDs must be positive integers, quantities must be
positive finite decimals with no more than two decimal places, and `amount_paid`
must be a non-negative finite decimal with no more than two decimal places.
The server combines duplicate product IDs and reads the current selling prices
from the database; client-supplied prices and totals are not accepted.

```json
{
  "items": [
    {"product_id": 7, "quantity": "2"}
  ],
  "amount_paid": "30.00",
  "payment_method": "cash"
}
```

Example Staff request:

```powershell
curl.exe -X POST http://127.0.0.1:8010/api/staff/checkout `
  -H "Authorization: Bearer <staff-access-token>" `
  -H "Content-Type: application/json" `
  --data-raw '{"items":[{"product_id":7,"quantity":"2"}],"amount_paid":"30.00","payment_method":"cash"}'
```

For Admin, use `http://127.0.0.1:8010/api/admin/checkout` and an Admin access
token in the same request.

`payment_method` must be `cash`, `gcash`, or `card`. A successful response
includes the sale and receipt totals and item selling prices. Neither Admin nor
Staff checkout responses include cost, unit cost, profit, or margin fields.
The checkout transaction locks products in product-ID order, checks current
stock and status, writes the sale, details, stock updates, and inventory logs,
then commits them together. Any failure rolls the transaction back.

Receipt numbers use the existing `SS-YYYYMMDD-XXXXXXXX` format and are retried
if the database reports a unique-key collision. Inventory-log `request_token`
values are generated independently as 32-character random tokens to satisfy
the unique column; they are not checkout idempotency keys. Retrying a checkout
after an uncertain commit may therefore create another sale. Verify the sale
status before retrying when the API reports that its commit outcome could not
be confirmed.
