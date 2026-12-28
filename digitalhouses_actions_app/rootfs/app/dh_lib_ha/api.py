"""Local Supervisor proxy, bounded REST and caller-owned WebSocket sessions."""
import json
import math
import os
import re
import time
from urllib import request, error

CORE = "http://supervisor/core/api"
SUPERVISOR = "http://supervisor"
WS = "ws://supervisor/core/websocket"
MAX_BODY = 16 * 1024 * 1024
SEGMENT = re.compile(r"[a-z0-9_]+")
ENTITY = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")


class HAError(RuntimeError):
    """Sanitized failure; never contains credentials or response body."""


def _token(token):
    value = os.environ.get("SUPERVISOR_TOKEN", "") if token is None else token
    if not isinstance(value, str) or not value.strip() or "\r" in value or "\n" in value:
        raise HAError("SUPERVISOR_TOKEN unavailable")
    return value


def _timeout(value):
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError("Positive finite timeout required")
    return value


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HAError("HA API redirect refused")


class _REST:
    def __init__(self, token=None, *, timeout=5, opener=None):
        self._token = _token(token)
        self.timeout = _timeout(timeout)
        self._open = opener or request.build_opener(request.ProxyHandler({}), _NoRedirect()).open

    def _request(self, url, payload=None):
        try:
            body = None if payload is None else json.dumps(payload, allow_nan=False).encode()
            req = request.Request(url, data=body, headers={
                "Authorization": "Bearer " + self._token,
                "Content-Type": "application/json",
                "Accept": "application/json",
            }, method="GET" if body is None else "POST")
            with self._open(req, timeout=self.timeout) as response:
                if not 200 <= response.status < 300:
                    raise HAError("HA API HTTP failure")
                raw = response.read(MAX_BODY + 1)
                if len(raw) > MAX_BODY:
                    raise HAError("HA API response too large")
                return json.loads(raw) if raw else None
        except error.HTTPError as exc:
            raise HAError("HA API HTTP " + str(exc.code)) from None
        except (OSError, ValueError, TypeError, RecursionError):
            raise HAError("HA API request failed") from None


def _shape(value, kind):
    if not isinstance(value, kind):
        raise HAError("Unexpected HA API response")
    return value


class CoreAPI(_REST):
    def config(self):
        return _shape(self._request(CORE + "/config"), dict)

    def timezone(self):
        return self.config().get("time_zone")

    def states(self):
        return _shape(self._request(CORE + "/states"), list)

    def state(self, entity_id):
        if not isinstance(entity_id, str) or not ENTITY.fullmatch(entity_id):
            raise ValueError("Invalid entity ID")
        value = _shape(self._request(CORE + "/states/" + entity_id), dict)
        if value.get("entity_id") != entity_id:
            raise HAError("Unexpected HA entity")
        return value

    def call_service(self, domain, service, data, *, return_response=False):
        if not all(isinstance(v, str) and SEGMENT.fullmatch(v) for v in (domain, service)):
            raise ValueError("Invalid service")
        if not isinstance(data, dict):
            raise ValueError("Service data must be a dictionary")
        suffix = "?return_response" if return_response else ""
        return self._request(CORE + "/services/" + domain + "/" + service + suffix, data)

    def check_config(self):
        return _shape(self._request(CORE + "/config/core/check_config", {}), dict).get("result") == "valid"

    def reload_configuration(self):
        return _shape(self.call_service("homeassistant", "reload_all", {}), list)


