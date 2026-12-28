from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal

import pymysql
import pytest
from fastapi.testclient import TestClient

from app.api.routes import checkout
from app.core import auth
from app.core import database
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


def product_record(
    product_id=7,
    stock_quantity=Decimal("10.00"),
    category_name="Produce",
    product_status="active",
):
    return {
        "product_id": product_id,
        "product_name": f"Product {product_id}",
        "selling_price": Decimal("12.50"),
        "cost_price": Decimal("5.25"),
        "stock_quantity": stock_quantity,
        "unit": "piece",
        "category_name": category_name,
        "product_status": product_status,
    }


def authorize_role(role):
    dependency = require_admin if role == "admin" else require_staff
    app.dependency_overrides[dependency] = lambda: AuthenticatedUser(
        user_id=41,
        role=role,
        full_name=f"Test {role.title()}",
    )


def install_auth_database(monkeypatch, role):
    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            assert "FROM users" in query
            assert parameters == (41,)

        def fetchone(self):
            return {
                "role": role,
                "account_status": "active",
                "full_name": f"Test {role.title()}",
                "username": f"test-{role}",
            }

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(auth, "database_connection", database_connection)


def install_checkout_database(
    monkeypatch,
    products,
    fail_on=None,
    receipt_conflicts=0,
    request_token_conflicts=0,
    internal_error="private database details",
):
    state = {
        "initial_products": deepcopy(products),
        "products": deepcopy(products),
        "locked_ids": [],
        "receipt_attempts": [],
        "sale_details": [],
        "inventory_logs": [],
        "pending_sales": [],
        "sales": [],
        "pending_sale_details": [],
        "pending_inventory_logs": [],
        "idempotency": {},
        "pending_idempotency": {},
        "begin_calls": 0,
        "commit_calls": 0,
        "rollback_calls": 0,
        "close_calls": 0,
        "committed": False,
        "receipt_conflicts": receipt_conflicts,
        "request_token_conflicts": request_token_conflicts,
        "fail_on": fail_on,
        "internal_error": internal_error,
    }

    class FakeCursor:
        lastrowid = 501
        rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            normalized_query = " ".join(query.split())
            state.setdefault("queries", []).append(normalized_query)
            state.setdefault("parameters", []).append(parameters)

            if normalized_query.startswith("SELECT request_hash, response_json FROM checkout_idempotency"):
                self.row = state["idempotency"].get(parameters)
                return
            if normalized_query.startswith("INSERT INTO checkout_idempotency"):
                state["pending_idempotency"][parameters[:2]] = {"request_hash": parameters[2], "response_json": None, "sale_id": None}
                return
            if normalized_query.startswith("UPDATE checkout_idempotency"):
                sale_id, saved_json, user_id, key = parameters
                record = state["pending_idempotency"][(user_id, key)]
                record.update(sale_id=sale_id, response_json=saved_json)
                self.rowcount = 1
                return

            if normalized_query.startswith("SELECT") and "FROM products AS p" in normalized_query:
                product_id = parameters[0]
                state["locked_ids"].append(product_id)
                product = state["products"].get(product_id)
                if (
                    product is not None
                    and product["product_status"] == "active"
                    and product["category_name"].strip().casefold() != "grocery"
                ):
                    self.row = product
                else:
                    self.row = None
                return

            if normalized_query.startswith("INSERT INTO sales"):
                state["receipt_attempts"].append(parameters[0])
                if state["receipt_conflicts"]:
                    state["receipt_conflicts"] -= 1
                    raise pymysql.err.IntegrityError(1062, state["internal_error"])
                state["pending_sales"].append(parameters)
                return

            if normalized_query.startswith("INSERT INTO sale_details"):
                if state["fail_on"] == "sale_details":
                    raise pymysql.OperationalError(state["internal_error"])
                state["pending_sale_details"].append(parameters)
                return

            if normalized_query.startswith("UPDATE products"):
                new_stock, product_id, requested_quantity, active_status = parameters
                product = state["products"].get(product_id)
                if (
                    product
                    and product["product_status"] == active_status
                    and product["stock_quantity"] >= requested_quantity
                ):
                    product["stock_quantity"] = new_stock
                    self.rowcount = 1
                else:
                    self.rowcount = 0
                return

            if normalized_query.startswith("INSERT INTO inventory_logs"):
                if state["fail_on"] == "inventory_logs":
                    raise pymysql.OperationalError(state["internal_error"])
                if state["request_token_conflicts"]:
                    state["request_token_conflicts"] -= 1
                    raise pymysql.err.IntegrityError(1062, state["internal_error"])
                state["pending_inventory_logs"].append(parameters)
                return

            raise AssertionError(f"Unexpected checkout query: {normalized_query}")

        def fetchone(self):
            return self.row

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

        def begin(self):
            state["begin_calls"] += 1

        def commit(self):
            state["commit_calls"] += 1
            state["committed"] = True
            state["sale_details"].extend(state["pending_sale_details"])
            state["sales"].extend(state["pending_sales"])
            state["inventory_logs"].extend(state["pending_inventory_logs"])
            state["idempotency"].update(state["pending_idempotency"])
            state["pending_sales"].clear()
            state["pending_sale_details"].clear()
            state["pending_inventory_logs"].clear()
            state["pending_idempotency"].clear()

        def rollback(self):
            state["rollback_calls"] += 1
            state["products"] = deepcopy(state["initial_products"])
            state["pending_sales"].clear()
            state["pending_sale_details"].clear()
            state["pending_inventory_logs"].clear()
            state["pending_idempotency"].clear()

        def close(self):
            state["close_calls"] += 1

    @contextmanager
    def database_connection():
        connection = FakeConnection()
        try:
            yield connection
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    monkeypatch.setattr(checkout, "database_connection", database_connection)
    return state


