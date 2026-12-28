from contextlib import contextmanager, nullcontext
from decimal import Decimal

import pymysql
import pytest
from fastapi.testclient import TestClient

from app.api.routes import admin_products
from app.core.auth import AuthenticatedUser, require_admin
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


def authorize_admin():
    app.dependency_overrides[require_admin] = lambda: AuthenticatedUser(
        user_id=17,
        role="admin",
    )


def install_admin_database(
    monkeypatch,
    categories,
    products,
    fail_on=None,
):
    state = {
        "queries": [],
        "parameters": [],
        "closed_cursors": 0,
        "connection_closed": False,
    }

    class FakeCursor:
        def __init__(self, rows):
            self.rows = rows

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            state["closed_cursors"] += 1
            return False

        def execute(self, query, parameters):
            state["queries"].append(query)
            state["parameters"].append(parameters)
            if fail_on and f"FROM {fail_on}" in query:
                raise pymysql.OperationalError(
                    "private database details and SQL"
                )

        def fetchall(self):
            return self.rows

    class FakeConnection:
        def __init__(self):
            self.cursor_count = 0

        def cursor(self):
            rows = categories if self.cursor_count == 0 else products
            self.cursor_count += 1
            return FakeCursor(rows)

        def close(self):
            state["connection_closed"] = True

    @contextmanager
    def database_connection():
        connection = FakeConnection()
        try:
            yield connection
        finally:
            connection.close()

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        database_connection,
    )
    return state


def test_admin_products_requires_authentication(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Unauthenticated requests must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.get("/api/admin/products")

    assert response.status_code == 401


def test_admin_product_image_requires_authentication(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Unauthenticated requests must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.get("/api/admin/products/7/image")

    assert response.status_code == 401


def test_admin_product_image_serves_only_a_stored_product_upload(
    client,
    monkeypatch,
    tmp_path,
):
    authorize_admin()
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)
    image_path = tmp_path / "uploads" / "products" / "apple.jpg"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"test product image")

    class FakeCursor:
        def execute(self, query, parameters):
            assert "product_status = 'active'" in query
            assert parameters == (7,)

        def fetchone(self):
            return {"product_image": "uploads/products/apple.jpg"}

    class FakeConnection:
        def cursor(self):
            return nullcontext(FakeCursor())

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        database_connection,
    )

    response = client.get("/api/admin/products/7/image")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content == b"test product image"


def test_stored_product_image_path_resolves_under_backend_root(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)
    image_path = tmp_path / "uploads" / "products" / "apple.jpg"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"test product image")

    resolved_path = admin_products._stored_product_image_file(
        "uploads/products/apple.jpg"
    )

    assert resolved_path == image_path.resolve()
    assert resolved_path.is_file()


@pytest.mark.parametrize(
    "stored_path",
    [
        "../outside.jpg",
        "uploads/../outside.jpg",
        "uploads/products/../../outside.jpg",
        "uploads/products/nested/apple.jpg",
        "C:/outside.jpg",
    ],
)
def test_stored_product_image_path_rejects_paths_outside_upload_directory(
    tmp_path,
    monkeypatch,
    stored_path,
):
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)

    assert admin_products._stored_product_image_file(stored_path) is None


def test_admin_product_image_returns_404_when_stored_file_is_missing(
    client,
    monkeypatch,
    tmp_path,
):
    authorize_admin()
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)

    class FakeCursor:
        def execute(self, query, parameters):
            assert "product_status = 'active'" in query
            assert parameters == (36,)

        def fetchone(self):
            return {"product_image": "uploads/products/missing.png"}

    class FakeConnection:
        def cursor(self):
            return nullcontext(FakeCursor())

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        database_connection,
    )

    response = client.get("/api/admin/products/36/image")

    assert response.status_code == 404
    assert response.json() == {"detail": "Product image not found."}


def test_admin_product_update_accepts_the_product_form_fields(
    client,
    monkeypatch,
):
    authorize_admin()
    state = {"fetchone_calls": 0, "updated_values": None, "committed": False}

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            if "UPDATE products" in query:
                state["updated_values"] = parameters

        def fetchone(self):
            state["fetchone_calls"] += 1
            if state["fetchone_calls"] == 1:
                return {"product_image": None}
            return {"category_id": 4, "category_name": "Produce"}

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

        def commit(self):
            state["committed"] = True

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        database_connection,
    )

    response = client.put(
        "/api/admin/products/7",
        data={
            "product_name": "Updated Apple",
            "category_id": "4",
            "selling_price": "12.50",
            "cost_price": "5.25",
            "stock_quantity": "8",
            "unit": "pcs",
        },
        headers={"Origin": "http://localhost"},
    )

    assert response.status_code == 200
    assert response.json()["product_id"] == 7
    assert state["updated_values"] == (
        "Updated Apple",
        4,
        Decimal("5.25"),
        Decimal("12.50"),
        Decimal("8"),
        "pcs",
        None,
        7,
    )
    assert state["committed"] is True


@pytest.mark.parametrize(
    ("method", "path", "expected_status_condition"),
    [
        ("DELETE", "/api/admin/products/7", "product_status = 'inactive'"),
        ("POST", "/api/admin/products/7/restore", "product_status = 'active'"),
    ],
)
def test_admin_product_delete_and_restore_routes(
    client,
    monkeypatch,
    method,
    path,
    expected_status_condition,
):
    authorize_admin()
    state = {"query": None, "parameters": None, "committed": False}

    class FakeCursor:
        rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            return False

        def execute(self, query, parameters):
            state["query"] = query
            state["parameters"] = parameters

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

        def commit(self):
            state["committed"] = True

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        database_connection,
    )

    response = client.request(
        method,
        path,
        headers={"Origin": "http://localhost"},
    )

    assert response.status_code == 200
    assert response.json()["product_id"] == 7
    assert expected_status_condition in state["query"]
    assert state["parameters"] == (7,)
    assert state["committed"] is True


