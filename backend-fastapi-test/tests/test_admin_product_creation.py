from contextlib import contextmanager
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import re

import pymysql
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.routes import admin_products
from app.core.auth import AuthenticatedUser, require_admin
from app.main import app

VALID_FIELDS = {
    "product_name": "Test Product",
    "category_id": "4",
    "selling_price": "12.35",
    "cost_price": "2.10",
    "stock_quantity": "4.25",
    "unit": "packs",
}
LOCAL_ORIGIN = {"Origin": "http://localhost"}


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


def install_database(
    monkeypatch,
    category=None,
    duplicate_attempts=0,
    fail_on_insert=None,
    fail_on_commit=None,
):
    state = {
        "queries": [],
        "parameters": [],
        "insert_parameters": [],
        "closed_cursors": 0,
        "connection_closed": False,
        "commits": 0,
        "commit_attempts": 0,
        "rollbacks": 0,
        "duplicate_attempts": duplicate_attempts,
    }

    class FakeCursor:
        lastrowid = 321

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            _ = (exc_type, exc_value, traceback)
            state["closed_cursors"] += 1
            return False

        def execute(self, query, parameters):
            state["queries"].append(query)
            state["parameters"].append(parameters)
            if "INSERT INTO products" not in query:
                return

            state["insert_parameters"].append(parameters)
            if state["duplicate_attempts"]:
                state["duplicate_attempts"] -= 1
                raise pymysql.err.IntegrityError(1062, "duplicate product code")
            if fail_on_insert:
                if isinstance(fail_on_insert, BaseException):
                    raise fail_on_insert
                raise pymysql.err.OperationalError(fail_on_insert)

        def fetchone(self):
            return category

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

        def commit(self):
            state["commit_attempts"] += 1
            state["commits"] += 1
            if fail_on_commit:
                if isinstance(fail_on_commit, BaseException):
                    raise fail_on_commit
                raise pymysql.err.OperationalError(fail_on_commit)

        def rollback(self):
            state["rollbacks"] += 1

        def close(self):
            state["connection_closed"] = True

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

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        database_connection,
    )
    return state


def make_image_bytes(image_format="PNG"):
    output = BytesIO()
    Image.new("RGB", (3, 2), color=(12, 34, 56)).save(output, format=image_format)
    return output.getvalue()


