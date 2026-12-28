from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib

import pytest
from fastapi.testclient import TestClient

from app.api.routes import auth as auth_routes
from app.core import refresh_sessions
from app.core.config import settings
from app.core.tokens import decode_access_token
from app.main import app


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class RefreshDatabase:
    def __init__(self):
        self.sessions = {}
        self.accounts = {
            17: {"role": "admin", "account_status": "active"},
            23: {"role": "staff", "account_status": "active"},
        }
        self.commits = 0
        self.query_count = 0

    def add_session(
        self,
        token,
        role,
        user_id,
        *,
        expires_at=None,
        revoked_at=None,
    ):
        self.sessions[token_hash(token)] = {
            "user_id": user_id,
            "role": role,
            "expires_at": expires_at or datetime.now(timezone.utc).replace(
                tzinfo=None
            ) + timedelta(days=1),
            "revoked_at": revoked_at,
        }

    def connection(self):
        database = self

        class Cursor:
            row = None

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def execute(self, query, params):
                database.query_count += 1
                normalized = " ".join(query.split()).upper()
                self.row = None

                if "FROM JWT_REFRESH_SESSIONS" in normalized:
                    stored_hash, expected_role = params
                    session = database.sessions.get(stored_hash)
                    now = datetime.now(timezone.utc).replace(tzinfo=None)
                    if (
                        session
                        and session["role"] == expected_role
                        and session["revoked_at"] is None
                        and session["expires_at"] > now
                    ):
                        self.row = {
                            "user_id": session["user_id"],
                            "role": session["role"],
                        }
                    return

                if "FROM USERS" in normalized:
                    self.row = database.accounts.get(params[0])
                    return

                if normalized.startswith("UPDATE JWT_REFRESH_SESSIONS"):
                    stored_hash = params[0]
                    session = database.sessions.get(stored_hash)
                    if session and session["revoked_at"] is None:
                        session["revoked_at"] = datetime.now(timezone.utc)
                    return

                if normalized.startswith("INSERT INTO JWT_REFRESH_SESSIONS"):
                    stored_hash, user_id, role, expires_at = params
                    database.sessions[stored_hash] = {
                        "user_id": user_id,
                        "role": role,
                        "expires_at": expires_at,
                        "revoked_at": None,
                    }
                    return

                raise AssertionError(f"Unexpected SQL: {query}")

            def fetchone(self):
                return self.row

        class Connection:
            def cursor(self):
                return Cursor()

            def commit(self):
                database.commits += 1

        return Connection()


@pytest.fixture
def client_and_database(monkeypatch):
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides.clear()
    database = RefreshDatabase()

    @contextmanager
    def database_connection():
        yield database.connection()

    monkeypatch.setattr(
        refresh_sessions,
        "database_connection",
        database_connection,
    )
    try:
        with TestClient(app) as test_client:
            yield test_client, database
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


