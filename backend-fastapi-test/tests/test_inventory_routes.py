from contextlib import contextmanager, nullcontext

import pymysql
import pytest
from fastapi.testclient import TestClient

from app.api.routes import inventory
from app.core.auth import AuthenticatedUser, require_staff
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


def authorize_staff():
    app.dependency_overrides[require_staff] = lambda: AuthenticatedUser(
        user_id=23,
        role="staff",
    )


def install_inventory_database(monkeypatch, rows):
    state = {}

    class FakeCursor:
        def execute(self, query, params):
            state["query"] = query
            state["params"] = params

        def fetchall(self):
            return rows

    class FakeConnection:
        def cursor(self):
            return nullcontext(FakeCursor())

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(inventory, "database_connection", database_connection)
    return state


def test_staff_inventory_requires_staff_session(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Unauthenticated requests must not access the database.")

    monkeypatch.setattr(
        inventory,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.get("/api/staff/inventory")

    assert response.status_code == 401


def test_staff_inventory_rejects_admin_only_session(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Unauthorized requests must not access the database.")

    monkeypatch.setattr(
        inventory,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.get(
        "/api/staff/inventory",
        headers={"Cookie": "SINDAY_ADMIN_SESSION=opaque-test-session"},
    )

    assert response.status_code == 401


def test_staff_can_retrieve_safe_inventory_fields_and_filtering_sql(
    client,
    monkeypatch,
):
    authorize_staff()
    state = install_inventory_database(
        monkeypatch,
        [
            {
                "product_id": 7,
                "product_code": "SSP001",
                "product_name": "Apple",
                "category_id": 2,
                "category_name": "Produce",
                "description": "Fresh apple",
                "selling_price": 12.5,
                "stock_quantity": 8,
                "unit": "piece",
                "low_stock_threshold": 3,
                "product_image": "uploads/products/apple.jpg",
                "cost_price": 5.0,
                "total_cost": 40.0,
                "total_sales": 100.0,
                "potential_profit": 60.0,
            },
            {
                "product_id": 8,
                "product_code": "SSP002",
                "product_name": "Uncategorized Item",
                "category_id": None,
                "category_name": None,
                "description": None,
                "selling_price": 4.25,
                "stock_quantity": 2,
                "unit": "piece",
                "low_stock_threshold": 1,
                "product_image": None,
            },
        ],
    )

    response = client.get("/api/staff/inventory")

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "products": [
            {
                "product_id": 7,
                "product_code": "SSP001",
                "product_name": "Apple",
                "category_id": 2,
                "category_name": "Produce",
                "description": "Fresh apple",
                "selling_price": 12.5,
                "stock_quantity": 8,
                "unit": "piece",
                "low_stock_threshold": 3,
                "product_image": "uploads/products/apple.jpg",
            },
            {
                "product_id": 8,
                "product_code": "SSP002",
                "product_name": "Uncategorized Item",
                "category_id": None,
                "category_name": "Uncategorized",
                "description": None,
                "selling_price": 4.25,
                "stock_quantity": 2,
                "unit": "piece",
                "low_stock_threshold": 1,
                "product_image": None,
            },
        ],
    }

    product_fields = set(response.json()["products"][0])
    assert product_fields.isdisjoint(
        {"cost_price", "total_cost", "total_sales", "potential_profit"}
    )

    normalized_query = " ".join(state["query"].split())
    assert "LEFT JOIN categories AS c" in normalized_query
    assert "p.category_id = c.category_id" in normalized_query
    assert "p.product_status = %s" in normalized_query
    assert "LOWER(TRIM(c.category_name)) <> %s" in normalized_query
    assert "c.category_id IS NULL" in normalized_query
    assert "ORDER BY p.product_name ASC" in normalized_query
    assert state["params"] == ("active", "grocery")


def test_restored_active_condiments_product_appears_in_staff_inventory(
    client,
    monkeypatch,
):
    authorize_staff()
    state = install_inventory_database(
        monkeypatch,
        [
            {
                "product_id": 68,
                "product_code": "SSP068",
                "product_name": "Test Product Edited",
                "category_id": 8,
                "category_name": "Condiments",
                "description": "Restored test product",
                "selling_price": 12.5,
                "stock_quantity": 4,
                "unit": "pcs",
                "low_stock_threshold": 3,
                "product_image": None,
            },
        ],
    )

    response = client.get("/api/staff/inventory")

    assert response.status_code == 200
    assert response.json()["products"] == [
        {
            "product_id": 68,
            "product_code": "SSP068",
            "product_name": "Test Product Edited",
            "category_id": 8,
            "category_name": "Condiments",
            "description": "Restored test product",
            "selling_price": 12.5,
            "stock_quantity": 4,
            "unit": "pcs",
            "low_stock_threshold": 3,
            "product_image": None,
        },
    ]
    returned_fields = set(response.json()["products"][0])
    assert returned_fields.isdisjoint(
        {"cost_price", "total_cost", "total_sales", "potential_profit"}
    )
    assert state["params"] == ("active", "grocery")


def test_staff_inventory_returns_empty_product_list(client, monkeypatch):
    authorize_staff()
    install_inventory_database(monkeypatch, [])

    response = client.get("/api/staff/inventory")

    assert response.status_code == 200
    assert response.json() == {"success": True, "products": []}


def test_staff_inventory_hides_database_failure_details(
    client,
    monkeypatch,
    caplog,
):
    authorize_staff()
    internal_error = "private database host and query details"

    class UnavailableConnection:
        def cursor(self):
            raise pymysql.OperationalError(internal_error)

    def unavailable_database():
        return nullcontext(UnavailableConnection())

    monkeypatch.setattr(inventory, "database_connection", unavailable_database)

    response = client.get("/api/staff/inventory")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Inventory service unavailable.",
    }
    assert internal_error not in response.text
    assert internal_error not in caplog.text