def test_products_api_preflight_allows_required_authenticated_methods(client):
    response = client.options(
        "/api/admin/products/7",
        headers={
            "Origin": "http://localhost",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost"
    assert "PUT" in response.headers["access-control-allow-methods"]
    allowed_headers = response.headers["access-control-allow-headers"].lower()
    assert "authorization" in allowed_headers
    assert "content-type" in allowed_headers


def test_admin_products_rejects_staff_session(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Staff requests must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.get(
        "/api/admin/products",
        headers={"Cookie": "SINDAY_STAFF_SESSION=opaque-test-session"},
    )

    assert response.status_code == 401


def test_admin_products_returns_active_and_inactive_products_and_categories(
    client,
    monkeypatch,
):
    authorize_admin()
    state = install_admin_database(
        monkeypatch,
        categories=[
            {"category_id": 2, "category_name": "Produce"},
        ],
        products=[
            {
                "product_id": 7,
                "product_code": "SSP001",
                "product_name": "Apple",
                "category_id": 2,
                "category_name": "Produce",
                "description": "Fresh apple",
                "cost_price": Decimal("5.25"),
                "selling_price": Decimal("12.50"),
                "stock_quantity": Decimal("8"),
                "total_cost": Decimal("42.00"),
                "total_sales": Decimal("100.00"),
                "potential_profit": Decimal("58.00"),
                "unit": "piece",
                "low_stock_threshold": 3,
                "product_image": "uploads/products/apple.jpg",
                "product_status": "active",
                "unexpected_test_field": "must not be returned",
            },
            {
                "product_id": 8,
                "product_code": "SSP002",
                "product_name": "Archived Item",
                "category_id": None,
                "category_name": None,
                "description": None,
                "cost_price": Decimal("2.00"),
                "selling_price": Decimal("4.00"),
                "stock_quantity": Decimal("0"),
                "total_cost": Decimal("0.00"),
                "total_sales": Decimal("0.00"),
                "potential_profit": Decimal("0.00"),
                "unit": "piece",
                "low_stock_threshold": 1,
                "product_image": None,
                "product_status": "inactive",
            },
        ],
    )

    response = client.get("/api/admin/products")

    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert payload["categories"] == [
        {"category_id": 2, "category_name": "Produce"},
    ]
    assert [product["product_id"] for product in payload["products"]] == [7]
    assert [product["product_id"] for product in payload["deletedProducts"]] == [8]
    assert payload["products"][0]["category_name"] == "Produce"
    assert payload["deletedProducts"][0]["category_name"] is None
    assert payload["products"][0]["cost_price"] == "5.25"
    assert payload["products"][0]["total_cost"] == "42.00"
    assert "unexpected_test_field" not in payload["products"][0]
    assert set(payload["products"][0]) == set(admin_products.ADMIN_PRODUCT_FIELDS)
    assert state["closed_cursors"] == 2
    assert state["connection_closed"] is True

    category_query = " ".join(state["queries"][0].split())
    product_query = " ".join(state["queries"][1].split())
    assert "LOWER(TRIM(category_name)) <> %s" in category_query
    assert "ORDER BY category_name ASC" in category_query
    assert "LEFT JOIN categories AS c" in product_query
    assert "p.category_id = c.category_id" in product_query
    assert "c.category_id IS NULL" in product_query
    assert "LOWER(TRIM(c.category_name)) <> %s" in product_query
    assert "ORDER BY p.product_name ASC" in product_query
    assert "p.product_status" in product_query
    assert "WHERE p.product_status" not in product_query
    assert state["parameters"] == [("grocery",), ("grocery",)]


def test_admin_products_returns_empty_lists(client, monkeypatch):
    authorize_admin()
    install_admin_database(monkeypatch, categories=[], products=[])

    response = client.get("/api/admin/products")

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "categories": [],
        "products": [],
        "deletedProducts": [],
    }


def test_admin_products_hides_database_failure_details(
    client,
    monkeypatch,
    caplog,
):
    authorize_admin()
    state = install_admin_database(
        monkeypatch,
        categories=[],
        products=[],
        fail_on="categories",
    )
    internal_error = "private database details and SQL"

    response = client.get("/api/admin/products")

    assert response.status_code == 503
    assert response.json() == {"detail": "Product service unavailable."}
    assert internal_error not in response.text
    assert internal_error not in caplog.text
    assert state["closed_cursors"] == 1
    assert state["connection_closed"] is True


def test_admin_product_response_does_not_change_staff_financial_field_filter(
    client,
    monkeypatch,
):
    from app.api.routes import inventory
    from app.core.auth import AuthenticatedUser, require_staff

    app.dependency_overrides.clear()
    app.dependency_overrides[require_staff] = lambda: AuthenticatedUser(
        user_id=23,
        role="staff",
    )

    class FakeCursor:
        def execute(self, query, parameters):
            assert "FROM products AS p" in query
            assert parameters == ("active", "grocery")

        def fetchall(self):
            return [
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
                    "product_image": None,
                },
            ]

    class FakeConnection:
        def cursor(self):
            return nullcontext(FakeCursor())

    @contextmanager
    def database_connection():
        yield FakeConnection()

    monkeypatch.setattr(inventory, "database_connection", database_connection)

    response = client.get("/api/staff/inventory")

    assert response.status_code == 200
    fields = set(response.json()["products"][0])
    assert fields.isdisjoint(
        {"cost_price", "total_cost", "total_sales", "potential_profit"}
    )
