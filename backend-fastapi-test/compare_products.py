from datetime import date, datetime, time, timedelta
from decimal import Decimal
import json
from pathlib import Path
import sys

import pymysql
from dotenv import dotenv_values
from pymysql.cursors import DictCursor


PRODUCTION_DATABASE = "sinday_store_pos"
TEST_DATABASE = "sinday_store_pos_test"
PRODUCTION_ENV_FILE = Path(r"C:\xampp\private\sinday-fastapi.env")
TEST_OPTION_FILE = Path(r"C:\xampp\private\database-backups\restore-client.cnf")


class ComparisonError(Exception):
    pass


def connect_production():
    if not PRODUCTION_ENV_FILE.is_file():
        raise ComparisonError("Production settings file is unavailable.")

    settings = dotenv_values(PRODUCTION_ENV_FILE, interpolate=False)

    if settings.get("DB_NAME") != PRODUCTION_DATABASE:
        raise ComparisonError("Production database setting did not match.")

    required = ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD")
    if any(settings.get(key) is None for key in required):
        raise ComparisonError("Required production settings are unavailable.")

    try:
        port = int(settings["DB_PORT"])
    except (TypeError, ValueError) as exc:
        raise ComparisonError("Production port setting is invalid.") from exc

    if not settings["DB_HOST"] or not settings["DB_USER"] or not 1 <= port <= 65535:
        raise ComparisonError("Required production settings are invalid.")

    return pymysql.connect(
        host=settings["DB_HOST"],
        port=port,
        user=settings["DB_USER"],
        password=settings["DB_PASSWORD"],
        database=PRODUCTION_DATABASE,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=5,
    )


def connect_test():
    if not TEST_OPTION_FILE.is_file():
        raise ComparisonError("Test restore credentials are unavailable.")

    return pymysql.connect(
        read_default_file=str(TEST_OPTION_FILE),
        read_default_group="client",
        database=TEST_DATABASE,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=5,
    )


def read_connection_identity(connection):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT DATABASE() AS database_name,
                   VERSION() AS server_version,
                   @@hostname AS server_host,
                   @@port AS server_port,
                   @@server_id AS server_id,
                   @@session.time_zone AS session_time_zone
            """
        )
        result = cursor.fetchone()

    if result is None:
        raise ComparisonError("Database identity could not be verified.")
    return result


def verify_connections(production, test):
    production_identity = read_connection_identity(production)
    test_identity = read_connection_identity(test)

    if production_identity["database_name"] != PRODUCTION_DATABASE:
        raise ComparisonError("Production connection selected the wrong database.")
    if test_identity["database_name"] != TEST_DATABASE:
        raise ComparisonError("Test connection selected the wrong database.")

    for identity in (production_identity, test_identity):
        if not str(identity["server_version"]).startswith("10.4.32-MariaDB"):
            raise ComparisonError("Unexpected MariaDB server version.")

    server_fields = (
        "server_version",
        "server_host",
        "server_port",
        "server_id",
    )
    if any(
        production_identity[field] != test_identity[field]
        for field in server_fields
    ):
        raise ComparisonError("Connections do not point to the same MariaDB server.")

    if (
        production_identity["session_time_zone"]
        != test_identity["session_time_zone"]
    ):
        raise ComparisonError("Connection session time zones do not match.")


def json_value(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    raise TypeError("Unsupported product value type.")


def compare_products():
    production = None
    test = None

    try:
        production = connect_production()
        test = connect_test()

        # Verify the selected databases and server identity before table queries.
        verify_connections(production, test)

        with production.cursor() as cursor:
            cursor.execute(
                "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY"
            )
        with test.cursor() as cursor:
            cursor.execute(
                "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY"
            )

        production_query = (
            "SELECT * FROM `sinday_store_pos`.`products` "
            "ORDER BY `product_id`"
        )
        test_query = (
            "SELECT * FROM `sinday_store_pos_test`.`products` "
            "ORDER BY `product_id`"
        )

        with production.cursor() as cursor:
            cursor.execute(production_query)
            production_columns = tuple(item[0] for item in cursor.description)
            production_rows = cursor.fetchall()

        with test.cursor() as cursor:
            cursor.execute(test_query)
            test_columns = tuple(item[0] for item in cursor.description)
            test_rows = cursor.fetchall()

        if production_columns != test_columns:
            raise ComparisonError("The products table columns do not match.")
        if (
            "product_id" not in production_columns
            or "product_name" not in production_columns
        ):
            raise ComparisonError("Required product identity columns are missing.")

        production_by_id = {row["product_id"]: row for row in production_rows}
        test_by_id = {row["product_id"]: row for row in test_rows}

        if production_by_id.keys() != test_by_id.keys():
            raise ComparisonError(
                "Product IDs differ; changed-record output was withheld."
            )

        changes = []
        for product_id in sorted(production_by_id):
            production_row = production_by_id[product_id]
            test_row = test_by_id[product_id]

            differing_columns = [
                {
                    "column": column,
                    "production_value": production_row[column],
                    "test_value": test_row[column],
                }
                for column in production_columns
                if production_row[column] != test_row[column]
            ]

            if differing_columns:
                changes.append(
                    {
                        "product_id": product_id,
                        "product_name": production_row["product_name"],
                        "differing_columns": differing_columns,
                    }
                )

        return changes
    finally:
        for connection in (production, test):
            if connection is not None:
                try:
                    connection.rollback()
                except pymysql.MySQLError:
                    pass
                finally:
                    connection.close()


if __name__ == "__main__":
    try:
        changed_products = compare_products()
        print(
            json.dumps(
                changed_products,
                ensure_ascii=False,
                default=json_value,
                separators=(",", ":"),
            )
        )
    except (
        ComparisonError,
        OSError,
        ValueError,
        TypeError,
        pymysql.MySQLError,
    ):
        print(
            "Comparison aborted; no credentials or row data were emitted.",
            file=sys.stderr,
        )
        raise SystemExit(2)
