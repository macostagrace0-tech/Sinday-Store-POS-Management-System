# Sinday Store FastAPI starter

This is a separate starter backend alongside the existing PHP POS. It connects
to the existing `sinday_store_pos` MySQL database. This phase only provides an
API health check and a read-only database connectivity check; it does not
implement login, checkout, inventory operations, or other POS features.

## Install

Use Python 3.11 or newer. The development/test dependency `httpx2` requires
Python 3.11+.

1. Open PowerShell in `backend-fastapi` and create a virtual environment:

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
   Copy-Item .env.example C:\xampp\private\sinday-fastapi.env
   ```

3. Edit `C:\xampp\private\sinday-fastapi.env` with the same host, port, user,
   password, and database name used by `config\database\database.php`. The
   example intentionally contains no real credentials. For safer operation,
   use a MySQL account with read-only privileges for this phase.

## Run

From `backend-fastapi`, start the local development server:

```powershell
uvicorn app.main:app --reload --env-file C:\xampp\private\sinday-fastapi.env
```

By default, the server listens on `http://127.0.0.1:8000`.

## Test

In a second PowerShell window:

```powershell
curl.exe http://127.0.0.1:8000/api/health
curl.exe http://127.0.0.1:8000/api/health/database
```

The first request checks that FastAPI is running. The second runs only
`SELECT 1` against the configured database. It returns HTTP 200 when the
connection works, or HTTP 503 with a generic error if it cannot connect.

FastAPI's interactive endpoint page is available at
`http://127.0.0.1:8000/docs`.

## Phase 4A authentication bridge foundation

FastAPI can validate an existing PHP Admin or Staff session without changing
the PHP login handlers or session cookie names. The internal endpoint
`auth/fastapi_session_introspect.php` requires a server-only shared secret and
the selected existing session cookie. FastAPI then checks that user's current
`role` and `account_status` in the existing `users` table. It does not read or
return password hashes.

The Admin and Staff frontend files remain unchanged. The read-only identity
endpoints described below now use the bridge and database-verified
authentication dependencies.

### Private local configuration

Copy `.env.example` to `C:\xampp\private\sinday-fastapi.env` as described above.
Set `PHP_BRIDGE_URL` to the local Apache URL for the PHP introspection endpoint.
For the current XAMPP htdocs layout, the example URL uses the encoded space in
`POS%20SYSTEM`.

Generate one high-entropy shared secret locally. Put the same value in
`FASTAPI_PHP_BRIDGE_SECRET` in the private FastAPI env file and in Apache's
server-side environment. For XAMPP, Apache can load a protected configuration
file outside the document root containing:

```apache
SetEnv FASTAPI_PHP_BRIDGE_SECRET "set-the-same-local-secret-here"
```

Include that private file from Apache's configuration, restrict its Windows
file permissions, and restart Apache. Do not put the actual value in this
repository, a URL, frontend JavaScript, logs, or a response. Keep
`PHP_BRIDGE_URL` on loopback; the FastAPI bridge rejects non-loopback targets.
`PHP_BRIDGE_TIMEOUT_SECONDS` defaults to 3 seconds and must be greater than 0
and no more than 30.

The private Apache configuration can be included from `httpd.conf` with:

```apache
IncludeOptional "C:/xampp/private/fastapi-bridge-secrets.conf"
```

Start FastAPI with the private env file:

```powershell
uvicorn app.main:app --reload --env-file C:\xampp\private\sinday-fastapi.env
```

The authentication dependency uses the Admin session cookie only for Admin
routes and the Staff cookie only for Staff routes. Missing/invalid PHP sessions
are rejected, inactive or wrong-role database accounts are rejected, and
bridge/database failures fail closed. Authentication headers and cookies are
not logged by the bridge code.

### Phase 4B read-only identity endpoints

The API exposes two read-only endpoints protected by the existing role-specific
PHP session and database authentication dependencies:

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

`full_name` and `username` are omitted if unavailable. Passwords, session
identifiers, cookies, shared secrets, and other account data are not returned.
Missing or invalid role-specific sessions return HTTP 401; database role or
status mismatches return HTTP 403; PHP bridge or database outages return HTTP
503. These endpoints perform no writes.

The local Apache reverse proxy has been verified by the project owner to map
`/pos-api/` to FastAPI's `/api/` path. When accessed through Apache, the
browser-visible paths are `/pos-api/admin/me` and `/pos-api/staff/me`.
Real-session testing has not yet been performed.