class SupervisorAPI(_REST):
    """Native Supervisor reads and explicit self restart; no self update."""
    def _info(self, path):
        value = _shape(self._request(SUPERVISOR + path), dict)
        if value.get("result") != "ok":
            raise HAError("Supervisor request failed")
        return _shape(value.get("data"), dict)

    def info(self):
        return self._info("/info")

    def core_info(self):
        return self._info("/core/info")

    def app_info(self):
        return self._info("/addons/self/info")

    def app_management_info(self):
        """Project only management facts from this App's own Supervisor info."""
        data = self.app_info()
        slug = data.get("slug")
        if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9_-]{1,160}", slug):
            raise HAError("Unexpected Supervisor App identity")
        def version(key):
            value = data.get(key)
            return value if isinstance(value, str) and 0 < len(value) <= 128 and value.isascii() and value.isprintable() else None
        available = data.get("update_available")
        return dict(slug=slug, version=version("version"),
                    version_latest=version("version_latest"),
                    update_available=available if type(available) is bool else None)

    def restart_self(self):
        """Explicit native self restart; accepted does not mean restarted."""
        value = _shape(self._request(SUPERVISOR + "/addons/self/restart", {}), dict)
        if value.get("result") != "ok":
            raise HAError("Supervisor restart request failed")
        return True


def _receive(socket):
    try:
        return _shape(json.loads(socket.recv()), dict)
    except Exception:
        raise HAError("HA WebSocket receive failed") from None


def _send(socket, value):
    try:
        socket.send(json.dumps(value, allow_nan=False))
    except Exception:
        raise HAError("HA WebSocket send failed") from None


def authenticate(socket, token=None):
    """Authenticate a fresh caller-owned synchronous socket."""
    token = _token(token)
    if _receive(socket).get("type") != "auth_required":
        raise HAError("HA WebSocket handshake failed")
    _send(socket, {"type": "auth", "access_token": token})
    if _receive(socket).get("type") != "auth_ok":
        raise HAError("HA WebSocket authorization failed")


def command(socket, request_id, command_type, *, timeout=8, on_message=None, **fields):
    """One request on a dedicated, single-reader socket; forward unrelated messages.

    Caller sets a bounded socket receive timeout and owns lifecycle/reconnect.
    No automatic retry of mutations. Subscription events are delivered to the caller.
    """
    if type(request_id) is not int or request_id <= 0 or not isinstance(command_type, str) or not command_type or "id" in fields or "type" in fields:
        raise ValueError("Invalid HA WebSocket command")
    deadline = time.monotonic() + _timeout(timeout)
    _send(socket, {**fields, "id": request_id, "type": command_type})
    while time.monotonic() < deadline:
        answer = _receive(socket)
        if answer.get("id") == request_id and answer.get("type") == "result":
            if answer.get("success") is not True:
                raise HAError("HA WebSocket command failed")
            return answer.get("result")
        if on_message is not None:
            on_message(answer)
        else:
            raise HAError("Unexpected HA WebSocket message")
    raise HAError("HA WebSocket response deadline exceeded")


class RegistryAPI:
    """Read-only, on-demand registry snapshots using a supplied or native socket."""
    def __init__(self, token=None, *, timeout=8, connect=None):
        self._token = _token(token)
        self.timeout = _timeout(timeout)
        self._connect = connect

    def fetch(self, *commands):
        allowed = {"get_states", "config/entity_registry/list",
                   "config/entity_registry/list_for_display",
                   "config/device_registry/list", "config/area_registry/list"}
        if not commands or any(c not in allowed for c in commands):
            raise ValueError("Unsupported registry command")
        try:
            connect = self._connect
            if connect is None:
                import websocket
                sock = websocket.create_connection(
                    WS, timeout=self.timeout, redirect_limit=0,
                    http_no_proxy=["supervisor"])
                if sock.getstatus() != 101:
                    sock.close()
                    raise HAError("HA WebSocket upgrade failed")
            else:
                sock = connect(WS, timeout=self.timeout)
        except Exception:
            raise HAError("HA WebSocket connection unavailable") from None
        try:
            authenticate(sock, self._token)
            return tuple(_shape(command(sock, i, c, timeout=self.timeout),
                                (dict, list) if c.endswith("list_for_display") else list)
                         for i, c in enumerate(commands, 1))
        finally:
            try:
                sock.close()
            except Exception:
                pass

    def catalog(self):
        states, entities, devices, areas = self.fetch(
            "get_states", "config/entity_registry/list",
            "config/device_registry/list", "config/area_registry/list")
        return {"states": states, "entities": entities, "devices": devices, "areas": areas}
