from contextlib import contextmanager
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import secrets

import bcrypt
import jwt
import pytest
from fastapi.testclient import TestClient

from app.api.routes import admin_products, auth as auth_routes, inventory
from app.core import auth
from app.core.config import settings
from app.core.tokens import JWT_ALGORITHM, create_access_token
from app.main import app

PASSWORD = "Synthetic-only-login-password!"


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


def account_record(role="staff", account_status="active"):
    return {
        "user_id": 41,
        "full_name": "Test Account",
        "username": "ite315-user",
        "email": "ite315@example.test",
        "password": bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt()).decode(),
        "role": role,
        "account_status": account_status,
    }


def install_account_database(monkeypatch, login_account, current_account=None):
    state = {"queries": [], "parameters": [], "writes": 0}
    if current_account is None:
        current_account = login_account

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            state["queries"].append(query)
            state["parameters"].append(parameters)
            if any(
                keyword in query.upper()
                for keyword in ("INSERT", "UPDATE", "DELETE", "ALTER", "CREATE")
            ):
                state["writes"] += 1

        def fetchone(self):
            query = state["queries"][-1]
            parameters = state["parameters"][-1]
            if "WHERE email = %s" in query:
                return (
                    login_account
                    if login_account and login_account["email"] == parameters[0]
                    else None
                )
            if "WHERE username = %s" in query:
                return (
                    login_account
                    if login_account and login_account["username"] == parameters[0]
                    else None
                )
            if "WHERE user_id = %s" in query:
                return current_account
            raise AssertionError("Unexpected authentication query.")

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(auth_routes, "database_connection", database_connection)
    monkeypatch.setattr(auth, "database_connection", database_connection)
    monkeypatch.setattr(
        auth_routes,
        "create_refresh_session",
        lambda user_id, role: f"test-refresh-{role}-{user_id}",
    )
    return state


def install_empty_product_database(monkeypatch, route_module):
    class EmptyCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            _ = (query, parameters)

        def fetchall(self):
            return []

    class EmptyConnection:
        def cursor(self):
            return EmptyCursor()

    @contextmanager
    def database_connection():
        yield EmptyConnection()

    monkeypatch.setattr(route_module, "database_connection", database_connection)


def login(client, account, identifier=None):
    return client.post(
        "/api/auth/token",
        data={
            "username": identifier or account["email"],
            "password": PASSWORD,
        },
    )


def test_login_issues_short_lived_bearer_token_for_email_and_username(
    client,
    monkeypatch,
):
    account = account_record(role="admin")
    state = install_account_database(monkeypatch, account)

    for identifier in (account["email"], account["username"]):
        response = login(client, account, identifier)

        assert response.status_code == 200
        payload = response.json()
        assert payload["token_type"] == "bearer"
        assert payload["expires_in"] == settings.jwt_access_token_minutes * 60
        claims = jwt.decode(
            payload["access_token"],
            settings.jwt_secret_key,
            algorithms=[JWT_ALGORITHM],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
        )
        assert claims["sub"] == str(account["user_id"])
        assert claims["role"] == "admin"
        assert set(claims) == {"sub", "role", "iss", "aud", "iat", "exp"}

    assert state["writes"] == 0
    assert all("%s" in query for query in state["queries"])


@pytest.mark.parametrize(
    ("role", "cookie_name", "cookie_path"),
    [
        ("admin", "sinday_admin_refresh", "/api/auth/admin"),
        ("staff", "sinday_staff_refresh", "/api/auth/staff"),
    ],
)
def test_login_sets_a_role_scoped_http_only_refresh_cookie(
    client,
    monkeypatch,
    role,
    cookie_name,
    cookie_path,
):
    account = account_record(role=role)
    install_account_database(monkeypatch, account)

    response = login(client, account)

    assert response.status_code == 200
    cookie_header = response.headers["set-cookie"]
    assert f"{cookie_name}=" in cookie_header
    assert f"Path={cookie_path}" in cookie_header
    assert "HttpOnly" in cookie_header
    assert "Secure" in cookie_header
    assert "SameSite=strict" in cookie_header
    assert f"Max-Age={settings.jwt_refresh_token_days * 86400}" in cookie_header


def test_login_rejects_incorrect_password_generically(client, monkeypatch):
    account = account_record()
    install_account_database(monkeypatch, account)

    response = client.post(
        "/api/auth/token",
        data={"username": account["email"], "password": "incorrect"},
    )

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Invalid username/email or password.",
    }


def test_login_rejects_inactive_account_generically(client, monkeypatch):
    account = account_record(account_status="inactive")
    install_account_database(monkeypatch, account)

    response = login(client, account)

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Invalid username/email or password.",
    }


def test_login_rejects_unknown_account_without_database_writes(
    client,
    monkeypatch,
):
    state = install_account_database(monkeypatch, None)

    response = client.post(
        "/api/auth/token",
        data={"username": "unknown@example.test", "password": PASSWORD},
    )

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Invalid username/email or password.",
    }
    assert state["writes"] == 0


