"""Read-only verifier for the Sinday Store production/test database copy.

This script only reads metadata and table rows. It never writes, repairs, or
synchronizes either database. Run it only when production writes are quiescent:
the two independent read-only snapshots are consistent individually, but are
not guaranteed to represent the exact same instant.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymysql
from dotenv import dotenv_values
from pymysql.connections import Connection
from pymysql.cursors import DictCursor, SSCursor


PRODUCTION_DATABASE = "sinday_store_pos"
TEST_DATABASE = "sinday_store_pos_test"
PRODUCTION_ENV_FILE = Path(r"C:\xampp\private\sinday-fastapi.env")
TEST_OPTION_FILE = Path(
    r"C:\xampp\private\database-backups\restore-client.cnf"
)

TABLE_PRIMARY_KEYS = {
    "categories": ("category_id",),
    "inventory_logs": ("log_id",),
    "notifications": ("notification_id",),
    "products": ("product_id",),
    "sales": ("sale_id",),
    "sale_details": ("detail_id",),
    "users": ("user_id",),
}

COLUMN_METADATA_FIELDS = (
    "COLUMN_NAME",
    "ORDINAL_POSITION",
    "COLUMN_TYPE",
    "IS_NULLABLE",
    "COLUMN_DEFAULT",
    "EXTRA",
    "DATA_TYPE",
    "NUMERIC_PRECISION",
    "NUMERIC_SCALE",
    "DATETIME_PRECISION",
    "CHARACTER_SET_NAME",
    "COLLATION_NAME",
)


class VerificationError(Exception):
    """Raised when a safe, comparable database state cannot be established."""


def _frame(value: bytes) -> bytes:
    """Length-prefix a byte string so adjacent values cannot be ambiguous."""
    return len(value).to_bytes(8, byteorder="big") + value


def _encode_value(value: Any) -> bytes:
    """Encode a PyMySQL value with a type marker and an explicit byte length."""
    if value is None:
        return b"N" + _frame(b"")
    if isinstance(value, bool):
        tag, payload = b"B", (b"1" if value else b"0")
    elif isinstance(value, int):
        tag, payload = b"I", str(value).encode("ascii")
    elif isinstance(value, Decimal):
        tag, payload = b"D", format(value, "f").encode("ascii")
    elif isinstance(value, float):
        tag, payload = b"F", value.hex().encode("ascii")
    elif isinstance(value, datetime):
        tag, payload = b"T", value.isoformat(timespec="microseconds").encode("ascii")
    elif isinstance(value, date):
        tag, payload = b"A", value.isoformat().encode("ascii")
    elif isinstance(value, time):
        tag, payload = b"H", value.isoformat(timespec="microseconds").encode("ascii")
    elif isinstance(value, timedelta):
        total_microseconds = (
            (value.days * 86_400 + value.seconds) * 1_000_000
            + value.microseconds
        )
        tag, payload = b"U", str(total_microseconds).encode("ascii")
    elif isinstance(value, str):
        tag, payload = b"S", value.encode("utf-8")
    elif isinstance(value, (bytes, bytearray, memoryview)):
        tag, payload = b"Y", bytes(value)
    else:
        raise VerificationError("Unsupported database value type.")

    return tag + _frame(payload)


def _canonical_row(row: tuple[Any, ...]) -> bytes:
    return b"".join(_frame(_encode_value(value)) for value in row)


def _new_table_digest(
    table_name: str,
    columns: list[dict[str, Any]],
    primary_key: tuple[str, ...],
) -> Any:
    digest = hashlib.sha256()
    digest.update(_frame(b"sinday-store-row-copy-v1"))
    digest.update(_frame(table_name.encode("utf-8")))
    schema_header = {
        "columns": [
            [column[field] for field in COLUMN_METADATA_FIELDS]
            for column in columns
        ],
        "primary_key": primary_key,
    }
    digest.update(
        _frame(
            json.dumps(
                schema_header,
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("ascii")
        )
    )
    return digest


def _load_production_settings() -> dict[str, Any]:
    if not PRODUCTION_ENV_FILE.is_file():
        raise VerificationError("Production settings file is unavailable.")

    settings = dotenv_values(PRODUCTION_ENV_FILE, interpolate=False)
    if settings.get("DB_NAME") != PRODUCTION_DATABASE:
        raise VerificationError("Production database name does not match.")

    required = ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD")
    if any(settings.get(key) is None for key in required):
        raise VerificationError("Required production settings are unavailable.")

    try:
        port = int(settings["DB_PORT"])
    except (TypeError, ValueError) as exc:
        raise VerificationError("Production port setting is invalid.") from exc

    if not settings["DB_HOST"] or not settings["DB_USER"] or not 1 <= port <= 65535:
        raise VerificationError("Required production settings are invalid.")

    return {
        "host": settings["DB_HOST"],
        "port": port,
        "user": settings["DB_USER"],
        "password": settings["DB_PASSWORD"],
    }


def _connect_production() -> Connection:
    settings = _load_production_settings()
    return pymysql.connect(
        **settings,
        database=PRODUCTION_DATABASE,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=5,
    )


def _connect_test() -> Connection:
    if not TEST_OPTION_FILE.is_file():
        raise VerificationError("Test restore credentials are unavailable.")

    return pymysql.connect(
        read_default_file=str(TEST_OPTION_FILE),
        read_default_group="client",
        database=TEST_DATABASE,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=5,
    )


def _connection_identity(connection: Connection) -> dict[str, Any]:
    with connection.cursor(DictCursor) as cursor:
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
        raise VerificationError("Database identity could not be verified.")
    return result


def _read_only_snapshot(connection: Connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")


def _read_schema(
    connection: Connection,
    database: str,
) -> tuple[
    dict[str, list[dict[str, Any]]],
    dict[str, tuple[str, ...]],
    dict[str, str | None],
]:
    tables = tuple(TABLE_PRIMARY_KEYS)
    placeholders = ", ".join(["%s"] * len(tables))
    columns_by_table: dict[str, list[dict[str, Any]]] = {
        table: [] for table in tables
    }
    primary_keys: dict[str, list[tuple[int, str]]] = {
        table: [] for table in tables
    }
    engines: dict[str, str | None] = {}

    with connection.cursor(DictCursor) as cursor:
        cursor.execute(
            f"""
            SELECT TABLE_NAME, COLUMN_NAME, ORDINAL_POSITION, COLUMN_TYPE,
                   IS_NULLABLE, COLUMN_DEFAULT, EXTRA, DATA_TYPE,
                   NUMERIC_PRECISION, NUMERIC_SCALE, DATETIME_PRECISION,
                   CHARACTER_SET_NAME, COLLATION_NAME
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN ({placeholders})
            ORDER BY TABLE_NAME, ORDINAL_POSITION
            """,
            (database, *tables),
        )
        for row in cursor.fetchall():
            columns_by_table[row["TABLE_NAME"]].append(row)

        cursor.execute(
            f"""
            SELECT TABLE_NAME, COLUMN_NAME, ORDINAL_POSITION
            FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA = %s
              AND CONSTRAINT_NAME = 'PRIMARY'
              AND TABLE_NAME IN ({placeholders})
            ORDER BY TABLE_NAME, ORDINAL_POSITION
            """,
            (database, *tables),
        )
        for row in cursor.fetchall():
            primary_keys[row["TABLE_NAME"]].append(
                (row["ORDINAL_POSITION"], row["COLUMN_NAME"])
            )

        cursor.execute(
            f"""
            SELECT TABLE_NAME, ENGINE
            FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN ({placeholders})
            ORDER BY TABLE_NAME
            """,
            (database, *tables),
        )
        for row in cursor.fetchall():
            engines[row["TABLE_NAME"]] = row["ENGINE"]

    if any(not columns_by_table[table] for table in tables):
        raise VerificationError("A required table or its columns are missing.")

    ordered_keys = {
        table: tuple(
            column
            for _, column in sorted(primary_keys[table], key=lambda item: item[0])
        )
        for table in tables
    }
    if ordered_keys != TABLE_PRIMARY_KEYS:
        raise VerificationError("Primary keys do not match the expected schema.")
    if any(engines.get(table) != "InnoDB" for table in tables):
        raise VerificationError("All tables must use InnoDB.")

    return columns_by_table, ordered_keys, engines


def _schema_signature(
    columns_by_table: dict[str, list[dict[str, Any]]],
    primary_keys: dict[str, tuple[str, ...]],
    engines: dict[str, str | None],
) -> tuple[Any, ...]:
    return tuple(
        (
            table,
            tuple(
                tuple(column[field] for field in COLUMN_METADATA_FIELDS)
                for column in columns_by_table[table]
            ),
            primary_keys[table],
            engines[table],
        )
        for table in TABLE_PRIMARY_KEYS
    )


def _row_key(row: tuple[Any, ...], key_indexes: tuple[int, ...]) -> tuple[Any, ...]:
    return tuple(row[index] for index in key_indexes)


def _compare_table(
    source: Connection,
    test: Connection,
    table: str,
    source_columns: list[dict[str, Any]],
    test_columns: list[dict[str, Any]],
    primary_key: tuple[str, ...],
) -> dict[str, Any]:
    column_names = tuple(column["COLUMN_NAME"] for column in source_columns)
    key_indexes = tuple(column_names.index(key) for key in primary_key)
    source_digest = _new_table_digest(table, source_columns, primary_key)
    test_digest = _new_table_digest(table, test_columns, primary_key)
    source_count = test_count = 0
    missing_in_test = extra_in_test = changed = 0

    source_query = (
        f"SELECT * FROM `{PRODUCTION_DATABASE}`.`{table}` "
        f"ORDER BY {', '.join(f'`{key}`' for key in primary_key)}"
    )
    test_query = (
        f"SELECT * FROM `{TEST_DATABASE}`.`{table}` "
        f"ORDER BY {', '.join(f'`{key}`' for key in primary_key)}"
    )

    with source.cursor(SSCursor) as source_cursor, test.cursor(SSCursor) as test_cursor:
        source_cursor.execute(source_query)
        test_cursor.execute(test_query)
        source_row = source_cursor.fetchone()
        test_row = test_cursor.fetchone()

        while source_row is not None or test_row is not None:
            if test_row is None or (
                source_row is not None
                and _row_key(source_row, key_indexes)
                < _row_key(test_row, key_indexes)
            ):
                source_payload = _canonical_row(source_row)
                source_digest.update(_frame(source_payload))
                source_count += 1
                missing_in_test += 1
                source_row = source_cursor.fetchone()
                continue

            if source_row is None or (
                test_row is not None
                and _row_key(test_row, key_indexes)
                < _row_key(source_row, key_indexes)
            ):
                test_payload = _canonical_row(test_row)
                test_digest.update(_frame(test_payload))
                test_count += 1
                extra_in_test += 1
                test_row = test_cursor.fetchone()
                continue

            source_payload = _canonical_row(source_row)
            test_payload = _canonical_row(test_row)
            source_digest.update(_frame(source_payload))
            test_digest.update(_frame(test_payload))
            source_count += 1
            test_count += 1
            if source_payload != test_payload:
                changed += 1
            source_row = source_cursor.fetchone()
            test_row = test_cursor.fetchone()

    return {
        "table": table,
        "source_rows": source_count,
        "test_rows": test_count,
        "missing_in_test": missing_in_test,
        "extra_in_test": extra_in_test,
        "changed": changed,
        "source_sha256": source_digest.hexdigest(),
        "test_sha256": test_digest.hexdigest(),
    }


def _verify() -> list[dict[str, Any]]:
    source: Connection | None = None
    test: Connection | None = None
    try:
        source = _connect_production()
        test = _connect_test()

        source_identity = _connection_identity(source)
        test_identity = _connection_identity(test)

        if source_identity["database_name"] != PRODUCTION_DATABASE:
            raise VerificationError("Production connection selected the wrong database.")
        if test_identity["database_name"] != TEST_DATABASE:
            raise VerificationError("Test connection selected the wrong database.")

        for identity in (source_identity, test_identity):
            if not str(identity["server_version"]).startswith("10.4.32-MariaDB"):
                raise VerificationError("Unexpected MariaDB server version.")

        server_fields = ("server_version", "server_host", "server_port", "server_id")
        if any(source_identity[field] != test_identity[field] for field in server_fields):
            raise VerificationError("Connections do not point to the same MariaDB server.")
        if source_identity["session_time_zone"] != test_identity["session_time_zone"]:
            raise VerificationError("Connection time zones do not match.")

        _read_only_snapshot(source)
        _read_only_snapshot(test)

        source_columns, source_keys, source_engines = _read_schema(
            source, PRODUCTION_DATABASE
        )
        test_columns, test_keys, test_engines = _read_schema(test, TEST_DATABASE)
        if _schema_signature(source_columns, source_keys, source_engines) != (
            _schema_signature(test_columns, test_keys, test_engines)
        ):
            raise VerificationError("Source and test table schemas do not match.")

        return [
            _compare_table(
                source,
                test,
                table,
                source_columns[table],
                test_columns[table],
                source_keys[table],
            )
            for table in TABLE_PRIMARY_KEYS
        ]
    finally:
        for connection in (source, test):
            if connection is not None:
                try:
                    connection.rollback()
                except pymysql.MySQLError:
                    pass
                finally:
                    connection.close()


def main() -> int:
    try:
        results = _verify()
    except pymysql.MySQLError as exc:
        error_code = exc.args[0] if exc.args else "unknown"
        print(f"Verification aborted: MariaDB error code {error_code}.", file=sys.stderr)
        return 2
    except (OSError, ValueError, VerificationError):
        print("Verification aborted: configuration, schema, or read-only check failed.", file=sys.stderr)
        return 2

    print(
        "table source_rows test_rows missing_in_test extra_in_test changed "
        "source_sha256 test_sha256"
    )
    for result in results:
        print(
            "{table} {source_rows} {test_rows} {missing_in_test} {extra_in_test} "
            "{changed} {source_sha256} {test_sha256}".format(**result)
        )

    if any(
        result["missing_in_test"]
        or result["extra_in_test"]
        or result["changed"]
        or result["source_sha256"] != result["test_sha256"]
        for result in results
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
