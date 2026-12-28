import logging
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api.routes.auth import router as auth_router
from app.api.routes.admin_products import router as admin_products_router
from app.api.routes.checkout import router as checkout_router
from app.api.routes.inventory import router as staff_inventory_router
from app.core.auth import (
    AuthenticatedUser,
    require_admin,
    require_staff,
)
from app.core.database import database_connection

logger = logging.getLogger(__name__)
app = FastAPI(title="Sinday Store POS API", version="0.1.0")

app.include_router(auth_router)
app.include_router(admin_products_router)
app.include_router(checkout_router)
app.include_router(staff_inventory_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "Idempotency-Key",
    ],
)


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
            raise RuntimeError(
                "The database did not return the expected health result."
            )

    except Exception:
        logger.error("Read-only database connectivity check failed.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection failed.",
        ) from None

    return {"status": "ok"}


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