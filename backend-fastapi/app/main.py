import logging
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel

from app.core.auth import AuthenticatedUser, require_admin, require_staff
from app.core.config import settings
from app.core.database import database_connection

logger = logging.getLogger(__name__)
app = FastAPI(title="Sinday Store POS API", version="0.1.0")


class IdentityResponse(BaseModel):
    user_id: int
    full_name: str | None = None
    username: str | None = None
    role: Literal["admin", "staff"]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/health/database")
def database_health() -> dict[str, str]:
    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 AS connection_ok")
                result = cursor.fetchone()
        if not result or result["connection_ok"] != 1:
            raise RuntimeError("The database did not return the expected health result.")
    except Exception as error:
        logger.exception("Read-only database connectivity check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection failed.",
        ) from error
    return {"status": "ok", "database": settings.database_name}


@app.get(
    "/api/admin/me",
    response_model=IdentityResponse,
    response_model_exclude_none=True,
)
def admin_identity(
    user: AuthenticatedUser = Depends(require_admin),
) -> IdentityResponse:
    return IdentityResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        username=user.username,
        role=user.role,
    )


@app.get(
    "/api/staff/me",
    response_model=IdentityResponse,
    response_model_exclude_none=True,
)
def staff_identity(
    user: AuthenticatedUser = Depends(require_staff),
) -> IdentityResponse:
    return IdentityResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        username=user.username,
        role=user.role,
    )
