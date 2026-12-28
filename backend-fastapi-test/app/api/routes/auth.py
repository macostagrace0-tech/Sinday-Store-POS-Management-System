import logging
from typing import Annotated, Literal

import pymysql
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel

from app.core.config import settings
from app.core.csrf import require_same_origin
from app.core.database import database_connection
from app.core.passwords import verify_php_password
from app.core.tokens import create_access_token
from app.core.refresh_sessions import (
    REFRESH_COOKIE_NAMES,
    REFRESH_COOKIE_PATHS,
    RefreshRole,
    create_refresh_session,
    revoke_refresh_session,
    rotate_refresh_session,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["authentication"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int


class LogoutResponse(BaseModel):
    success: bool


def _set_refresh_cookie(
    response: Response,
    role: RefreshRole,
    token: str,
) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAMES[role],
        value=token,
        max_age=settings.jwt_refresh_token_days * 24 * 60 * 60,
        path=REFRESH_COOKIE_PATHS[role],
        secure=True,
        httponly=True,
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response, role: RefreshRole) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAMES[role],
        path=REFRESH_COOKIE_PATHS[role],
        secure=True,
        httponly=True,
        samesite="strict",
    )


def _read_refresh_cookie(request: Request, role: RefreshRole) -> str | None:
    cookie_name = REFRESH_COOKIE_NAMES[role]
    values: list[str] = []
    for cookie_header in request.headers.getlist("cookie"):
        for item in cookie_header.split(";"):
            name, separator, value = item.strip().partition("=")
            if separator and name == cookie_name:
                values.append(value)
    if len(values) != 1 or not values[0] or len(values[0]) > 128:
        return None
    return values[0]


def _token_response(user_id: int, role: RefreshRole) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user_id=user_id, role=role),
        token_type="bearer",
        expires_in=settings.jwt_access_token_minutes * 60,
    )


def _invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid username/email or password.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _invalid_refresh_session() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Refresh session is invalid or expired.",
    )


@router.post("/token", response_model=TokenResponse)
def issue_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    response: Response,
) -> TokenResponse:
    identifier = form_data.username.strip()
    password = form_data.password
    if (
        not identifier
        or len(identifier) > 255
        or not password
        or len(password.encode("utf-8")) > 4096
    ):
        raise _invalid_credentials()

    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT user_id, password, role, account_status
                    FROM users
                    WHERE email = %s
                    LIMIT 1
                    """,
                    (identifier,),
                )
                account = cursor.fetchone()
                if account is None:
                    cursor.execute(
                        """
                        SELECT user_id, password, role, account_status
                        FROM users
                        WHERE username = %s
                        LIMIT 1
                        """,
                        (identifier,),
                    )
                    account = cursor.fetchone()
    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning("Authentication database lookup is unavailable.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable.",
        ) from None

    if (
        not account
        or not verify_php_password(password, account.get("password"))
        or account.get("account_status") != "active"
        or account.get("role") not in {"admin", "staff"}
    ):
        raise _invalid_credentials()

    role: RefreshRole = account["role"]
    refresh_token = create_refresh_session(account["user_id"], role)
    _set_refresh_cookie(response, role, refresh_token)
    return _token_response(account["user_id"], role)


def _refresh(
    request: Request,
    response: Response,
    role: RefreshRole,
) -> TokenResponse:
    refresh_token = _read_refresh_cookie(request, role)
    if refresh_token is None:
        raise _invalid_refresh_session()

    user_id, replacement_token = rotate_refresh_session(refresh_token, role)
    _set_refresh_cookie(response, role, replacement_token)
    return _token_response(user_id, role)


@router.post(
    "/admin/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(require_same_origin)],
)
def refresh_admin_token(request: Request, response: Response) -> TokenResponse:
    return _refresh(request, response, "admin")


@router.post(
    "/staff/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(require_same_origin)],
)
def refresh_staff_token(request: Request, response: Response) -> TokenResponse:
    return _refresh(request, response, "staff")


def _logout(
    request: Request,
    response: Response,
    role: RefreshRole,
) -> LogoutResponse:
    revoke_refresh_session(_read_refresh_cookie(request, role), role)
    _clear_refresh_cookie(response, role)
    return LogoutResponse(success=True)


@router.post(
    "/admin/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(require_same_origin)],
)
def logout_admin(request: Request, response: Response) -> LogoutResponse:
    return _logout(request, response, "admin")


@router.post(
    "/staff/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(require_same_origin)],
)
def logout_staff(request: Request, response: Response) -> LogoutResponse:
    return _logout(request, response, "staff")
