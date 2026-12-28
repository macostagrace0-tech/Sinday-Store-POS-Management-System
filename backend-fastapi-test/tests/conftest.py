import os
import secrets


os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "3306")
os.environ.setdefault("DB_NAME", "sinday_store_pos_test")
os.environ.setdefault("DB_USER", "sinday_fastapi_test")
os.environ.setdefault("DB_PASSWORD", "test-only-placeholder")
os.environ["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)
