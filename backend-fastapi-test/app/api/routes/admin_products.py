
import logging
import secrets
import warnings
from datetime import datetime
from decimal import Decimal
from http import HTTPStatus
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any

import pymysql
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel

from app.core.auth import require_admin
from app.core.csrf import require_same_origin
from app.core.database import database_connection

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])

BACKEND_ROOT = Path(__file__).resolve().parents[3]
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_STORED_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PRODUCT_CODE_ATTEMPTS = 5
LOW_STOCK_THRESHOLD = Decimal("30.00")

IMAGE_MIME_FORMATS = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}

IMAGE_EXTENSIONS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}

ADMIN_PRODUCT_FIELDS = (
    "product_id",
    "product_code",
    "product_name",
    "category_id",
    "category_name",
    "description",
    "cost_price",
    "selling_price",
    "stock_quantity",
    "total_cost",
    "total_sales",
    "potential_profit",
    "unit",
    "low_stock_threshold",
    "product_image",
    "product_status",
)


# ============================================================
# RESPONSE MODELS
# ============================================================

class AdminProductsResponse(BaseModel):
    success: bool
    categories: list[dict[str, Any]]
    products: list[dict[str, Any]]
    deletedProducts: list[dict[str, Any]]


class AdminProductCreateResponse(BaseModel):
    success: bool
    message: str
    product_id: int
    product_code: str


class AdminProductActionResponse(BaseModel):
    success: bool
    message: str
    product_id: int


# ============================================================
# PRODUCT CODE
# ============================================================

def _generate_product_code() -> str:
    timestamp = datetime.now().strftime("%y%m%d%H%M%S")
    suffix = secrets.randbelow(900) + 100
    return f"SSP{timestamp}{suffix}"


# ============================================================
# IMAGE VALIDATION AND STORAGE
# ============================================================

def _invalid_image() -> HTTPException:
    return HTTPException(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        detail="Invalid image upload.",
    )


def _sanitize_product_image(
    upload: UploadFile | None,
) -> tuple[bytes, str] | None:

    if upload is None:
        return None

    expected_format = IMAGE_MIME_FORMATS.get(upload.content_type or "")

    try:
        content = upload.file.read(MAX_IMAGE_BYTES + 1)
    finally:
        upload.file.close()

    if (
        expected_format is None
        or not content
        or len(content) > MAX_IMAGE_BYTES
    ):
        raise _invalid_image()

    try:
        with warnings.catch_warnings():
            warnings.simplefilter(
                "error",
                Image.DecompressionBombWarning,
            )

            with Image.open(BytesIO(content)) as image:
                image_format = image.format

                if (
                    image_format != expected_format
                    or image.width * image.height > MAX_IMAGE_PIXELS
                ):
                    raise _invalid_image()

                image.verify()

            with Image.open(BytesIO(content)) as image:
                if getattr(image, "n_frames", 1) != 1:
                    raise _invalid_image()

                image.load()

                has_alpha = (
                    "A" in image.getbands()
                    or "transparency" in image.info
                )

                safe_image = image.convert(
                    "RGB"
                    if image_format == "JPEG" or not has_alpha
                    else "RGBA"
                )

                output = BytesIO()

                if image_format == "WEBP":
                    safe_image.save(
                        output,
                        format=image_format,
                        quality=90,
                        method=4,
                    )
                else:
                    safe_image.save(
                        output,
                        format=image_format,
                        optimize=True,
                    )

                sanitized = output.getvalue()

    except HTTPException:
        raise

    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        UnidentifiedImageError,
        ValueError,
    ):
        raise _invalid_image() from None

    if (
        not sanitized
        or len(sanitized) > MAX_STORED_IMAGE_BYTES
    ):
        raise _invalid_image()

    return sanitized, image_format


def _save_product_image(
    content: bytes,
    image_format: str,
) -> tuple[str, Path]:

    backend_root = BACKEND_ROOT.resolve()

    directory = BACKEND_ROOT / "uploads" / "products"
    directory.mkdir(parents=True, exist_ok=True)

    resolved_directory = directory.resolve()

    if not resolved_directory.is_relative_to(backend_root):
        raise OSError(
            "Product image directory is outside the backend."
        )

    filename = (
        f"{secrets.token_hex(16)}"
        f"{IMAGE_EXTENSIONS[image_format]}"
    )

    destination = resolved_directory / filename

    if not destination.is_relative_to(resolved_directory):
        raise OSError("Invalid product image destination.")

    try:
        with destination.open("xb") as image_file:
            image_file.write(content)

    except OSError:
        destination.unlink(missing_ok=True)
        raise

    relative_path = (
        Path("uploads") / "products" / filename
    ).as_posix()

    return relative_path, destination