def test_idempotency_first_request_replays_original_receipt(client, monkeypatch):
    state = install_checkout_database(monkeypatch, {7: product_record()})
    authorize_role("staff")
    body = {"items": [{"product_id": 7, "quantity": "2.00"}], "amount_paid": "30.00", "payment_method": "cash"}
    headers = {"Idempotency-Key": "checkout-1"}
    first = client.post("/api/staff/checkout", json=body, headers=headers)
    saved = state["idempotency"][(41, "checkout-1")]
    assert saved["sale_id"] == first.json()["sale"]["sale_id"]
    assert __import__("json").loads(saved["response_json"]) == first.json()
    second = client.post("/api/staff/checkout", json=body, headers=headers)
    assert first.status_code == 201 and second.json() == first.json()
    assert len(state["sales"]) == 1
    assert state["products"][7]["stock_quantity"] == Decimal("8.00")
    assert len(state["inventory_logs"]) == 1


def test_idempotency_changed_payload_conflicts(client, monkeypatch):
    install_checkout_database(monkeypatch, {7: product_record()})
    authorize_role("staff")
    headers = {"Idempotency-Key": "same"}
    body = {"items": [{"product_id": 7, "quantity": "2.00"}], "amount_paid": "30.00", "payment_method": "cash"}
    client.post("/api/staff/checkout", json=body, headers=headers)
    body["amount_paid"] = "31.00"
    assert client.post("/api/staff/checkout", json=body, headers=headers).status_code == 409


def test_idempotency_key_is_scoped_to_user(client, monkeypatch):
    state = install_checkout_database(monkeypatch, {7: product_record()})
    dependency = require_staff
    app.dependency_overrides[dependency] = lambda: AuthenticatedUser(user_id=41, role="staff", full_name="First")
    body = {"items": [{"product_id": 7, "quantity": "1.00"}], "amount_paid": "20.00", "payment_method": "cash"}
    assert client.post("/api/staff/checkout", json=body, headers={"Idempotency-Key": "shared"}).status_code == 201
    app.dependency_overrides[dependency] = lambda: AuthenticatedUser(user_id=42, role="staff", full_name="Second")
    assert client.post("/api/staff/checkout", json=body, headers={"Idempotency-Key": "shared"}).status_code == 201
    assert set(state["idempotency"]) == {(41, "shared"), (42, "shared")}


