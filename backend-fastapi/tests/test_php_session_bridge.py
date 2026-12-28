import json
from types import SimpleNamespace

import pytest

from app.core import php_session_bridge as bridge


class FakeResponse:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self.body = body

    def read(self, amount: int) -> bytes:
        return self.body[:amount]


class FakeConnection:
    def __init__(self, response: FakeResponse):
        self.response = response
        self.request_args = None
        self.closed = False

    def request(self, method, path, body=None, headers=None):
        self.request_args = (method, path, body, headers)

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


def configure(monkeypatch, url="http://127.0.0.1/auth/fastapi_session_introspect.php"):
    monkeypatch.setattr(
        bridge,
        "settings",
        SimpleNamespace(
            php_bridge_url=url,
            php_bridge_secret="test-only-not-a-real-secret",
            php_bridge_timeout_seconds=3.0,
        ),
    )


def test_bridge_forwards_only_selected_session_cookie_and_context(monkeypatch):
    configure(monkeypatch)
    connection = FakeConnection(FakeResponse(200, json.dumps({"user_id": 42}).encode()))
    monkeypatch.setattr(bridge.http.client, "HTTPConnection", lambda *args, **kwargs: connection)

    user_id = bridge.introspect_php_session(
        "SINDAY_ADMIN_SESSION",
        "opaque-test-session",
        "admin",
    )

    assert user_id == 42
    method, path, body, headers = connection.request_args
    assert method == "POST"
    assert path == "/auth/fastapi_session_introspect.php"
    assert body == b""
    assert headers["Cookie"] == "SINDAY_ADMIN_SESSION=opaque-test-session"
    assert headers["X-FastAPI-Bridge-Context"] == "admin"
    assert headers["X-FastAPI-Bridge-Secret"] == "test-only-not-a-real-secret"
    assert connection.closed


def test_bridge_rejects_non_loopback_target_before_connecting(monkeypatch):
    configure(monkeypatch, "http://example.invalid/auth/fastapi_session_introspect.php")
    monkeypatch.setattr(
        bridge.http.client,
        "HTTPConnection",
        lambda *args, **kwargs: pytest.fail("A non-loopback target must not be contacted."),
    )

    with pytest.raises(bridge.PhpSessionBridgeUnavailable):
        bridge.introspect_php_session("SINDAY_STAFF_SESSION", "opaque-test-session", "staff")


def test_bridge_rejects_cookie_and_context_mismatch(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(
        bridge.http.client,
        "HTTPConnection",
        lambda *args, **kwargs: pytest.fail("A mismatched cookie must not be forwarded."),
    )

    with pytest.raises(bridge.PhpSessionBridgeUnavailable):
        bridge.introspect_php_session(
            "SINDAY_ADMIN_SESSION",
            "opaque-test-session",
            "staff",
        )


def test_bridge_maps_invalid_session_and_bad_responses(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(
        bridge.http.client,
        "HTTPConnection",
        lambda *args, **kwargs: FakeConnection(FakeResponse(401, b"{}")),
    )
    with pytest.raises(bridge.PhpSessionInvalid):
        bridge.introspect_php_session("SINDAY_STAFF_SESSION", "opaque-test-session", "staff")

    monkeypatch.setattr(
        bridge.http.client,
        "HTTPConnection",
        lambda *args, **kwargs: FakeConnection(FakeResponse(200, b"not-json")),
    )
    with pytest.raises(bridge.PhpSessionBridgeUnavailable):
        bridge.introspect_php_session("SINDAY_STAFF_SESSION", "opaque-test-session", "staff")


def test_bridge_fails_closed_when_private_configuration_is_missing(monkeypatch):
    monkeypatch.setattr(
        bridge,
        "settings",
        SimpleNamespace(
            php_bridge_url="http://127.0.0.1/auth/fastapi_session_introspect.php",
            php_bridge_secret="",
            php_bridge_timeout_seconds=3.0,
        ),
    )

    with pytest.raises(bridge.PhpSessionBridgeUnavailable):
        bridge.introspect_php_session("SINDAY_STAFF_SESSION", "opaque-test-session", "staff")
