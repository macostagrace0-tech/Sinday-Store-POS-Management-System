from contextlib import contextmanager

import pymysql
import pytest
from fastapi.testclient import TestClient

from app.core import auth
from app.core.auth import (
    AuthenticatedUser,
    require_admin,
    require_staff,
)
from app.core.php_session_bridge import PhpSessionBridgeUnavailable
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


@pytest.mark.parametrize("path", ["/api/admin/me", "/api/staff/me"])
def test_identity_endpoints_require_authentication(client, path):
    response = client.get(path)

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("path", "wrong_role_cookie"),
    [
        ("/api/staff/me", "SINDAY_ADMIN_SESSION"),
        ("/api/admin/me", "SINDAY_STAFF_SESSION"),
    ],
)
def test_identity_endpoints_reject_the_other_role_cookie(
    client,
    path,
    wrong_role_cookie,
):
    response = client.get(
        path,
        headers={"Cookie": f"{wrong_role_cookie}=test-only-session"},
    )

    assert response.status_code == 401


def test_admin_identity_returns_only_allowed_fields_from_dependency(client):
    app.dependency_overrides[require_admin] = lambda: AuthenticatedUser(
        user_id=17,
        role="admin",
        full_name="Test Admin",
        username="test-admin",
    )

    response = client.get(
        "/api/admin/me",
        params={"user_id": "999", "role": "staff"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "user_id": 17,
        "full_name": "Test Admin",
        "username": "test-admin",
        "role": "admin",
    }


def test_staff_identity_returns_only_allowed_fields_from_dependency(client):
    app.dependency_overrides[require_staff] = lambda: AuthenticatedUser(
        user_id=23,
        role="staff",
        full_name="Test Staff",
        username="test-staff",
    )

    response = client.get("/api/staff/me")

    assert response.status_code == 200
    assert response.json() == {
        "user_id": 23,
        "full_name": "Test Staff",
        "username": "test-staff",
        "role": "staff",
    }


def test_admin_identity_omits_unavailable_optional_fields(client):
    app.dependency_overrides[require_admin] = lambda: AuthenticatedUser(
        user_id=17,
        role="admin",
    )

    response = client.get("/api/admin/me")

    assert response.status_code == 200
    assert response.json() == {"user_id": 17, "role": "admin"}


def test_identity_endpoint_fails_closed_when_php_bridge_is_unavailable(
    client,
    monkeypatch,
):
    def unavailable_bridge(**kwargs):
        raise PhpSessionBridgeUnavailable

    monkeypatch.setattr(auth, "introspect_php_session", unavailable_bridge)

    response = client.get(
        "/api/admin/me",
        headers={"Cookie": "SINDAY_ADMIN_SESSION=test-only-session"},
    )

    assert response.status_code == 503


def test_identity_endpoint_fails_closed_when_database_is_unavailable(
    client,
    monkeypatch,
):
    monkeypatch.setattr(auth, "introspect_php_session", lambda **kwargs: 17)

    @contextmanager
    def unavailable_database():
        raise pymysql.OperationalError("test database unavailable")
        yield

    monkeypatch.setattr(auth, "database_connection", unavailable_database)

    response = client.get(
        "/api/staff/me",
        headers={"Cookie": "SINDAY_STAFF_SESSION=test-only-session"},
    )

    assert response.status_code == 503


def test_staff_identity_rejects_inactive_database_account(client, monkeypatch):
    monkeypatch.setattr(auth, "introspect_php_session", lambda **kwargs: 23)

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, query, params):
            assert "password" not in query.lower()

        def fetchone(self):
            return {"role": "staff", "account_status": "inactive"}

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

    @contextmanager
    def inactive_database():
        yield FakeConnection()

    monkeypatch.setattr(auth, "database_connection", inactive_database)

    response = client.get(
        "/api/staff/me",
        headers={"Cookie": "SINDAY_STAFF_SESSION=test-only-session"},
    )

    assert response.status_code == 403
