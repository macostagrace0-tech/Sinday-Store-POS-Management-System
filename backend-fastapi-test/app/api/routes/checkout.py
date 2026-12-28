from dataclasses import dataclass
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging
import secrets
from typing import Annotated, Literal

import pymysql
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.auth import AuthenticatedUser, require_admin, require_staff
from app.core.database import database_connection

logger = logging.getLogger(__name__)

router = APIRouter(tags=["checkout"])

CENT = Decimal("0.01")
ZERO_MONEY = Decimal("0.00")
MAX_DECIMAL_10_2 = Decimal("99999999.99")
MAX_DECIMAL_INTEGER_DIGITS = 8
MAX_RECEIPT_ATTEMPTS = 5
MAX_REQUEST_TOKEN_ATTEMPTS = 5
PAYMENT_METHODS = ("cash", "gcash", "card")


class CheckoutItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: Annotated[int, Field(strict=True, gt=0)]
    quantity: Decimal

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= 0:
            raise ValueError("Quantity must be a positive finite decimal.")
        if not _fits_quantity_precision(value):
            raise ValueError("Quantity exceeds the supported precision.")
        return value


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: Annotated[list[CheckoutItemRequest], Field(min_length=1)]
    amount_paid: Decimal
    payment_method: Literal["cash", "gcash", "card"]

    @field_validator("amount_paid")
    @classmethod
    def validate_amount_paid(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value < 0:
            raise ValueError("Amount paid must be a non-negative finite decimal.")
        if not _has_at_most_two_decimal_places(value):
            raise ValueError("Amount paid must have at most two decimal places.")
        if value > MAX_DECIMAL_10_2:
            raise ValueError("Amount paid exceeds the supported database range.")
        return value.quantize(CENT)


class CheckoutItemResponse(BaseModel):
    product_id: int
    product_name: str
    quantity: Decimal
    selling_price: Decimal
    line_total: Decimal


class CheckoutSaleResponse(BaseModel):
    sale_id: int
    receipt_number: str
    subtotal: Decimal
    discount: Decimal
    total: Decimal
    amount_paid: Decimal
    change_amount: Decimal
    payment_method: Literal["cash", "gcash", "card"]
    items: list[CheckoutItemResponse]


class CheckoutResponse(BaseModel):
    success: bool
    message: str
    sale: CheckoutSaleResponse


@dataclass(frozen=True)
class LockedCheckoutItem:
    product_id: int
    product_name: str
    quantity: Decimal
    selling_price: Decimal
    unit_cost: Decimal | None
    previous_stock: Decimal
    new_stock: Decimal
    line_total: Decimal


def _fits_quantity_precision(value: Decimal) -> bool:
    integer_digits, scale = _decimal_shape(value)
    return scale <= 2 and integer_digits <= MAX_DECIMAL_INTEGER_DIGITS


def _has_at_most_two_decimal_places(value: Decimal) -> bool:
    _, scale = _decimal_shape(value)
    return scale <= 2


def _decimal_shape(value: Decimal) -> tuple[int, int]:
    if value.is_zero():
        return 0, 0

    parts = value.as_tuple()
    digit_count = len(parts.digits)
    exponent = parts.exponent
    while digit_count > 1 and parts.digits[digit_count - 1] == 0:
        digit_count -= 1
        exponent += 1
    return max(0, digit_count + exponent), max(0, -exponent)


def _database_decimal(value: object) -> Decimal:
    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Invalid numeric value returned by the database.") from None
    if not decimal_value.is_finite():
        raise ValueError("Invalid numeric value returned by the database.")
    return decimal_value


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _validate_database_money(value: Decimal, field_name: str) -> Decimal:
    rounded_value = _money(value)
    if abs(rounded_value) > MAX_DECIMAL_10_2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{field_name} exceeds the supported database range.",
        )
    return rounded_value


def _generate_receipt_number() -> str:
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"SS-{date_part}-{secrets.token_hex(4).upper()}"


def _generate_request_token() -> str:
    return secrets.token_hex(16)


def _combine_items(items: list[CheckoutItemRequest]) -> dict[int, Decimal]:
    quantities: dict[int, Decimal] = {}
    for item in items:
        quantities[item.product_id] = (
            quantities.get(item.product_id, Decimal("0")) + item.quantity
        )
    if any(not _fits_quantity_precision(quantity) for quantity in quantities.values()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Combined product quantity exceeds the supported precision.",
        )
    return quantities


