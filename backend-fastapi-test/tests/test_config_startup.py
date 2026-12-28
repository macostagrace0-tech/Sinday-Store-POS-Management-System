import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest


BACKEND_ROOT = Path(__file__).resolve().parents[1]
DATABASE_ENVIRONMENT = {
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "3306",
    "DB_NAME": "sinday_store_pos_test",
    "DB_USER": "sinday_fastapi_test",
    "DB_PASSWORD": "isolated-test-placeholder",
}
VALID_ENVIRONMENT = {
    **DATABASE_ENVIRONMENT,
    "JWT_SECRET_KEY": secrets.token_urlsafe(48),
}
CONFIG_ENVIRONMENT_KEYS = (
    *DATABASE_ENVIRONMENT,
    "JWT_SECRET_KEY",
    "PHP_BRIDGE_URL",
    "FASTAPI_PHP_BRIDGE_SECRET",
    "PHP_BRIDGE_TIMEOUT_SECONDS",
    "JWT_ISSUER",
    "JWT_AUDIENCE",
    "JWT_ACCESS_TOKEN_MINUTES",
    "JWT_REFRESH_TOKEN_DAYS",
)
STARTUP_CHECK = """
import pymysql

def refuse_database_connection(*args, **kwargs):
    raise AssertionError("Database connection must not be attempted.")

pymysql.connect = refuse_database_connection

try:
    import app.main
except RuntimeError as error:
    message = str(error)
    if message == EXPECTED_CONFIGURATION_ERROR:
        print("EXPECTED_CONFIGURATION_ERROR")
    else:
        print("UNEXPECTED_CONFIGURATION_ERROR")
        raise SystemExit(2)
else:
    print("UNEXPECTED_STARTUP_SUCCESS")
    raise SystemExit(1)
"""


def run_startup_check(environment: dict[str, str], expected_error: str):
    child_environment = os.environ.copy()
    for key in CONFIG_ENVIRONMENT_KEYS:
        child_environment.pop(key, None)
    child_environment.update(environment)

    check_code = STARTUP_CHECK.replace(
        "EXPECTED_CONFIGURATION_ERROR",
        repr(expected_error),
        1,
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", check_code],
        cwd=BACKEND_ROOT,
        env=child_environment,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        (variable, None)
        for variable in DATABASE_ENVIRONMENT
    ]
    + [
        (variable, "")
        for variable in DATABASE_ENVIRONMENT
    ],
)
def test_missing_or_blank_required_database_settings_fail_at_startup(
    variable,
    value,
):
    environment = VALID_ENVIRONMENT.copy()
    if value is None:
        environment.pop(variable)
    else:
        environment[variable] = value

    result = run_startup_check(
        environment,
        "Required test database configuration is missing or invalid.",
    )

    assert result.returncode == 0
    assert result.stdout.strip() == "EXPECTED_CONFIGURATION_ERROR"
    assert "isolated-test-placeholder" not in result.stdout + result.stderr


def test_production_database_name_is_rejected_at_startup():
    environment = VALID_ENVIRONMENT.copy()
    environment["DB_NAME"] = "sinday_store_pos"

    result = run_startup_check(
        environment,
        "Test database configuration must target the isolated local database.",
    )

    assert result.returncode == 0
    assert result.stdout.strip() == "EXPECTED_CONFIGURATION_ERROR"
    assert "isolated-test-placeholder" not in result.stdout + result.stderr


@pytest.mark.parametrize("value", [None, "", "short"])
def test_missing_or_weak_jwt_secret_fails_at_startup(value):
    environment = VALID_ENVIRONMENT.copy()
    if value is None:
        environment.pop("JWT_SECRET_KEY")
    else:
        environment["JWT_SECRET_KEY"] = value

    result = run_startup_check(
        environment,
        "JWT signing configuration is missing or invalid.",
    )

    assert result.returncode == 0
    assert result.stdout.strip() == "EXPECTED_CONFIGURATION_ERROR"
    if value:
        assert value not in (result.stdout + result.stderr)


@pytest.mark.parametrize("value", ["0", "91", "invalid"])
def test_invalid_refresh_token_expiration_fails_at_startup(value):
    environment = VALID_ENVIRONMENT.copy()
    environment["JWT_REFRESH_TOKEN_DAYS"] = value

    result = run_startup_check(
        environment,
        "JWT signing configuration is missing or invalid.",
    )

    assert result.returncode == 0
    assert result.stdout.strip() == "EXPECTED_CONFIGURATION_ERROR"


def test_api_upload_volume_is_isolated_from_project_php_uploads():
    compose_file = (BACKEND_ROOT / "compose.yaml").read_text(encoding="utf-8")

    assert '"./uploads:/app/uploads"' in compose_file
    assert '"../uploads:/app/uploads"' not in compose_file
