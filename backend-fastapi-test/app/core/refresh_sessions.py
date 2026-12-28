import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

import pymysql
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.database import database_connection

logger = logging.getLogger(__name__)

RefreshRole = Literal["admin", "staff"]
REFRESH_COOKIE_NAMES: dict[RefreshRole, str] = {
    "admin": "sinday_admin_refresh",
    "staff": "sinday_staff_refresh",
}
REFRESH_COOKIE_PATHS: dict[RefreshRole, str] = {
    "admin": "/api/auth/admin",
    "staff": "/api/auth/staff",
}


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def _refresh_expiry() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        days=settings.jwt_refresh_token_days
    )


def _invalid_refresh_token() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Refresh session is invalid or expired.",
    )


def _database_unavailable() -> HTTPException:
    logger.warning("Refresh session storage is unavailable.")
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Authentication service unavailable.",
    )


def create_refresh_session(user_id: int, role: RefreshRole) -> str:
    token = _new_refresh_token()
    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO jwt_refresh_sessions (
                        token_hash, user_id, role, created_at, expires_at
                    )
                    VALUES (%s, %s, %s, UTC_TIMESTAMP(), %s)
                    """,
                    (_token_hash(token), user_id, role, _refresh_expiry()),
                )
            connection.commit()
    except (pymysql.MySQLError, OSError, ValueError):
        raise _database_unavailable() from None
    return token


def rotate_refresh_session(
    token: str,
    expected_role: RefreshRole,
) -> tuple[int, str]:
    if not token or len(token) > 128:
        raise _invalid_refresh_token()
    try:
        token_hash = _token_hash(token)
    except UnicodeEncodeError:
        raise _invalid_refresh_token() from None

    new_token = _new_refresh_token()
    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT user_id, role
                    FROM jwt_refresh_sessions
                    WHERE token_hash = %s
                      AND role = %s
                      AND revoked_at IS NULL
                      AND expires_at > UTC_TIMESTAMP()
                    FOR UPDATE
                    """,
                    (token_hash, expected_role),
                )
                session = cursor.fetchone()
                if not session:
                    raise _invalid_refresh_token()

                cursor.execute(
                    """
                    SELECT role, account_status
                    FROM users
                    WHERE user_id = %s
                    LIMIT 1
                    """,
                    (session["user_id"],),
                )
                account = cursor.fetchone()
                if (
                    not account
                    or account.get("account_status") != "active"
                    or account.get("role") != expected_role
                    or session.get("role") != expected_role
                ):
                    cursor.execute(
                        """
                        UPDATE jwt_refresh_sessions
                        SET revoked_at = UTC_TIMESTAMP()
                        WHERE token_hash = %s
                          AND revoked_at IS NULL
                        """,
                        (token_hash,),
                    )
                    connection.commit()
                    raise _invalid_refresh_token()

                cursor.execute(
                    """
                    UPDATE jwt_refresh_sessions
                    SET revoked_at = UTC_TIMESTAMP()
                    WHERE token_hash = %s
                      AND revoked_at IS NULL
                    """,
                    (token_hash,),
                )
                cursor.execute(
                    """
                    INSERT INTO jwt_refresh_sessions (
                        token_hash, user_id, role, created_at, expires_at
                    )
                    VALUES (%s, %s, %s, UTC_TIMESTAMP(), %s)
                    """,
                    (
                        _token_hash(new_token),
                        session["user_id"],
                        expected_role,
                        _refresh_expiry(),
                    ),
                )
            connection.commit()
    except HTTPException:
        raise
    except (pymysql.MySQLError, OSError, ValueError):
        raise _database_unavailable() from None
    return session["user_id"], new_token


def revoke_refresh_session(token: str | None, expected_role: RefreshRole) -> None:
    if not token or len(token) > 128:
        return
    try:
        token_hash = _token_hash(token)
    except UnicodeEncodeError:
        return
    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE jwt_refresh_sessions
                    SET revoked_at = UTC_TIMESTAMP()
                    WHERE token_hash = %s
                      AND role = %s
                      AND revoked_at IS NULL
                    """,
                    (token_hash, expected_role),
                )
            connection.commit()
    except (pymysql.MySQLError, OSError, ValueError):
        raise _database_unavailable() from None