def test_admin_can_create_product_with_decimal_stock_and_no_image(
    client,
    monkeypatch,
):
    authorize_admin()
    state = install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["success"] is True
    assert payload["message"] == "Product created successfully."
    assert payload["product_id"] == 321
    assert re.fullmatch(r"SSP\d{12}\d{3}", payload["product_code"])
    query = " ".join(state["queries"][1].split())
    assert "INSERT INTO products" in query
    assert "'active'" in query
    assert "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', %s)" in query
    assert state["parameters"][0] == (4,)
    insert_values = state["insert_parameters"][0]
    assert insert_values[1:4] == ("Test Product", 4, "")
    assert insert_values[4:9] == (
        Decimal("2.10"),
        Decimal("12.35"),
        Decimal("4.25"),
        "packs",
        Decimal("30.00"),
    )
    assert insert_values[9] is None
    assert state["commits"] == 1
    assert state["rollbacks"] == 0
    assert state["closed_cursors"] == 1
    assert state["connection_closed"] is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("product_name", "   "),
        ("product_name", "x" * 151),
        ("category_id", "0"),
        ("category_id", "not-an-integer"),
        ("selling_price", "0"),
        ("selling_price", "NaN"),
        ("selling_price", "100000000.00"),
        ("cost_price", "-0.01"),
        ("stock_quantity", "-0.01"),
        ("stock_quantity", "1.234"),
        ("unit", " "),
        ("unit", "u" * 31),
    ],
)
def test_invalid_product_fields_are_rejected_without_database_access(
    client,
    monkeypatch,
    field,
    value,
):
    authorize_admin()

    def unexpected_database_connection():
        pytest.fail("Invalid form fields must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )
    fields = {**VALID_FIELDS, field: value}

    response = client.post(
        "/api/admin/products",
        data=fields,
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 422


def test_missing_authentication_is_rejected_before_database_access(
    client,
    monkeypatch,
):
    def unexpected_database_connection():
        pytest.fail("Unauthenticated requests must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 401


def test_staff_session_is_rejected(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("Staff requests must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers={
            **LOCAL_ORIGIN,
            "Cookie": "SINDAY_STAFF_SESSION=test-only-session",
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("category", "expected_detail"),
    [
        (None, "Invalid category."),
        (
            {"category_id": 4, "category_name": "  gRoCeRy  "},
            "Grocery category is not allowed.",
        ),
    ],
)
def test_invalid_or_grocery_categories_are_rejected(
    client,
    monkeypatch,
    category,
    expected_detail,
):
    authorize_admin()
    state = install_database(monkeypatch, category=category)

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == expected_detail
    assert not state["insert_parameters"]
    assert state["commits"] == 0


def test_product_code_collision_is_rolled_back_and_retried(
    client,
    monkeypatch,
):
    authorize_admin()
    state = install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
        duplicate_attempts=1,
    )
    generated_codes = iter(["SSP251206234501001", "SSP251206234501002"])
    monkeypatch.setattr(
        admin_products,
        "_generate_product_code",
        lambda: next(generated_codes),
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 201
    assert response.json()["product_code"] == "SSP251206234501002"
    assert [values[0] for values in state["insert_parameters"]] == [
        "SSP251206234501001",
        "SSP251206234501002",
    ]
    assert state["rollbacks"] == 1
    assert state["commits"] == 1


def test_repeated_product_code_collisions_fail_safely(client, monkeypatch):
    authorize_admin()
    state = install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
        duplicate_attempts=admin_products.MAX_PRODUCT_CODE_ATTEMPTS,
    )
    generated_codes = iter(
        f"SSP251206234501{attempt:03d}"
        for attempt in range(admin_products.MAX_PRODUCT_CODE_ATTEMPTS)
    )
    monkeypatch.setattr(
        admin_products,
        "_generate_product_code",
        lambda: next(generated_codes),
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Product service unavailable."}
    assert len(state["insert_parameters"]) == admin_products.MAX_PRODUCT_CODE_ATTEMPTS
    assert state["rollbacks"] == admin_products.MAX_PRODUCT_CODE_ATTEMPTS + 1
    assert state["commits"] == 0


@pytest.mark.parametrize(
    ("filename", "content", "content_type"),
    [
        ("photo.png", b"not an image", "image/png"),
        ("photo.png", make_image_bytes(), "application/octet-stream"),
    ],
)
def test_invalid_or_mismatched_images_are_rejected(
    client,
    monkeypatch,
    filename,
    content,
    content_type,
):
    authorize_admin()

    def unexpected_database_connection():
        pytest.fail("Invalid images must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        files={"product_image": (filename, content, content_type)},
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Invalid image upload."


def test_oversized_image_is_rejected(client, monkeypatch):
    authorize_admin()

    def unexpected_database_connection():
        pytest.fail("Oversized images must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        files={
            "product_image": (
                "large.png",
                b"x" * (admin_products.MAX_IMAGE_BYTES + 1),
                "image/png",
            )
        },
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("image_format", "content_type", "extension"),
    [
        ("JPEG", "image/jpeg", ".jpg"),
        ("PNG", "image/png", ".png"),
        ("WEBP", "image/webp", ".webp"),
    ],
)
def test_uploaded_image_is_reencoded_and_uses_a_safe_generated_path(
    client,
    monkeypatch,
    tmp_path,
    image_format,
    content_type,
    extension,
):
    authorize_admin()
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)
    state = install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        files={
            "product_image": (
                "../../evil.php",
                make_image_bytes(image_format),
                content_type,
            )
        },
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 201
    stored_relative_path = state["insert_parameters"][0][9]
    assert stored_relative_path.startswith("uploads/products/")
    assert stored_relative_path.endswith(extension)
    assert ".." not in Path(stored_relative_path).parts
    stored_path = tmp_path / Path(stored_relative_path)
    assert stored_path.is_file()
    assert stored_path.name != "evil.php"
    assert state["commits"] == 1
    with Image.open(stored_path) as stored_image:
        assert stored_image.format == image_format
        assert stored_image.size == (3, 2)


def test_unexpected_precommit_exception_cleans_uploaded_image(
    client,
    monkeypatch,
    tmp_path,
    caplog,
):
    authorize_admin()
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)
    unexpected_error = RuntimeError("internal test failure")
    state = install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
        fail_on_insert=unexpected_error,
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        files={
            "product_image": (
                "photo.png",
                make_image_bytes(),
                "image/png",
            )
        },
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Product service unavailable."}
    assert str(unexpected_error) not in response.text
    assert str(unexpected_error) not in caplog.text
    assert "Unexpected Admin product creation failure." in caplog.text
    relative_path = state["insert_parameters"][0][9]
    assert not (tmp_path / Path(relative_path)).exists()
    assert state["rollbacks"] == 1


def test_commit_error_preserves_image_and_reports_unknown_outcome(
    client,
    monkeypatch,
    tmp_path,
    caplog,
):
    authorize_admin()
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)
    internal_error = "private database connection detail"
    state = install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
        fail_on_commit=RuntimeError(internal_error),
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        files={
            "product_image": (
                "photo.png",
                make_image_bytes(),
                "image/png",
            )
        },
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Product service unavailable."}
    assert internal_error not in response.text
    assert internal_error not in caplog.text
    assert "outcome is unknown" in caplog.text
    assert "product_code=" in caplog.text
    relative_path = state["insert_parameters"][0][9]
    assert (tmp_path / Path(relative_path)).is_file()
    assert state["commit_attempts"] == 1


def test_database_failure_hides_details_and_removes_uploaded_file(
    client,
    monkeypatch,
    tmp_path,
    caplog,
):
    authorize_admin()
    monkeypatch.setattr(admin_products, "BACKEND_ROOT", tmp_path)
    secret_error = "private-host.internal SQL and credentials"
    state = install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
        fail_on_insert=secret_error,
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        files={
            "product_image": (
                "photo.png",
                make_image_bytes(),
                "image/png",
            )
        },
        headers=LOCAL_ORIGIN,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Product service unavailable."}
    assert secret_error not in response.text
    assert secret_error not in caplog.text
    relative_path = state["insert_parameters"][0][9]
    assert not (tmp_path / Path(relative_path)).exists()
    assert state["rollbacks"] == 1
    assert state["commits"] == 0
    assert state["connection_closed"] is True


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://attacker.example"},
        {
            "Origin": "http://localhost",
            "Sec-Fetch-Site": "cross-site",
        },
    ],
)
def test_cross_site_or_originless_posts_are_rejected(
    client,
    monkeypatch,
    headers,
):
    authorize_admin()

    def unexpected_database_connection():
        pytest.fail("CSRF-rejected requests must not access the database.")

    monkeypatch.setattr(
        admin_products,
        "database_connection",
        unexpected_database_connection,
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers=headers,
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Cross-site request rejected."}


def test_trusted_referer_can_protect_clients_without_origin(
    client,
    monkeypatch,
):
    authorize_admin()
    install_database(
        monkeypatch,
        category={"category_id": 4, "category_name": "Produce"},
    )

    response = client.post(
        "/api/admin/products",
        data=VALID_FIELDS,
        headers={"Referer": "http://localhost/ADMIN/pages/inventory.html"},
    )

    assert response.status_code == 201


def test_admin_products_preflight_allows_post_with_credentials(client):
    response = client.options(
        "/api/admin/products",
        headers={
            "Origin": "http://localhost",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost"
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "POST" in response.headers["access-control-allow-methods"]