def test_idempotency_reservation_rolls_back_on_checkout_failure(client, monkeypatch):
    state = install_checkout_database(monkeypatch, {7: product_record()}, fail_on="sale_details")
    authorize_role("staff")
    response = client.post("/api/staff/checkout", headers={"Idempotency-Key": "rollback"}, json={"items": [{"product_id": 7, "quantity": "2.00"}], "amount_paid": "30.00", "payment_method": "cash"})
    assert response.status_code == 503
    assert not state["idempotency"] and not state["sales"] and not state["inventory_logs"]
    assert state["products"][7]["stock_quantity"] == Decimal("10.00")


def test_staff_checkout_uses_staff_jwt_and_returns_safe_receipt(
    client,
    monkeypatch,
):
    install_auth_database(monkeypatch, "staff")
    state = install_checkout_database(monkeypatch, {7: product_record()})
    token = create_access_token(41, "staff")

    response = client.post(
        "/api/staff/checkout",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "items": [{"product_id": 7, "quantity": "2.00"}],
            "amount_paid": "30.00",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["success"] is True
    assert payload["sale"]["sale_id"] == 501
    assert payload["sale"]["subtotal"] == "25.00"
    assert payload["sale"]["total"] == "25.00"
    assert payload["sale"]["change_amount"] == "5.00"
    assert payload["sale"]["payment_method"] == "cash"
    assert payload["sale"]["items"] == [
        {
            "product_id": 7,
            "product_name": "Product 7",
            "quantity": "2.00",
            "selling_price": "12.50",
            "line_total": "25.00",
        }
    ]
    assert "unit_cost" not in response.text
    assert "cost_price" not in response.text
    assert "profit" not in response.text
    assert state["products"][7]["stock_quantity"] == Decimal("8.00")
    assert state["commit_calls"] == 1
    assert state["rollback_calls"] == 0
    assert len(state["inventory_logs"]) == 1
    assert state["inventory_logs"][0][2] == "stock_out"


def test_admin_checkout_uses_admin_jwt_and_same_safe_response(
    client,
    monkeypatch,
):
    install_auth_database(monkeypatch, "admin")
    state = install_checkout_database(monkeypatch, {7: product_record()})
    token = create_access_token(41, "admin")

    response = client.post(
        "/api/admin/checkout",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.50",
            "payment_method": "gcash",
        },
    )

    assert response.status_code == 201
    assert response.json()["sale"]["payment_method"] == "gcash"
    assert "unit_cost" not in response.text
    assert "cost_price" not in response.text
    assert state["commit_calls"] == 1


@pytest.mark.parametrize(
    ("path", "token_role", "database_role"),
    [
        ("/api/admin/checkout", "staff", "staff"),
        ("/api/staff/checkout", "admin", "admin"),
    ],
)
def test_checkout_rejects_valid_jwt_for_wrong_role(
    client,
    monkeypatch,
    path,
    token_role,
    database_role,
):
    install_auth_database(monkeypatch, database_role)

    def unexpected_checkout_database():
        pytest.fail("Wrong-role requests must not start a checkout transaction.")

    monkeypatch.setattr(checkout, "database_connection", unexpected_checkout_database)
    token = create_access_token(41, token_role)

    response = client.post(
        path,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.50",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 403


def test_checkout_rejects_missing_jwt(client, monkeypatch):
    def unexpected_checkout_database():
        pytest.fail("Unauthenticated requests must not start a checkout transaction.")

    monkeypatch.setattr(checkout, "database_connection", unexpected_checkout_database)

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.50",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {
            "items": [],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 0, "quantity": "1"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": True, "quantity": "1"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "0"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "-1"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "NaN"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "Infinity"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "0.001"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "-0.01",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "NaN",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "1.001",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "100000000.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "999999999"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
        {
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "1.00",
            "payment_method": "bitcoin",
        },
        {
            "items": [{"product_id": 7, "quantity": "1", "unit_price": "0.01"}],
            "amount_paid": "1.00",
            "payment_method": "cash",
        },
    ],
)
def test_invalid_checkout_payload_is_rejected_before_transaction(
    client,
    monkeypatch,
    body,
):
    authorize_role("staff")

    def unexpected_checkout_database():
        pytest.fail("Invalid checkout data must not start a transaction.")

    monkeypatch.setattr(checkout, "database_connection", unexpected_checkout_database)

    response = client.post("/api/staff/checkout", json=body)

    assert response.status_code == 422