def _lock_product(cursor, product_id: int) -> dict | None:
    cursor.execute(
        """
        SELECT
            p.product_id,
            p.product_name,
            p.selling_price,
            p.cost_price,
            p.stock_quantity,
            p.unit
        FROM products AS p
        WHERE p.product_id = %s
          AND p.product_status = %s
          AND NOT EXISTS (
              SELECT 1
              FROM categories AS c
              WHERE c.category_id = p.category_id
                AND LOWER(TRIM(c.category_name)) = %s
          )
        FOR UPDATE
        """,
        (product_id, "active", "grocery"),
    )
    return cursor.fetchone()


def _insert_sale(
    cursor,
    user_id: int,
    subtotal: Decimal,
    discount: Decimal,
    total_amount: Decimal,
    amount_paid: Decimal,
    change_amount: Decimal,
    payment_method: str,
) -> tuple[int, str]:
    for attempt in range(MAX_RECEIPT_ATTEMPTS):
        receipt_number = _generate_receipt_number()
        try:
            cursor.execute(
                """
                INSERT INTO sales (
                    receipt_number,
                    user_id,
                    subtotal,
                    discount,
                    total_amount,
                    amount_paid,
                    change_amount,
                    payment_method,
                    sale_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    receipt_number,
                    user_id,
                    subtotal,
                    discount,
                    total_amount,
                    amount_paid,
                    change_amount,
                    payment_method,
                    "completed",
                ),
            )
        except pymysql.err.IntegrityError as error:
            is_duplicate_key = bool(error.args) and error.args[0] == 1062
            if is_duplicate_key and attempt + 1 < MAX_RECEIPT_ATTEMPTS:
                continue
            raise

        sale_id = cursor.lastrowid
        if not isinstance(sale_id, int) or sale_id <= 0:
            raise ValueError("The database did not return a valid sale ID.")
        return sale_id, receipt_number

    raise ValueError("Receipt number generation attempts were exhausted.")


def _insert_inventory_log(
    cursor,
    item: LockedCheckoutItem,
    user_id: int,
    receipt_number: str,
) -> None:
    remarks = f"Stock deducted from sale {receipt_number}"
    for attempt in range(MAX_REQUEST_TOKEN_ATTEMPTS):
        request_token = _generate_request_token()
        try:
            cursor.execute(
                """
                INSERT INTO inventory_logs (
                    product_id,
                    user_id,
                    action_type,
                    quantity,
                    previous_stock,
                    new_stock,
                    remarks,
                    request_token
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    item.product_id,
                    user_id,
                    "stock_out",
                    item.quantity,
                    item.previous_stock,
                    item.new_stock,
                    remarks,
                    request_token,
                ),
            )
            return
        except pymysql.err.IntegrityError as error:
            is_duplicate_key = bool(error.args) and error.args[0] == 1062
            if is_duplicate_key and attempt + 1 < MAX_REQUEST_TOKEN_ATTEMPTS:
                continue
            raise


