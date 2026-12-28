import pymysql
import pytest

from app.core import database


class FakeConnection:
    def __init__(self, rollback_error=None):
        self.rollback_error = rollback_error
        self.rollback_calls = 0
        self.close_calls = 0

    def rollback(self):
        self.rollback_calls += 1
        if self.rollback_error is not None:
            raise self.rollback_error

    def close(self):
        self.close_calls += 1


def install_connection(monkeypatch, connection):
    observed_arguments = {}

    def fake_connect(**kwargs):
        observed_arguments.update(kwargs)
        return connection

    monkeypatch.setattr(database.pymysql, "connect", fake_connect)
    return observed_arguments


def test_database_connection_rolls_back_and_closes_after_transaction_error(
    monkeypatch,
):
    connection = FakeConnection()
    observed_arguments = install_connection(monkeypatch, connection)
    transaction_error = RuntimeError("transaction failed")

    with pytest.raises(RuntimeError) as raised_error:
        with database.database_connection() as active_connection:
            assert active_connection is connection
            raise transaction_error

    assert raised_error.value is transaction_error
    assert connection.rollback_calls == 1
    assert connection.close_calls == 1
    assert observed_arguments["autocommit"] is False


def test_rollback_failure_does_not_mask_transaction_error(
    monkeypatch,
    caplog,
):
    rollback_error = pymysql.err.OperationalError("private rollback details")
    connection = FakeConnection(rollback_error=rollback_error)
    install_connection(monkeypatch, connection)
    transaction_error = RuntimeError("original transaction failure")

    with pytest.raises(RuntimeError) as raised_error:
        with database.database_connection():
            raise transaction_error

    assert raised_error.value is transaction_error
    assert connection.rollback_calls == 1
    assert connection.close_calls == 1
    assert "Database rollback failed" in caplog.text
    assert "private rollback details" not in caplog.text


def test_database_connection_closes_without_rollback_after_success(monkeypatch):
    connection = FakeConnection()
    install_connection(monkeypatch, connection)

    with database.database_connection() as active_connection:
        assert active_connection is connection

    assert connection.rollback_calls == 0
    assert connection.close_calls == 1