def test_duplicate_product_ids_are_combined_and_locked_in_sorted_order(
    client,
    monkeypatch,
):
    authorize_role("staff")
    state = install_checkout_database(
        monkeypatch,
        {
            2: product_record(2, stock_quantity=Decimal("10.00")),
            8: product_record(8, stock_quantity=Decimal("10.00")),
        },
    )

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [
                {"product_id": 8, "quantity": "1"},
                {"product_id": 2, "quantity": "1"},
                {"product_id": 8, "quantity": "2"},
            ],
            "amount_paid": "50.00",
            "payment_method": "card",
        },
    )

    assert response.status_code == 201
    assert state["locked_ids"] == [2, 8]
    assert len(state["sale_details"]) == 2
    assert state["sale_details"][1][3] == Decimal("3")
    assert state["products"][8]["stock_quantity"] == Decimal("7.00")


@pytest.mark.parametrize(
    ("product", "quantity"),
    [
        (product_record(stock_quantity=Decimal("1.00")), "2"),
        (product_record(category_name="  gRoCeRy "), "1"),
        (product_record(product_status="inactive"), "1"),
    ],
)
def test_unavailable_or_insufficient_stock_rolls_back(
    client,
    monkeypatch,
    product,
    quantity,
):
    authorize_role("staff")
    state = install_checkout_database(monkeypatch, {7: product})

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [{"product_id": 7, "quantity": quantity}],
            "amount_paid": "50.00",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 409
    assert state["commit_calls"] == 0
    assert state["rollback_calls"] == 1
    assert state["pending_sales"] == []


def test_insufficient_payment_rolls_back_before_writes(client, monkeypatch):
    authorize_role("staff")
    state = install_checkout_database(monkeypatch, {7: product_record()})

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.49",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 422
    assert state["commit_calls"] == 0
    assert state["rollback_calls"] == 1
    assert state["pending_sales"] == []


def test_decimal_maximum_boundary_is_accepted(client, monkeypatch):
    authorize_role("staff")
    maximum = Decimal("99999999.99")
    state = install_checkout_database(
        monkeypatch,
        {
            7: {
                **product_record(stock_quantity=maximum),
                "selling_price": maximum,
            }
        },
    )

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [{"product_id": 7, "quantity": "1.00"}],
            "amount_paid": "99999999.99",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 201
    assert response.json()["sale"]["subtotal"] == "99999999.99"
    assert response.json()["sale"]["total"] == "99999999.99"
    assert state["sales"][0][2:7] == (
        Decimal("99999999.99"),
        Decimal("0.00"),
        Decimal("99999999.99"),
        Decimal("99999999.99"),
        Decimal("0.00"),
    )
    assert state["commit_calls"] == 1


@pytest.mark.parametrize(
    ("products", "items", "amount_paid"),
    [
        (
            {
                7: {
                    **product_record(stock_quantity=Decimal("10.00")),
                    "selling_price": Decimal("99999999.99"),
                }
            },
            [{"product_id": 7, "quantity": "2"}],
            "99999999.99",
        ),
        (
            {
                1: {
                    **product_record(1, stock_quantity=Decimal("1.00")),
                    "selling_price": Decimal("60000000.00"),
                },
                2: {
                    **product_record(2, stock_quantity=Decimal("1.00")),
                    "selling_price": Decimal("60000000.00"),
                },
            },
            [
                {"product_id": 1, "quantity": "1"},
                {"product_id": 2, "quantity": "1"},
            ],
            "99999999.99",
        ),
    ],
)
def test_calculated_decimal_overflow_is_rejected_before_sale_insert(
    client,
    monkeypatch,
    products,
    items,
    amount_paid,
):
    authorize_role("staff")
    state = install_checkout_database(monkeypatch, products)

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": items,
            "amount_paid": amount_paid,
            "payment_method": "cash",
        },
    )

    assert response.status_code == 422
    assert "supported database range" in response.json()["detail"]
    assert state["commit_calls"] == 0
    assert state["rollback_calls"] == 1
    assert state["pending_sales"] == []
    assert state["pending_sale_details"] == []
    assert state["pending_inventory_logs"] == []