def _create_checkout(
    request: CheckoutRequest,
    user: AuthenticatedUser,
    idempotency_key: str | None = None,
) -> CheckoutResponse:
    quantities = _combine_items(request.items)
    fingerprint_data = {
        "items": [[product_id, str(quantities[product_id])] for product_id in sorted(quantities)],
        "amount_paid": str(request.amount_paid),
        "payment_method": request.payment_method,
    }
    request_hash = hashlib.sha256(
        json.dumps(fingerprint_data, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    checkout_items: list[LockedCheckoutItem] = []
    subtotal = ZERO_MONEY
    discount = _validate_database_money(ZERO_MONEY, "Discount")
    amount_paid = request.amount_paid

    try:
        with database_connection() as connection:
            connection.begin()
            with connection.cursor() as cursor:
                if idempotency_key is not None:
                    cursor.execute(
                        "SELECT request_hash, response_json FROM checkout_idempotency WHERE user_id = %s AND idempotency_key = %s FOR UPDATE",
                        (user.user_id, idempotency_key),
                    )
                    existing = cursor.fetchone()
                    if existing:
                        if existing["request_hash"] != request_hash:
                            raise HTTPException(status_code=409, detail="Idempotency key was already used for a different checkout.")
                        saved = existing["response_json"]
                        replay = CheckoutResponse.model_validate_json(saved) if isinstance(saved, str) else CheckoutResponse.model_validate(saved)
                        connection.commit()
                        return replay
                    cursor.execute(
                        "INSERT INTO checkout_idempotency (user_id, idempotency_key, request_hash) VALUES (%s, %s, %s)",
                        (user.user_id, idempotency_key, request_hash),
                    )
                for product_id in sorted(quantities):
                    product = _lock_product(cursor, product_id)
                    if not product:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="A product in the cart is unavailable.",
                        )

                    quantity = quantities[product_id]
                    selling_price = _database_decimal(product["selling_price"])
                    previous_stock = _database_decimal(product["stock_quantity"])
                    if selling_price < 0 or previous_stock < 0:
                        raise ValueError("Invalid product values returned by the database.")
                    if previous_stock < quantity:
                        unit = product.get("unit") or "units"
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=(
                                f"Insufficient stock for {product['product_name']}. "
                                f"Available stock: {previous_stock} {unit}."
                            ),
                        )

                    raw_unit_cost = product.get("cost_price")
                    unit_cost = (
                        None
                        if raw_unit_cost is None
                        else _database_decimal(raw_unit_cost)
                    )
                    line_total = _validate_database_money(
                        selling_price * quantity,
                        "Line total",
                    )
                    new_stock = previous_stock - quantity
                    subtotal = _validate_database_money(
                        subtotal + line_total,
                        "Subtotal",
                    )
                    checkout_items.append(
                        LockedCheckoutItem(
                            product_id=product_id,
                            product_name=product["product_name"],
                            quantity=quantity,
                            selling_price=selling_price,
                            unit_cost=unit_cost,
                            previous_stock=previous_stock,
                            new_stock=new_stock,
                            line_total=line_total,
                        )
                    )

                if amount_paid < subtotal:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail="Amount paid is less than the sale total.",
                    )

                total_amount = _validate_database_money(
                    subtotal - discount,
                    "Total amount",
                )
                change_amount = _validate_database_money(
                    amount_paid - total_amount,
                    "Change amount",
                )
                sale_id, receipt_number = _insert_sale(
                    cursor,
                    user.user_id,
                    subtotal,
                    discount,
                    total_amount,
                    amount_paid,
                    change_amount,
                    request.payment_method,
                )

                for item in checkout_items:
                    cursor.execute(
                        """
                        INSERT INTO sale_details (
                            sale_id,
                            product_id,
                            product_name,
                            quantity,
                            unit_price,
                            unit_cost,
                            line_total
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            sale_id,
                            item.product_id,
                            item.product_name,
                            item.quantity,
                            item.selling_price,
                            item.unit_cost,
                            item.line_total,
                        ),
                    )
                    cursor.execute(
                        """
                        UPDATE products
                        SET stock_quantity = %s
                        WHERE product_id = %s
                          AND stock_quantity >= %s
                          AND product_status = %s
                        """,
                        (
                            item.new_stock,
                            item.product_id,
                            item.quantity,
                            "active",
                        ),
                    )
                    if cursor.rowcount != 1:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Inventory changed during checkout.",
                        )
                    _insert_inventory_log(
                        cursor,
                        item,
                        user.user_id,
                        receipt_number,
                    )

                response = CheckoutResponse(
                    success=True,
                    message="Sale completed successfully.",
                    sale=CheckoutSaleResponse(
                        sale_id=sale_id, receipt_number=receipt_number,
                        subtotal=subtotal, discount=discount, total=total_amount,
                        amount_paid=amount_paid, change_amount=change_amount,
                        payment_method=request.payment_method,
                        items=[CheckoutItemResponse(
                            product_id=item.product_id, product_name=item.product_name,
                            quantity=item.quantity, selling_price=item.selling_price,
                            line_total=item.line_total,
                        ) for item in checkout_items],
                    ),
                )
                if idempotency_key is not None:
                    cursor.execute(
                        "UPDATE checkout_idempotency SET sale_id = %s, response_json = %s WHERE user_id = %s AND idempotency_key = %s",
                        (sale_id, response.model_dump_json(), user.user_id, idempotency_key),
                    )
                    if cursor.rowcount != 1:
                        raise ValueError("Idempotency reservation was not updated.")
            try:
                connection.commit()
            except pymysql.MySQLError:
                logger.warning("Checkout commit outcome could not be confirmed.")
                raise HTTPException(status_code=503, detail="Checkout outcome could not be confirmed. Verify sale status before retrying.") from None
    except HTTPException:
        raise
    except (
        pymysql.MySQLError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        ArithmeticError,
    ):
        logger.warning("Checkout service is unavailable.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Checkout service unavailable.",
        ) from None

    return response


@router.post(
    "/api/staff/checkout",
    response_model=CheckoutResponse,
    status_code=status.HTTP_201_CREATED,
)
def staff_checkout(
    request: CheckoutRequest,
    user: Annotated[AuthenticatedUser, Depends(require_staff)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)] = None,
) -> CheckoutResponse:
    return _create_checkout(request, user, idempotency_key)


@router.post(
    "/api/admin/checkout",
    response_model=CheckoutResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_checkout(
    request: CheckoutRequest,
    user: Annotated[AuthenticatedUser, Depends(require_admin)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)] = None,
) -> CheckoutResponse:
    return _create_checkout(request, user, idempotency_key)
