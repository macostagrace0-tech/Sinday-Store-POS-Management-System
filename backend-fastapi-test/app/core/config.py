
import os
from dataclasses import dataclass


class ConfigurationError(RuntimeError):
    """Raised when the isolated test database configuration is unsafe."""


def _required_database_setting(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise ConfigurationError(
            "Required test database configuration is missing or invalid."
        )
    return value if name == "DB_PASSWORD" else value.strip()


@dataclass(frozen=True)
class Settings:
    database_host: str
    database_port: int
    database_name: str
    database_user: str
    database_password: str
    jwt_secret_key: str
    jwt_issuer: str
    jwt_audience: str
    jwt_access_token_minutes: int
    jwt_refresh_token_days: int
    php_bridge_url: str = os.getenv("PHP_BRIDGE_URL", "")
    php_bridge_secret: str = os.getenv("FASTAPI_PHP_BRIDGE_SECRET", "")
    php_bridge_timeout_seconds: float = float(
        os.getenv("PHP_BRIDGE_TIMEOUT_SECONDS", "3")
    )


def load_settings() -> Settings:
    database_host = _required_database_setting("DB_HOST")
    port_value = _required_database_setting("DB_PORT")
    database_name = _required_database_setting("DB_NAME")
    database_user = _required_database_setting("DB_USER")
    database_password = _required_database_setting("DB_PASSWORD")
    jwt_secret_key = os.getenv("JWT_SECRET_KEY", "")
    jwt_issuer = os.getenv("JWT_ISSUER", "sinday-store-ite315").strip()
    jwt_audience = os.getenv("JWT_AUDIENCE", "sinday-store-api").strip()
    jwt_expiry_value = os.getenv("JWT_ACCESS_TOKEN_MINUTES", "15")
    jwt_refresh_expiry_value = os.getenv("JWT_REFRESH_TOKEN_DAYS", "14")

    try:
        database_port = int(port_value)
    except ValueError:
        raise ConfigurationError(
            "Required test database configuration is missing or invalid."
        ) from None

    if (
        not 1 <= database_port <= 65535
        or database_host not in {"127.0.0.1", "db"}
        or database_name != "sinday_store_pos_test"
        or database_user != "sinday_fastapi_test"
    ):
        raise ConfigurationError(
            "Test database configuration must target the isolated local database."
        )

    try:
        jwt_access_token_minutes = int(jwt_expiry_value)
    except ValueError:
        raise ConfigurationError(
            "JWT signing configuration is missing or invalid."
        ) from None

    try:
        jwt_refresh_token_days = int(jwt_refresh_expiry_value)
    except ValueError:
        raise ConfigurationError(
            "JWT signing configuration is missing or invalid."
        ) from None

    if (
        len(jwt_secret_key.encode("utf-8")) < 32
        or not jwt_issuer
        or not jwt_audience
        or not 1 <= jwt_access_token_minutes <= 60
        or not 1 <= jwt_refresh_token_days <= 90
    ):
        raise ConfigurationError(
            "JWT signing configuration is missing or invalid."
        )

    return Settings(
        database_host=database_host,
        database_port=database_port,
        database_name=database_name,
        database_user=database_user,
        database_password=database_password,
        jwt_secret_key=jwt_secret_key,
        jwt_issuer=jwt_issuer,
        jwt_audience=jwt_audience,
        jwt_access_token_minutes=jwt_access_token_minutes,
        jwt_refresh_token_days=jwt_refresh_token_days,
    )


settings = load_settings()
