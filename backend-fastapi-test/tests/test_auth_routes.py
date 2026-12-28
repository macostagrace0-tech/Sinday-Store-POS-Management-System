from contextlib import contextmanager

import pymysql
import pytest
from fastapi.testclient import TestClient

from app import main
from app.core import auth
from app.core.auth import AuthenticatedUser, require_admin, require_staff
from app.core.tokens import create_access_token
from app.main import app


@pytest.fixture
def client():
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides.clear()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


class FakeCursor:
    def __init__(self, account):
        self.account = account

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params):
        assert "password" not in query.lower()
        assert params == (17,) or params == (23,)

    def fetchone(self):
        return self.account


class FakeConnection:
    def __init__(self, account):
        self.account = account

    def cursor(self):
        return FakeCursor(self.account)


@contextmanager
def database_with(account):
    yield FakeConnection(account)


def bearer(role="admin", user_id=17):
    return {"Authorization": f"Bearer {create_access_token(user_id, role)}"}


@pytest.mark.parametrize("path", ["/api/admin/me", "/api/staff/me"])
def test_identity_endpoints_require_bearer_token(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"


def test_identity_endpoints_reject_php_session_cookies_without_bearer(client):
    for path, cookie in [
        ("/api/admin/me", "SINDAY_ADMIN_SESSION=php-session"),
        ("/api/staff/me", "SINDAY_STAFF_SESSION=php-session"),
    ]:
        response = client.get(path, headers={"Cookie": cookie})
        assert response.status_code == 401


def test_admin_identity_uses_admin_dependency_and_exposes_allowed_fields(client):
    app.dependency_overrides[require_admin] = lambda: AuthenticatedUser(
        user_id=17, role="admin", full_name="Test Admin", username="test-admin"
    )
    response = client.get("/api/admin/me", params={"extra": "ignored"})
    assert response.status_code == 200
    assert response.json() == {
        "user_id": 17,
        "full_name": "Test Admin",
        "username": "test-admin",
        "role": "admin",
    }


def test_staff_identity_uses_staff_dependency_and_exposes_allowed_fields(client):
    app.dependency_overrides[require_staff] = lambda: AuthenticatedUser(
        user_id=23, role="staff", full_name="Test Staff", username="test-staff"
    )
    response = client.get("/api/staff/me")
    assert response.status_code == 200
    assert response.json() == {
        "user_id": 23,
        "full_name": "Test Staff",
        "username": "test-staff",
        "role": "staff",
    }


@pytest.mark.parametrize(
    ("path", "dependency"),
    [("/api/admin/me", require_admin), ("/api/staff/me", require_staff)],
)
def test_identity_omits_unavailable_optional_fields(client, path, dependency):
    role = "admin" if dependency is require_admin else "staff"
    app.dependency_overrides[dependency] = lambda: AuthenticatedUser(
        user_id=17, role=role
    )
    response = client.get(path)
    assert response.status_code == 200
    assert response.json() == {"user_id": 17, "role": role}


@pytest.mark.parametrize(
    ("path", "role", "user_id", "account"),
    [
        ("/api/admin/me", "admin", 17, {"role": "admin", "account_status": "active", "full_name": "A", "username": "a"}),
        ("/api/staff/me", "staff", 23, {"role": "staff", "account_status": "active", "full_name": "S", "username": "s"}),
    ],
)
def test_jwt_identity_succeeds_with_active_database_account(
    client, monkeypatch, path, role, user_id, account
):
    monkeypatch.setattr(auth, "database_connection", lambda: database_with(account))
    response = client.get(path, headers=bearer(role, user_id))
    assert response.status_code == 200
    assert response.json()["role"] == role


@pytest.mark.parametrize(
    ("path", "cookie"),
    [
        ("/api/admin/me", "SINDAY_ADMIN_SESSION=php-session"),
        ("/api/staff/me", "SINDAY_STAFF_SESSION=php-session"),
    ],
)
def test_php_session_cookie_alone_cannot_authenticate_jwt_endpoints(client, path, cookie):
    response = client.get(path, headers={"Cookie": cookie})
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("path", "token_role", "user_id", "account"),
    [
        ("/api/admin/me", "staff", 23, {"role": "staff", "account_status": "active"}),
        ("/api/staff/me", "admin", 17, {"role": "admin", "account_status": "active"}),
    ],
)
def test_wrong_role_token_is_rejected(client, monkeypatch, path, token_role, user_id, account):
    monkeypatch.setattr(auth, "database_connection", lambda: database_with(account))
    response = client.get(path, headers=bearer(token_role, user_id))
    assert response.status_code == 403


def test_inactive_database_account_is_rejected(client, monkeypatch):
    account = {"role": "staff", "account_status": "inactive"}
    monkeypatch.setattr(auth, "database_connection", lambda: database_with(account))
    response = client.get("/api/staff/me", headers=bearer("staff", 23))
    assert response.status_code == 401


def test_identity_database_failure_returns_generic_503(client, monkeypatch, caplog):
    internal_error = "test-only private database detail"

    @contextmanager
    def unavailable_database():
        raise pymysql.OperationalError(internal_error)
        yield

    monkeypatch.setattr(auth, "database_connection", unavailable_database)
    response = client.get("/api/admin/me", headers=bearer("admin", 17))
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication service unavailable."}
    assert internal_error not in response.text
    assert internal_error not in caplog.text


def test_database_health_returns_only_generic_success_status(client, monkeypatch):
    class HealthCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, query):
            assert query == "SELECT 1 AS connection_ok"

        def fetchone(self):
            return {"connection_ok": 1}

    class HealthConnection:
        def cursor(self):
            return HealthCursor()

    @contextmanager
    def available_database():
        yield HealthConnection()

    monkeypatch.setattr(main, "database_connection", available_database)
    response = client.get("/api/health/database")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_health_hides_connection_error_details(client, monkeypatch, caplog):
    internal_error = "private-host.internal:3306 private-user"

    @contextmanager
    def unavailable_database():
        raise pymysql.OperationalError(internal_error)
        yield

    monkeypatch.setattr(main, "database_connection", unavailable_database)
    response = client.get("/api/health/database")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database connection failed."}
    assert internal_error not in response.text
    assert internal_error not in caplog.text
