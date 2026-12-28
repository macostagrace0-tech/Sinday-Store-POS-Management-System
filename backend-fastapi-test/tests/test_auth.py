from contextlib import contextmanager

import pymysql
import pytest
from fastapi import HTTPException, Request

from app.core import auth
from app.core.php_session_bridge import (
    PhpSessionBridgeUnavailable,
    PhpSessionInvalid,
)


class FakeCursor:
    def __init__(self, account):
        self.account = account
        self.query = None
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params):
        self.query = query
        self.params = params
        assert "password" not in query.lower()
        assert "user_id" in query

    def fetchone(self):
        return self.account


class FakeConnection:
    def __init__(self, account):
        self.account = account

    def cursor(self):
        return FakeCursor(self.account)


def request_with_cookie(cookie_header: str) -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/test",
            "raw_path": b"/test",
            "query_string": b"",
            "headers": [(b"cookie", cookie_header.encode("ascii"))],
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 12345),
            "root_path": "",
        }
    )


def patch_database(monkeypatch, account):
    @contextmanager
    def connection():
        yield FakeConnection(account)

    monkeypatch.setattr(auth, "database_connection", connection)


def test_admin_requires_admin_cookie_and_active_admin_record(monkeypatch):
    calls = []

    def introspect(**kwargs):
        calls.append(kwargs)
        return 17

    monkeypatch.setattr(auth, "introspect_php_session", introspect)
    patch_database(
        monkeypatch,
        {
            "role": "admin",
            "account_status": "active",
            "full_name": "Test Admin",
            "username": "test-admin",
        },
    )

    user = auth.require_php_admin(
        request_with_cookie("SINDAY_ADMIN_SESSION=opaque-test-session")
    )

    assert user.user_id == 17
    assert user.role == "admin"
    assert user.full_name == "Test Admin"
    assert user.username == "test-admin"
    assert calls[0]["session_cookie_name"] == "SINDAY_ADMIN_SESSION"
    assert calls[0]["expected_role"] == "admin"


def test_admin_route_does_not_accept_staff_cookie(monkeypatch):
    monkeypatch.setattr(
        auth,
        "introspect_php_session",
        lambda **kwargs: pytest.fail("No Admin cookie means no introspection call."),
    )

    with pytest.raises(HTTPException) as error:
        auth.require_php_admin(
            request_with_cookie("SINDAY_STAFF_SESSION=opaque-test-session")
        )

    assert error.value.status_code == 401


@pytest.mark.parametrize(
    "dependency",
    [auth.require_php_admin, auth.require_php_staff],
)
def test_role_dependencies_reject_both_role_cookies_before_external_calls(
    monkeypatch,
    dependency,
):
    monkeypatch.setattr(
        auth,
        "introspect_php_session",
        lambda **kwargs: pytest.fail("Conflicting cookies must not reach the bridge."),
    )
    monkeypatch.setattr(
        auth,
        "database_connection",
        lambda: pytest.fail("Conflicting cookies must not reach the database."),
    )

    request = request_with_cookie(
        "SINDAY_ADMIN_SESSION=opaque-admin; "
        "SINDAY_STAFF_SESSION=opaque-staff"
    )
    with pytest.raises(HTTPException) as error:
        dependency(request)

    assert error.value.status_code == 401


def test_staff_requires_active_staff_record(monkeypatch):
    monkeypatch.setattr(auth, "introspect_php_session", lambda **kwargs: 23)
    patch_database(
        monkeypatch,
        {
            "role": "staff",
            "account_status": "active",
            "full_name": "Test Staff",
            "username": "test-staff",
        },
    )

    user = auth.require_php_staff(
        request_with_cookie("SINDAY_STAFF_SESSION=opaque-test-session")
    )

    assert user.user_id == 23
    assert user.role == "staff"
    assert user.full_name == "Test Staff"
    assert user.username == "test-staff"


@pytest.mark.parametrize(
    "account",
    [
        {"role": "staff", "account_status": "active"},
        {"role": "admin", "account_status": "inactive"},
        None,
    ],
)
def test_admin_rejects_wrong_role_inactive_or_missing_account(monkeypatch, account):
    monkeypatch.setattr(auth, "introspect_php_session", lambda **kwargs: 31)
    patch_database(monkeypatch, account)

    with pytest.raises(HTTPException) as error:
        auth.require_php_admin(
            request_with_cookie("SINDAY_ADMIN_SESSION=opaque-test-session")
        )

    assert error.value.status_code == 403


def test_invalid_php_session_is_unauthorized(monkeypatch):
    monkeypatch.setattr(
        auth,
        "introspect_php_session",
        lambda **kwargs: (_ for _ in ()).throw(PhpSessionInvalid()),
    )

    with pytest.raises(HTTPException) as error:
        auth.require_php_staff(
            request_with_cookie("SINDAY_STAFF_SESSION=opaque-test-session")
        )

    assert error.value.status_code == 401


def test_bridge_and_database_failures_are_service_unavailable(monkeypatch):
    monkeypatch.setattr(
        auth,
        "introspect_php_session",
        lambda **kwargs: (_ for _ in ()).throw(PhpSessionBridgeUnavailable()),
    )
    with pytest.raises(HTTPException) as bridge_error:
        auth.require_php_staff(
            request_with_cookie("SINDAY_STAFF_SESSION=opaque-test-session")
        )
    assert bridge_error.value.status_code == 503

    monkeypatch.setattr(auth, "introspect_php_session", lambda **kwargs: 23)

    @contextmanager
    def unavailable_database():
        raise pymysql.OperationalError("test database unavailable")
        yield

    monkeypatch.setattr(auth, "database_connection", unavailable_database)
    with pytest.raises(HTTPException) as database_error:
        auth.require_php_staff(
            request_with_cookie("SINDAY_STAFF_SESSION=opaque-test-session")
        )
    assert database_error.value.status_code == 503
