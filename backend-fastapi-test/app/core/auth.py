import logging
from dataclasses import dataclass
from typing import Any, Callable, Literal

import pymysql
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.database import database_connection
from app.core.php_session_bridge import (
    PhpSessionBridgeUnavailable,
    PhpSessionInvalid,
    introspect_php_session,
)
from app.core.tokens import VALID_ROLES, decode_access_token

logger = logging.getLogger(__name__)

Role = Literal["admin", "staff"]
SESSION_COOKIE_NAMES: dict[Role, str] = {
    "admin": "SINDAY_ADMIN_SESSION",
    "staff": "SINDAY_STAFF_SESSION",
}
_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: int
    role: Role
    full_name: str | None = None
    username: str | None = None


def _session_cookie(request: Request, cookie_name: str) -> str | None:
    values: list[str] = []
    for cookie_header in request.headers.getlist("cookie"):
        for item in cookie_header.split(";"):
            name, separator, value = item.strip().partition("=")
            if separator and name == cookie_name:
                values.append(value)

    if len(values) != 1 or not values[0] or len(values[0]) > 256:
        return None
    if any(ord(char) < 0x21 or ord(char) > 0x7E for char in values[0]):
        return None
    return values[0]


def _has_conflicting_session_cookies(request: Request) -> bool:
    role_cookie_names = set(SESSION_COOKIE_NAMES.values())
    present_cookie_names: set[str] = set()
    for cookie_header in request.headers.getlist("cookie"):
        for item in cookie_header.split(";"):
            name, separator, _ = item.strip().partition("=")
            if separator and name in role_cookie_names:
                present_cookie_names.add(name)
    return present_cookie_names == role_cookie_names


def _has_role_session_cookie(request: Request) -> bool:
    role_cookie_names = set(SESSION_COOKIE_NAMES.values())
    for cookie_header in request.headers.getlist("cookie"):
        for item in cookie_header.split(";"):
            name, separator, _ = item.strip().partition("=")
            if separator and name in role_cookie_names:
                return True
    return False


def _load_account(user_id: int) -> dict[str, Any] | None:
    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT role, account_status, full_name, username
                    FROM users
                    WHERE user_id = %s
                    LIMIT 1
                    """,
                    (user_id,),
                )
                return cursor.fetchone()
    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning("Authentication database lookup is unavailable.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable.",
        ) from None


def _authenticated_user(
    user_id: int,
    role: Role,
    account: dict[str, Any],
) -> AuthenticatedUser:
    full_name = account.get("full_name")
    username = account.get("username")
    return AuthenticatedUser(
        user_id=user_id,
        role=role,
        full_name=full_name if isinstance(full_name, str) else None,
        username=username if isinstance(username, str) else None,
    )


def require_php_session_role(
    expected_role: Role,
) -> Callable[[Request], AuthenticatedUser]:
    cookie_name = SESSION_COOKIE_NAMES[expected_role]

    def dependency(request: Request) -> AuthenticatedUser:
        if _has_conflicting_session_cookies(request):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )

        cookie_value = _session_cookie(request, cookie_name)
        if cookie_value is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )

        try:
            user_id = introspect_php_session(
                session_cookie_name=cookie_name,
                session_cookie_value=cookie_value,
                expected_role=expected_role,
            )
        except PhpSessionInvalid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            ) from None
        except PhpSessionBridgeUnavailable:
            logger.warning("PHP session introspection is unavailable.")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service unavailable.",
            ) from None

        account = _load_account(user_id)

        if (
            not account
            or account.get("account_status") != "active"
            or account.get("role") != expected_role
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is not authorized for this operation.",
            )

        return _authenticated_user(user_id, expected_role, account)

    return dependency


def require_bearer_role(
    expected_role: Role,
) -> Callable[..., AuthenticatedUser]:
    def dependency(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    ) -> AuthenticatedUser:
        if _has_role_session_cookie(request) or credentials is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        claims = decode_access_token(credentials.credentials)
        user_id = int(claims["sub"])
        token_role = claims["role"]
        account = _load_account(user_id)

        if (
            not account
            or account.get("account_status") != "active"
            or account.get("role") not in VALID_ROLES
            or account.get("role") != token_role
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if token_role != expected_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is not authorized for this operation.",
            )

        return _authenticated_user(user_id, expected_role, account)

    return dependency


require_php_admin = require_php_session_role("admin")
require_php_staff = require_php_session_role("staff")
require_admin = require_bearer_role("admin")
require_staff = require_bearer_role("staff")
