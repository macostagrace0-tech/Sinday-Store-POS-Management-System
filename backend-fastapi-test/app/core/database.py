from contextlib import contextmanager
import logging
from typing import Iterator

import pymysql
from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from app.core.config import settings

logger = logging.getLogger(__name__)


@contextmanager
def database_connection() -> Iterator[Connection]:
    connection = pymysql.connect(
        host=settings.database_host,
        port=settings.database_port,
        user=settings.database_user,
        password=settings.database_password,
        database=settings.database_name,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=5,
    )
    try:
        yield connection
    except BaseException:
        try:
            connection.rollback()
        except BaseException:
            logger.warning("Database rollback failed while handling an earlier error.")
        try:
            connection.close()
        except BaseException:
            logger.warning(
                "Database connection close failed while handling an earlier error."
            )
        raise
    else:
        try:
            connection.close()
        except Exception:
            logger.warning(
                "Database connection close failed after the operation completed."
            )