def test_database_failure_rolls_back_and_hides_internal_details(
    client,
    monkeypatch,
    caplog,
):
    authorize_role("admin")
    internal_error = "private database host and SQL statement"
    state = install_checkout_database(
        monkeypatch,
        {7: product_record()},
        fail_on="inventory_logs",
        internal_error=internal_error,
    )

    response = client.post(
        "/api/admin/checkout",
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.50",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Checkout service unavailable."}
    assert internal_error not in response.text
    assert internal_error not in caplog.text
    assert state["commit_calls"] == 0
    assert state["rollback_calls"] == 1
    assert state["products"][7]["stock_quantity"] == Decimal("10.00")
    assert state["pending_sales"] == []
    assert state["pending_sale_details"] == []
    assert state["pending_inventory_logs"] == []


def test_connection_close_failure_after_commit_keeps_success_response(
    client,
    monkeypatch,
    caplog,
):
    authorize_role("staff")
    internal_error = "private connection close detail"
    state = {
        "commit_calls": 0,
        "rollback_calls": 0,
        "close_calls": 0,
    }

    class FakeCursor:
        lastrowid = 501
        rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            normalized_query = " ".join(query.split())
            if normalized_query.startswith("SELECT") and "FROM products AS p" in normalized_query:
                self.row = product_record()
            elif normalized_query.startswith("INSERT INTO"):
                return
            elif normalized_query.startswith("UPDATE products"):
                return
            else:
                raise AssertionError(f"Unexpected checkout query: {normalized_query}")

        def fetchone(self):
            return self.row

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

        def begin(self):
            pass

        def commit(self):
            state["commit_calls"] += 1

        def rollback(self):
            state["rollback_calls"] += 1

        def close(self):
            state["close_calls"] += 1
            raise RuntimeError(internal_error)

    monkeypatch.setattr(database.pymysql, "connect", lambda **kwargs: FakeConnection())

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.50",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 201
    assert response.json()["success"] is True
    assert state == {
        "commit_calls": 1,
        "rollback_calls": 0,
        "close_calls": 1,
    }
    assert "Database connection close failed" in caplog.text
    assert internal_error not in caplog.text


def test_duplicate_receipt_number_is_retried(client, monkeypatch):
    authorize_role("staff")
    state = install_checkout_database(
        monkeypatch,
        {7: product_record()},
        receipt_conflicts=1,
    )
    receipts = iter(["SS-20261208-AAAAAAAA", "SS-20261208-BBBBBBBB"])
    monkeypatch.setattr(checkout, "_generate_receipt_number", lambda: next(receipts))

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.50",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 201
    assert state["receipt_attempts"] == [
        "SS-20261208-AAAAAAAA",
        "SS-20261208-BBBBBBBB",
    ]
    assert response.json()["sale"]["receipt_number"] == "SS-20261208-BBBBBBBB"


def test_duplicate_inventory_request_token_is_retried(client, monkeypatch):
    authorize_role("staff")
    state = install_checkout_database(
        monkeypatch,
        {7: product_record()},
        request_token_conflicts=1,
    )
    tokens = iter(["a" * 32, "b" * 32])
    monkeypatch.setattr(checkout, "_generate_request_token", lambda: next(tokens))

    response = client.post(
        "/api/staff/checkout",
        json={
            "items": [{"product_id": 7, "quantity": "1"}],
            "amount_paid": "12.50",
            "payment_method": "cash",
        },
    )

    assert response.status_code == 201
    assert state["inventory_logs"][0][7] == "b" * 32
    assert len(state["inventory_logs"][0][7]) == 32