def test_missing_bearer_token_is_rejected(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Missing tokens must not access the database.")

    monkeypatch.setattr(auth, "database_connection", unexpected_database_connection)

    response = client.get("/api/staff/inventory")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_invalid_and_expired_tokens_are_rejected(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Invalid tokens must not access the database.")

    monkeypatch.setattr(auth, "database_connection", unexpected_database_connection)
    invalid_response = client.get(
        "/api/staff/inventory",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    expired_token = jwt.encode(
        {
            "sub": "41",
            "role": "staff",
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": datetime.now(timezone.utc) - timedelta(minutes=5),
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        settings.jwt_secret_key,
        algorithm=JWT_ALGORITHM,
    )
    expired_response = client.get(
        "/api/staff/inventory",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert invalid_response.status_code == 401
    assert expired_response.status_code == 401


@pytest.mark.parametrize(
    ("signing_key", "issuer", "audience"),
    [
        (None, "wrong-issuer", None),
        (None, None, "wrong-audience"),
        (secrets.token_urlsafe(48), None, None),
    ],
)
def test_invalid_signature_issuer_or_audience_is_rejected(
    client,
    monkeypatch,
    signing_key,
    issuer,
    audience,
):
    def unexpected_database_connection():
        pytest.fail("Invalid JWT claims must not access the database.")

    monkeypatch.setattr(auth, "database_connection", unexpected_database_connection)
    now = datetime.now(timezone.utc)
    claims = {
        "sub": "41",
        "role": "staff",
        "iss": issuer or settings.jwt_issuer,
        "aud": audience or settings.jwt_audience,
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    token = jwt.encode(
        claims,
        signing_key or settings.jwt_secret_key,
        algorithm=JWT_ALGORITHM,
    )

    response = client.get(
        "/api/staff/inventory",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_valid_token_with_wrong_role_is_forbidden(client, monkeypatch):
    account = account_record(role="staff")
    install_account_database(monkeypatch, account)
    token = create_access_token(account["user_id"], "staff")

    def unexpected_product_database():
        pytest.fail("Wrong-role requests must not access product data.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_product_database,
    )

    response = client.get(
        "/api/admin/products",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_bearer_requests_reject_php_session_cookies(client, monkeypatch):
    account = account_record()
    install_account_database(monkeypatch, account)
    token = create_access_token(account["user_id"], "staff")

    response = client.get(
        "/api/staff/inventory",
        headers={
            "Authorization": f"Bearer {token}",
            "Cookie": "SINDAY_STAFF_SESSION=opaque-legacy-session",
        },
    )

    assert response.status_code == 401


def test_account_status_change_revokes_existing_token(client, monkeypatch):
    account = account_record()
    state = install_account_database(monkeypatch, account)

    response = login(client, account)
    assert response.status_code == 200
    token = response.json()["access_token"]

    account["account_status"] = "inactive"
    install_empty_product_database(monkeypatch, inventory)
    protected_response = client.get(
        "/api/staff/inventory",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert protected_response.status_code == 401
    assert state["writes"] == 0


def test_admin_product_route_accepts_admin_bearer_token(
    client,
    monkeypatch,
):
    account = account_record(role="admin")
    install_account_database(monkeypatch, account)
    token_response = login(client, account)
    install_empty_product_database(monkeypatch, admin_products)

    response = client.get(
        "/api/admin/products",
        headers={"Authorization": f"Bearer {token_response.json()['access_token']}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "categories": [],
        "products": [],
        "deletedProducts": [],
    }


def test_admin_product_creation_accepts_admin_bearer_token(
    client,
    monkeypatch,
):
    account = account_record(role="admin")
    install_account_database(monkeypatch, account)
    token_response = login(client, account)

    class InsertCursor:
        lastrowid = 321

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            _ = (query, parameters)

        def fetchone(self):
            return {"category_id": 4, "category_name": "Produce"}

    class InsertConnection:
        def cursor(self):
            return InsertCursor()

        def commit(self):
            pass

        def rollback(self):
            pass

    @contextmanager
    def mocked_product_database():
        yield InsertConnection()

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        mocked_product_database,
    )

    response = client.post(
        "/api/admin/products",
        data={
            "product_name": "Test Product",
            "category_id": "4",
            "selling_price": "12.35",
            "cost_price": "2.10",
            "stock_quantity": "4.25",
            "unit": "packs",
        },
        headers={
            "Origin": "http://localhost",
            "Authorization": f"Bearer {token_response.json()['access_token']}",
        },
    )

    assert response.status_code == 201
    assert response.json()["success"] is True


def test_staff_inventory_route_accepts_staff_bearer_token(
    client,
    monkeypatch,
):
    account = account_record(role="staff")
    install_account_database(monkeypatch, account)
    token_response = login(client, account)
    install_empty_product_database(monkeypatch, inventory)

    response = client.get(
        "/api/staff/inventory",
        headers={"Authorization": f"Bearer {token_response.json()['access_token']}"},
    )

    assert response.status_code == 200
    assert response.json() == {"success": True, "products": []}


def test_authorization_preflight_allows_bearer_header(client):
    response = client.options(
        "/api/staff/inventory",
        headers={
            "Origin": "http://localhost",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost"
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "authorization" in response.headers["access-control-allow-headers"].lower()
