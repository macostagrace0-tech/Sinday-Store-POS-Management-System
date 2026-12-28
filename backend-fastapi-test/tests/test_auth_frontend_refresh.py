from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def read_frontend_file(relative_path):
    return (REPOSITORY_ROOT / relative_path).read_text(encoding="utf-8")


def assert_credentials_near(source, endpoint, credentials):
    endpoint_index = source.index(endpoint)
    request = source[max(0, endpoint_index - 100) : endpoint_index + 400]
    assert f"credentials: {credentials}" in request


def test_admin_and_staff_clients_refresh_and_logout_with_separate_roles():
    admin_auth = read_frontend_file("ADMIN/js/auth.js")
    staff_auth = read_frontend_file("USER/js/auth.js")
    admin_inventory = read_frontend_file("ADMIN/js/inventory.js")
    staff_api = read_frontend_file("USER/js/staff-api.js")

    assert "/api/auth/admin/logout" in admin_auth
    assert "/api/auth/staff/logout" in staff_auth
    assert "/api/auth/admin/refresh" in admin_inventory
    assert "/api/auth/staff/refresh" in staff_api
    assert "http://localhost:8012" in admin_auth
    assert "http://localhost:8012" in staff_auth


def test_admin_and_staff_access_tokens_use_separate_session_storage_keys():
    admin_auth = read_frontend_file("ADMIN/js/auth.js")
    admin_inventory = read_frontend_file("ADMIN/js/inventory.js")
    staff_auth = read_frontend_file("USER/js/auth.js")
    staff_inventory = read_frontend_file("USER/js/inventory.js")
    staff_pos = read_frontend_file("USER/pages/pos.html")
    staff_api = read_frontend_file("USER/js/staff-api.js")
    staff_badge = read_frontend_file("USER/js/notification-badge.js")
    staff_notifications = read_frontend_file("USER/pages/notification.html")

    admin_sources = (admin_auth, admin_inventory)
    staff_sources = (
        staff_auth,
        staff_inventory,
        staff_pos,
        staff_api,
    )
    staff_storage_sources = (staff_auth, staff_pos, staff_api)

    assert all('"sinday-admin-token"' in source for source in admin_sources)
    assert all('"sinday-admin-user"' in source for source in admin_sources)
    assert all("sinday-store-token" not in source for source in admin_sources)
    assert all("sinday-admin-token" not in source for source in staff_sources)
    assert all("sinday-staff-token" in source for source in staff_storage_sources)
    assert all("sinday-staff-user" in source for source in staff_storage_sources)


def test_protected_bearer_requests_omit_ambient_php_session_cookies():
    admin_auth = read_frontend_file("ADMIN/js/auth.js")
    staff_auth = read_frontend_file("USER/js/auth.js")
    admin_inventory = read_frontend_file("ADMIN/js/inventory.js")
    staff_inventory = read_frontend_file("USER/js/inventory.js")
    staff_pos = read_frontend_file("USER/pages/pos.html")
    staff_api = read_frontend_file("USER/js/staff-api.js")
    staff_badge = read_frontend_file("USER/js/notification-badge.js")
    staff_notifications = read_frontend_file("USER/pages/notification.html")

    assert "/api/admin/me" in admin_auth
    assert 'credentials: "omit"' in admin_auth[
        admin_auth.index("/api/admin/me") : admin_auth.index("/api/admin/me") + 300
    ]
    assert "/api/staff/me" in staff_auth
    assert 'credentials: "omit"' in staff_auth[
        staff_auth.index("/api/staff/me") : staff_auth.index("/api/staff/me") + 300
    ]
    assert 'credentials: "omit"' in admin_inventory
    assert 'credentials: "omit"' in staff_api
    assert "window.sindayStaffApiFetch" in staff_inventory
    assert "window.sindayStaffApiFetch" in staff_pos
    assert "window.sindayStaffApiFetch" in staff_badge
    assert "window.sindayStaffApiFetch" in staff_notifications
    assert "loadProducts();" in staff_pos
    assert "requireLogin()" not in staff_pos
    assert "user_inventory.php" not in staff_badge
    assert "user_inventory.php" not in staff_notifications


def test_login_refresh_and_logout_keep_refresh_cookie_credentials():
    admin_auth = read_frontend_file("ADMIN/js/auth.js")
    staff_auth = read_frontend_file("USER/js/auth.js")
    admin_inventory = read_frontend_file("ADMIN/js/inventory.js")
    staff_api = read_frontend_file("USER/js/staff-api.js")

    for source, logout_endpoint in (
        (admin_auth, "/api/auth/admin/logout"),
        (staff_auth, "/api/auth/staff/logout"),
    ):
        assert_credentials_near(source, "/api/auth/token", '"include"')
        assert_credentials_near(source, logout_endpoint, '"include"')

    for source, endpoint, credentials in (
        (admin_inventory, "/api/auth/admin/refresh", '"include"'),
        (staff_api, "/api/auth/staff/refresh", '"include"'),
    ):
        assert_credentials_near(source, endpoint, credentials)


def test_login_forms_do_not_put_credentials_in_get_urls_and_signup_is_disabled():
    for role in ("ADMIN", "USER"):
        login_page = read_frontend_file(f"{role}/pages/login.html")
        signup_page = read_frontend_file(f"{role}/pages/signup.html")

        assert '<form id="loginForm" method="post">' in login_page
        assert '<form id="signupForm" method="post">' in signup_page
        assert (
            "document.getElementById('signupForm').addEventListener('submit'"
            in signup_page
        )
        assert "event.preventDefault();" in signup_page
        assert "Account creation is unavailable in this isolated test environment." in signup_page