@pytest.mark.parametrize(
    ("role", "user_id", "endpoint", "cookie_name", "cookie_path"),
    [
        (
            "admin",
            17,
            "/api/auth/admin/refresh",
            "sinday_admin_refresh",
            "/api/auth/admin",
        ),
        (
            "staff",
            23,
            "/api/auth/staff/refresh",
            "sinday_staff_refresh",
            "/api/auth/staff",
        ),
    ],
)
def test_refresh_rotates_role_scoped_session_and_issues_access_token(
    client_and_database,
    role,
    user_id,
    endpoint,
    cookie_name,
    cookie_path,
):
    client, database = client_and_database
    old_refresh = f"old-{role}-refresh-token"
    database.add_session(old_refresh, role, user_id)

    response = client.post(
        endpoint,
        headers={
            "Cookie": f"{cookie_name}={old_refresh}",
            "Origin": "http://localhost",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    claims = decode_access_token(payload["access_token"])
    assert claims["role"] == role
    assert claims["sub"] == str(user_id)
    assert payload["expires_in"] == settings.jwt_access_token_minutes * 60
    assert "JWT_REFRESH_TOKEN_DAYS" not in response.text

    cookie_header = response.headers["set-cookie"]
    assert f"{cookie_name}=" in cookie_header
    assert f"Path={cookie_path}" in cookie_header
    assert "HttpOnly" in cookie_header
    assert "Secure" in cookie_header
    assert "SameSite=strict" in cookie_header
    new_refresh = cookie_header.split("=", 1)[1].split(";", 1)[0]
    assert new_refresh != old_refresh
    assert database.sessions[token_hash(old_refresh)]["revoked_at"] is not None
    assert database.sessions[token_hash(new_refresh)]["revoked_at"] is None
    assert database.sessions[token_hash(new_refresh)]["role"] == role
    assert old_refresh not in database.sessions
    assert new_refresh not in database.sessions
    expires_at = database.sessions[token_hash(new_refresh)]["expires_at"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert now + timedelta(days=settings.jwt_refresh_token_days - 1) < expires_at
    assert expires_at <= now + timedelta(days=settings.jwt_refresh_token_days)

    replay_response = client.post(
        endpoint,
        headers={
            "Cookie": f"{cookie_name}={old_refresh}",
            "Origin": "http://localhost",
        },
    )
    assert replay_response.status_code == 401


@pytest.mark.parametrize("state", ["expired", "revoked", "invalid"])
def test_refresh_rejects_expired_revoked_and_invalid_sessions(
    client_and_database,
    state,
):
    client, database = client_and_database
    token = f"{state}-staff-refresh-token"
    if state == "expired":
        database.add_session(
            token,
            "staff",
            23,
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(seconds=1),
        )
    elif state == "revoked":
        database.add_session(
            token,
            "staff",
            23,
            revoked_at=datetime.now(timezone.utc),
        )
    else:
        token = "unknown-refresh-token"

    response = client.post(
        "/api/auth/staff/refresh",
        headers={
            "Cookie": f"sinday_staff_refresh={token}",
            "Origin": "http://localhost",
        },
    )

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Refresh session is invalid or expired.",
    }


def test_refresh_rechecks_active_account_and_role(client_and_database):
    client, database = client_and_database
    token = "inactive-admin-refresh-token"
    database.add_session(token, "admin", 17)
    database.accounts[17]["account_status"] = "inactive"

    response = client.post(
        "/api/auth/admin/refresh",
        headers={
            "Cookie": f"sinday_admin_refresh={token}",
            "Origin": "http://localhost",
        },
    )

    assert response.status_code == 401


def test_refresh_tokens_cannot_cross_admin_and_staff_roles(client_and_database):
    client, database = client_and_database
    admin_token = "role-separated-admin-refresh-token"
    staff_token = "role-separated-staff-refresh-token"
    database.add_session(admin_token, "admin", 17)
    database.add_session(staff_token, "staff", 23)

    staff_with_admin_cookie = client.post(
        "/api/auth/staff/refresh",
        headers={
            "Cookie": f"sinday_staff_refresh={admin_token}",
            "Origin": "http://localhost",
        },
    )
    admin_with_staff_cookie = client.post(
        "/api/auth/admin/refresh",
        headers={
            "Cookie": f"sinday_admin_refresh={staff_token}",
            "Origin": "http://localhost",
        },
    )

    assert staff_with_admin_cookie.status_code == 401
    assert admin_with_staff_cookie.status_code == 401


def test_logout_revokes_refresh_session_and_clears_role_cookie(
    client_and_database,
):
    client, database = client_and_database
    token = "admin-logout-refresh-token"
    database.add_session(token, "admin", 17)

    response = client.post(
        "/api/auth/admin/logout",
        headers={
            "Cookie": f"sinday_admin_refresh={token}",
            "Origin": "http://localhost",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"success": True}
    assert database.sessions[token_hash(token)]["revoked_at"] is not None
    cookie_header = response.headers["set-cookie"]
    assert 'sinday_admin_refresh=""' in cookie_header
    assert "Max-Age=0" in cookie_header
    assert "Path=/api/auth/admin" in cookie_header


@pytest.mark.parametrize(
    "endpoint",
    ["/api/auth/admin/refresh", "/api/auth/staff/refresh", "/api/auth/staff/logout"],
)
def test_refresh_and_logout_keep_same_origin_csrf_protection(
    client_and_database,
    endpoint,
):
    client, database = client_and_database

    response = client.post(
        endpoint,
        headers={
            "Origin": "http://localhost",
            "Sec-Fetch-Site": "cross-site",
        },
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Cross-site request rejected."}
    assert database.query_count == 0

