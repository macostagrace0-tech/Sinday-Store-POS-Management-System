import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_host: str = os.getenv("DB_HOST", "127.0.0.1")
    database_port: int = int(os.getenv("DB_PORT", "3306"))
    database_name: str = os.getenv("DB_NAME", "sinday_store_pos")
    database_user: str = os.getenv("DB_USER", "root")
    database_password: str = os.getenv("DB_PASSWORD", "")
    php_bridge_url: str = os.getenv("PHP_BRIDGE_URL", "")
    php_bridge_secret: str = os.getenv("FASTAPI_PHP_BRIDGE_SECRET", "")
    php_bridge_timeout_seconds: float = float(
        os.getenv("PHP_BRIDGE_TIMEOUT_SECONDS", "3")
    )

settings = Settings()