def _remove_product_image(path: Path | None) -> None:

    if path is None:
        return

    try:
        path.unlink(missing_ok=True)

    except OSError:
        logger.warning(
            "A product image could not be removed."
        )


def _stored_product_image_file(
    image_path: str | None,
) -> Path | None:
    """
    Resolve only image paths inside the backend product-upload
    directory. Paths outside this directory are never removed.
    """

    if not image_path:
        return None

    relative_path = Path(image_path)

    if (
        relative_path.is_absolute()
        or relative_path.parts[:2] != ("uploads", "products")
        or len(relative_path.parts) != 3
    ):
        return None

    upload_directory = (
        BACKEND_ROOT / "uploads" / "products"
    ).resolve()

    candidate = (
        BACKEND_ROOT / relative_path
    ).resolve()

    if not candidate.is_relative_to(upload_directory):
        return None

    return candidate


# ============================================================
# GET ADMIN PRODUCTS
# ============================================================

@router.get(
    "/products",
    response_model=AdminProductsResponse,
    dependencies=[Depends(require_admin)],
)
def admin_products() -> AdminProductsResponse:

    try:
        with database_connection() as connection:

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT category_id, category_name
                    FROM categories
                    WHERE LOWER(TRIM(category_name)) <> %s
                    ORDER BY category_name ASC
                    """,
                    ("grocery",),
                )

                category_rows = cursor.fetchall()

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
                        p.cost_price,
                        p.selling_price,
                        p.stock_quantity,
                        (p.cost_price * p.stock_quantity)
                            AS total_cost,
                        (p.selling_price * p.stock_quantity)
                            AS total_sales,
                        (
                            (p.selling_price - p.cost_price)
                            * p.stock_quantity
                        ) AS potential_profit,
                        p.unit,
                        p.low_stock_threshold,
                        p.product_image,
                        p.product_status
                    FROM products AS p
                    LEFT JOIN categories AS c
                        ON p.category_id = c.category_id
                    WHERE c.category_id IS NULL
                       OR LOWER(TRIM(c.category_name)) <> %s
                    ORDER BY p.product_name ASC
                    """,
                    ("grocery",),
                )

                product_rows = cursor.fetchall()

    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning(
            "Admin product listing is unavailable."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    categories = [
        {
            "category_id": row["category_id"],
            "category_name": row["category_name"],
        }
        for row in category_rows
    ]

    products = []
    deleted_products = []

    for row in product_rows:
        product = {
            field: row[field]
            for field in ADMIN_PRODUCT_FIELDS
        }

        if row["product_status"] == "active":
            products.append(product)
        else:
            deleted_products.append(product)

    return AdminProductsResponse(
        success=True,
        categories=categories,
        products=products,
        deletedProducts=deleted_products,
    )


@router.get(
    "/products/{product_id}/image",
    dependencies=[Depends(require_admin)],
)
def admin_product_image(product_id: int) -> FileResponse:
    try:
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT product_image
                    FROM products
                    WHERE product_id = %s
                      AND product_status = 'active'
                    """,
                    (product_id,),
                )
                product = cursor.fetchone()

    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning("Admin product image is unavailable.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    except Exception:
        logger.error("Unexpected Admin product image retrieval failure.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product image not found.",
        )

    image_path = _stored_product_image_file(product.get("product_image"))
    if image_path is None or not image_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product image not found.",
        )

    media_type = {
        ".jpg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(image_path.suffix.lower())
    if media_type is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product image not found.",
        )

    return FileResponse(image_path, media_type=media_type)


# ============================================================
# CREATE ADMIN PRODUCT
# ============================================================

@router.post(
    "/products",
    status_code=status.HTTP_201_CREATED,
    response_model=AdminProductCreateResponse,
    dependencies=[
        Depends(require_admin),
        Depends(require_same_origin),
    ],
)
def create_admin_product(
    product_name: Annotated[
        str,
        Form(min_length=1, max_length=150),
    ],
    category_id: Annotated[
        int,
        Form(gt=0),
    ],
    selling_price: Annotated[
        Decimal,
        Form(
            gt=Decimal("0"),
            max_digits=10,
            decimal_places=2,
        ),
    ],
    cost_price: Annotated[
        Decimal,
        Form(
            ge=Decimal("0"),
            max_digits=10,
            decimal_places=2,
        ),
    ],
    stock_quantity: Annotated[
        Decimal,
        Form(
            ge=Decimal("0"),
            max_digits=10,
            decimal_places=2,
        ),
    ],
    unit: Annotated[
        str,
        Form(min_length=1, max_length=30),
    ],
    product_image: Annotated[
        UploadFile | None,
        File(),
    ] = None,
) -> AdminProductCreateResponse:

    product_name = product_name.strip()
    unit = unit.strip()

    if not product_name or not unit:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="Product name and unit are required.",
        )

    sanitized_image = _sanitize_product_image(product_image)

    image_path: Path | None = None
    image_relative_path: str | None = None

    committed = False
    commit_outcome_unknown = False

    try:
        with database_connection() as connection:

            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    SELECT category_id, category_name
                    FROM categories
                    WHERE category_id = %s
                    LIMIT 1
                    """,
                    (category_id,),
                )

                category = cursor.fetchone()

                if not category:
                    raise HTTPException(
                        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                        detail="Invalid category.",
                    )

                category_name = category.get("category_name")

                if (
                    not isinstance(category_name, str)
                    or category_name.strip().casefold() == "grocery"
                ):
                    raise HTTPException(
                        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                        detail="Grocery category is not allowed.",
                    )

                if sanitized_image is not None:
                    (
                        image_relative_path,
                        image_path,
                    ) = _save_product_image(*sanitized_image)

                insert_query = """
                    INSERT INTO products (
                        product_code,
                        product_name,
                        category_id,
                        description,
                        cost_price,
                        selling_price,
                        stock_quantity,
                        unit,
                        low_stock_threshold,
                        product_status,
                        product_image
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', %s)
                """

                for attempt in range(MAX_PRODUCT_CODE_ATTEMPTS):

                    product_code = _generate_product_code()

                    try:
                        cursor.execute(
                            insert_query,
                            (
                                product_code,
                                product_name,
                                category_id,
                                "",
                                cost_price,
                                selling_price,
                                stock_quantity,
                                unit,
                                LOW_STOCK_THRESHOLD,
                                image_relative_path,
                            ),
                        )

                    except pymysql.err.IntegrityError as error:
                        connection.rollback()

                        is_duplicate_key = (
                            bool(error.args)
                            and error.args[0] == 1062
                        )

                        if (
                            is_duplicate_key
                            and attempt + 1 < MAX_PRODUCT_CODE_ATTEMPTS
                        ):
                            continue

                        raise

                    product_id = cursor.lastrowid

                    try:
                        connection.commit()

                    except BaseException:
                        commit_outcome_unknown = True

                        logger.error(
                            "Product commit outcome is unknown "
                            "for product_code=%s.",
                            product_code,
                        )

                        raise

                    committed = True
                    break

                else:
                    logger.warning(
                        "Product code generation retries were exhausted."
                    )

                    raise HTTPException(
                        status_code=HTTPStatus.SERVICE_UNAVAILABLE,
                        detail="Product service unavailable.",
                    )

    except HTTPException:
        raise

    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning(
            "Admin product creation is unavailable."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    except Exception:
        logger.error(
            "Unexpected Admin product creation failure."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    finally:
        if (
            image_path is not None
            and not committed
            and not commit_outcome_unknown
        ):
            _remove_product_image(image_path)

    return AdminProductCreateResponse(
        success=True,
        message="Product created successfully.",
        product_id=product_id,
        product_code=product_code,
    )


# ============================================================
# UPDATE ADMIN PRODUCT
# ============================================================

@router.put(
    "/products/{product_id}",
    response_model=AdminProductActionResponse,
    dependencies=[
        Depends(require_admin),
        Depends(require_same_origin),
    ],
)
def update_admin_product(
    product_id: int,
    product_name: Annotated[
        str,
        Form(min_length=1, max_length=150),
    ],
    category_id: Annotated[
        int,
        Form(gt=0),
    ],
    selling_price: Annotated[
        Decimal,
        Form(
            gt=Decimal("0"),
            max_digits=10,
            decimal_places=2,
        ),
    ],
    cost_price: Annotated[
        Decimal,
        Form(
            ge=Decimal("0"),
            max_digits=10,
            decimal_places=2,
        ),
    ],
    stock_quantity: Annotated[
        Decimal,
        Form(
            ge=Decimal("0"),
            max_digits=10,
            decimal_places=2,
        ),
    ],
    unit: Annotated[
        str,
        Form(min_length=1, max_length=30),
    ],
    product_image: Annotated[
        UploadFile | None,
        File(),
    ] = None,
) -> AdminProductActionResponse:

    product_name = product_name.strip()
    unit = unit.strip()

    if not product_name or not unit:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="Product name and unit are required.",
        )

    sanitized_image = _sanitize_product_image(product_image)

    new_image_path: Path | None = None
    new_image_relative_path: str | None = None
    old_image_relative_path: str | None = None

    committed = False
    commit_outcome_unknown = False

    try:
        with database_connection() as connection:

            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    SELECT product_image
                    FROM products
                    WHERE product_id = %s
                      AND product_status = 'active'
                    FOR UPDATE
                    """,
                    (product_id,),
                )

                existing_product = cursor.fetchone()

                if not existing_product:
                    raise HTTPException(
                        status_code=HTTPStatus.NOT_FOUND,
                        detail="Product not found.",
                    )

                old_image_relative_path = (
                    existing_product.get("product_image")
                )

                cursor.execute(
                    """
                    SELECT category_id, category_name
                    FROM categories
                    WHERE category_id = %s
                    LIMIT 1
                    """,
                    (category_id,),
                )

                category = cursor.fetchone()

                if not category:
                    raise HTTPException(
                        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                        detail="Invalid category.",
                    )

                category_name = category.get("category_name")

                if (
                    not isinstance(category_name, str)
                    or category_name.strip().casefold() == "grocery"
                ):
                    raise HTTPException(
                        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                        detail="Grocery category is not allowed.",
                    )

                if sanitized_image is not None:
                    (
                        new_image_relative_path,
                        new_image_path,
                    ) = _save_product_image(*sanitized_image)

                    image_to_save = new_image_relative_path

                else:
                    image_to_save = old_image_relative_path

                cursor.execute(
                    """
                    UPDATE products
                    SET
                        product_name = %s,
                        category_id = %s,
                        cost_price = %s,
                        selling_price = %s,
                        stock_quantity = %s,
                        unit = %s,
                        product_image = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE product_id = %s
                      AND product_status = 'active'
                    """,
                    (
                        product_name,
                        category_id,
                        cost_price,
                        selling_price,
                        stock_quantity,
                        unit,
                        image_to_save,
                        product_id,
                    ),
                )

                try:
                    connection.commit()

                except BaseException:
                    commit_outcome_unknown = True

                    logger.error(
                        "Admin product update commit outcome is unknown "
                        "for product_id=%s.",
                        product_id,
                    )

                    raise

                committed = True

    except HTTPException:
        raise

    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning(
            "Admin product update is unavailable."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    except Exception:
        logger.error(
            "Unexpected Admin product update failure."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    finally:
        if (
            new_image_path is not None
            and not committed
            and not commit_outcome_unknown
        ):
            _remove_product_image(new_image_path)

    # Delete the previous image only after a confirmed successful update.
    if committed and sanitized_image is not None:

        old_image_file = _stored_product_image_file(
            old_image_relative_path
        )

        if old_image_file is not None:
            _remove_product_image(old_image_file)

    return AdminProductActionResponse(
        success=True,
        message="Product updated successfully.",
        product_id=product_id,
    )


# ============================================================
# DELETE ADMIN PRODUCT (SOFT DELETE)
# ============================================================

@router.delete(
    "/products/{product_id}",
    response_model=AdminProductActionResponse,
    dependencies=[
        Depends(require_admin),
        Depends(require_same_origin),
    ],
)
def delete_admin_product(
    product_id: int,
) -> AdminProductActionResponse:

    try:
        with database_connection() as connection:

            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    UPDATE products
                    SET
                        product_status = 'inactive',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE product_id = %s
                      AND product_status = 'active'
                    """,
                    (product_id,),
                )

                if cursor.rowcount != 1:
                    raise HTTPException(
                        status_code=HTTPStatus.NOT_FOUND,
                        detail="Product not found.",
                    )

                connection.commit()

    except HTTPException:
        raise

    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning(
            "Admin product deletion is unavailable."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    except Exception:
        logger.error(
            "Unexpected Admin product deletion failure."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    return AdminProductActionResponse(
        success=True,
        message="Product moved to deleted products.",
        product_id=product_id,
    )


# ============================================================
# RESTORE ADMIN PRODUCT
# ============================================================

@router.post(
    "/products/{product_id}/restore",
    response_model=AdminProductActionResponse,
    dependencies=[
        Depends(require_admin),
        Depends(require_same_origin),
    ],
)
def restore_admin_product(
    product_id: int,
) -> AdminProductActionResponse:

    try:
        with database_connection() as connection:

            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    UPDATE products
                    SET
                        product_status = 'active',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE product_id = %s
                      AND product_status = 'inactive'
                    """,
                    (product_id,),
                )

                if cursor.rowcount != 1:
                    raise HTTPException(
                        status_code=HTTPStatus.NOT_FOUND,
                        detail="Deleted product not found.",
                    )

                connection.commit()

    except HTTPException:
        raise

    except (pymysql.MySQLError, OSError, ValueError):
        logger.warning(
            "Admin product restoration is unavailable."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    except Exception:
        logger.error(
            "Unexpected Admin product restoration failure."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product service unavailable.",
        ) from None

    return AdminProductActionResponse(
        success=True,
        message="Product restored successfully.",
        product_id=product_id,
    )
