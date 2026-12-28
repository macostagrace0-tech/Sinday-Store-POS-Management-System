import logging

import pymysql
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.auth import require_staff
from app.core.database import database_connection

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/staff", tags=["staff"])


class StaffInventoryProduct(BaseModel):
    product_id: int
    product_code: str
    product_name: str
    category_id: int | None
    category_name: str
    description: str | None
    selling_price: float
    stock_quantity: int
    unit: str
    low_stock_threshold: int
    product_image: str | None


class StaffInventoryResponse(BaseModel):
    success: bool
    products: list[StaffInventoryProduct]


@router.get(
    "/inventory",
    response_model=StaffInventoryResponse,
    dependencies=[Depends(require_staff)],
)
def staff_inventory() -> StaffInventoryResponse:
    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        p.product_id,
                        p.product_code,
                        p.product_name,
                        p.category_id,
                        c.category_name,
                        p.description,
                        p.selling_price,
                        p.stock_quantity,
                        p.unit,
                        p.low_stock_threshold,
                        p.product_image
                    FROM products AS p
                    LEFT JOIN categories AS c
                        ON p.category_id = c.category_id
                    WHERE p.product_status = %s
                      AND (
                          c.category_id IS NULL
                          OR LOWER(TRIM(c.category_name)) <> %s
                      )
                    ORDER BY p.product_name ASC
                    """,
                    ("active", "grocery"),
                )
                rows = cursor.fetchall()
    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning("Staff inventory lookup is unavailable.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Inventory service unavailable.",
        ) from None

    products = [
        StaffInventoryProduct(
            product_id=row["product_id"],
            product_code=row["product_code"],
            product_name=row["product_name"],
            category_id=row["category_id"],
            category_name=(
                row["category_name"]
                if row["category_name"] is not None
                else "Uncategorized"
            ),
            description=row["description"],
            selling_price=float(row["selling_price"]),
            stock_quantity=int(row["stock_quantity"]),
            unit=row["unit"],
            low_stock_threshold=int(row["low_stock_threshold"]),
            product_image=row["product_image"],
        )
        for row in rows
    ]
    return StaffInventoryResponse(success=True, products=products)
