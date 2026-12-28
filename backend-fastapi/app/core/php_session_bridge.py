import http.client
import ipaddress
import json
import ssl
from urllib.parse import urlsplit

from app.core.config import settings


class PhpSessionInvalid(Exception):
    pass


class PhpSessionBridgeUnavailable(Exception):
    pass


def _bridge_target(url: str) -> tuple[str, int, str, bool]:
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise PhpSessionBridgeUnavailable from error

    if (
        parsed.scheme not in {"http", "https"}
        or hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not parsed.path.startswith("/")
    ):
        raise PhpSessionBridgeUnavailable

    try:
        is_loopback = ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        is_loopback = hostname.lower() == "localhost"
    if not is_loopback:
        raise PhpSessionBridgeUnavailable

    default_port = 443 if parsed.scheme == "https" else 80
    return hostname, port or default_port, parsed.path, parsed.scheme == "https"


def introspect_php_session(
    session_cookie_name: str,
    session_cookie_value: str,
    expected_role: str,
) -> int:
    secret = settings.php_bridge_secret
    timeout = settings.php_bridge_timeout_seconds

    if (
        not settings.php_bridge_url
        or not secret
        or "\r" in secret
        or "\n" in secret
        or not 0 < timeout <= 30
        or expected_role not in {"admin", "staff"}
        or session_cookie_name
        != {
            "admin": "SINDAY_ADMIN_SESSION",
            "staff": "SINDAY_STAFF_SESSION",
        }.get(expected_role)
        or not session_cookie_value
        or len(session_cookie_value) > 256
        or any(char in session_cookie_value for char in "\r\n;")
    ):
        raise PhpSessionBridgeUnavailable

    host, port, path, use_tls = _bridge_target(settings.php_bridge_url)
    headers = {
        "Cookie": f"{session_cookie_name}={session_cookie_value}",
        "X-FastAPI-Bridge-Secret": secret,
        "X-FastAPI-Bridge-Context": expected_role,
        "Content-Length": "0",
    }

    connection = None
    try:
        if use_tls:
            connection = http.client.HTTPSConnection(
                host,
                port,
                timeout=timeout,
                context=ssl.create_default_context(),
            )
        else:
            connection = http.client.HTTPConnection(host, port, timeout=timeout)

        connection.request("POST", path, body=b"", headers=headers)
        response = connection.getresponse()

        if response.status == 401:
            raise PhpSessionInvalid
        if response.status != 200:
            raise PhpSessionBridgeUnavailable

        response_body = response.read(4097)
        if len(response_body) > 4096:
            raise PhpSessionBridgeUnavailable
        try:
            payload = json.loads(response_body)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PhpSessionBridgeUnavailable from error

        if not isinstance(payload, dict):
            raise PhpSessionBridgeUnavailable
        user_id = payload.get("user_id")
        if type(user_id) is not int or user_id < 1:
            raise PhpSessionBridgeUnavailable
        return user_id
    except (OSError, http.client.HTTPException, ssl.SSLError) as error:
        raise PhpSessionBridgeUnavailable from error
    finally:
        if connection is not None:
            connection.close()
