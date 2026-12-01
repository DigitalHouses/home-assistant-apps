"""Persistent Core transport. Independent of the App's MQTT and lifecycle."""
import copy
import json
import threading
import time
from concurrent.futures import Future, TimeoutError
from datetime import datetime, timezone

from .api import HAError, WS, SEGMENT, _token, _timeout, authenticate


class HAUnavailable(HAError):
    """Not sent: current connection/cache is not ready."""


class HAOutcomeUnknown(HAError):
    """Command may have executed; never automatically retry."""


class HACommandError(HAError):
    """Server rejected a command (sanitized)."""


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _expand(entity_id, item):
    context = item["c"]
    if isinstance(context, str):
        context = {"id": context, "parent_id": None, "user_id": None}
    return {"entity_id": entity_id, "state": item["s"],
            "attributes": item["a"], "context": context,
            "last_changed": _iso(item["lc"]),
            "last_updated": _iso(item.get("lu", item["lc"]))}


def _patch(old, diff):
    new = old.copy()
    plus, minus = diff.get("+", {}), diff.get("-", {})
    if "s" in plus:
        new["state"] = plus["s"]
    if "c" in plus:
        context = plus["c"]
        new["context"] = {**old["context"], **(
            {"id": context} if isinstance(context, str) else context)}
    if "lc" in plus:
        new["last_changed"] = new["last_updated"] = _iso(plus["lc"])
    elif "lu" in plus:
        new["last_updated"] = _iso(plus["lu"])
    if "a" in plus or "a" in minus:
        attrs = {**old["attributes"], **plus.get("a", {})}
        for key in minus.get("a", []):
            attrs.pop(key, None)
        new["attributes"] = attrs
    return new


_RESOURCES = {
    "config": ("core_config_updated", "get_config", dict),
    "entities": ("entity_registry_updated", "config/entity_registry/list", list),
    "devices": ("device_registry_updated", "config/device_registry/list", list),
    "areas": ("area_registry_updated", "config/area_registry/list", list),
}


class HAClient:
    """One reader, serialized sends, bounded waits; explicitly App-owned.

    Local callbacks run on the reader thread and must return promptly; never
    wait for a request from a callback. No MQTT or App readiness dependency.
    """

    def __init__(self, token=None, *, connect=None, timeout=8,
                 heartbeat=30, pong_timeout=10, reconnect_max=30, registries=False):
        self._token = _token(token)
        self._connect = connect
        self._timeout = _timeout(timeout)
        self._heartbeat = _timeout(heartbeat)
        self._pong_timeout = _timeout(pong_timeout)
        self._reconnect_max = _timeout(reconnect_max)
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._socket = None
        self._connected = False
        self._phase = "STOPPED"
        self._reason = None
        self._states = {}
        self._has_snapshot = False
        self._generation = 0
        self._id = 0
        self._pending = {}
        self._subscription = None
        self._subscription_ack = False
        self._initial_deadline = None
        self._ping = None
        self._last_pong = None
        self._listeners = []
        self._status_listeners = []
        self._resources = {
            key: {"value": None, "fresh": False, "dirty": False,
                  "error": None, "subscription": None, "request": None}
            for key in (_RESOURCES if registries else ("config",))
        }
        self._internal = {}

    @property
    def connected(self):
        with self._lock:
            return self._connected

    @property
    def ready(self):
        with self._lock:
            return self._phase == "READY"

    def status(self):
        with self._lock:
            return {"phase": self._phase, "connected": self._connected,
                    "ready": self._phase == "READY",
                    "stale": self._has_snapshot and self._phase != "READY",
                    "generation": self._generation,
                    "entities": len(self._states), "reason": self._reason,
                    "last_pong": self._last_pong,
                    "resources": {key: {"fresh": value["fresh"] and self._connected,
                                        "available": value["value"] is not None,
                                        "error": value["error"]}
                                  for key, value in self._resources.items()}}

    def _listen(self, listeners, callback):
        if not callable(callback):
            raise TypeError("Callback required")
        with self._lock:
            listeners.append(callback)

        def unsubscribe():
            with self._lock:
                if callback in listeners:
                    listeners.remove(callback)
        return unsubscribe

    def subscribe(self, callback):
        """Callback(entity_id, old_state, new_state); live updates only."""
        return self._listen(self._listeners, callback)

    def on_status(self, callback):
        """Callback(status); includes snapshot readiness and disconnection."""
        return self._listen(self._status_listeners, callback)

    def _notify(self, listeners, *args):
        with self._lock:
            callbacks = tuple(listeners)
        for callback in callbacks:
            try:
                callback(*copy.deepcopy(args))
            except Exception:
                # Consumer failure is not a transport failure.
                continue

    def _set_phase(self, phase, reason=None):
        with self._lock:
            self._phase, self._reason = phase, reason
        self._notify(self._status_listeners, self.status())

    def states(self, *, allow_stale=False):
        with self._lock:
            if self._phase != "READY" and not (allow_stale and self._has_snapshot):
                raise HAUnavailable("HA state cache unavailable")
            return copy.deepcopy(self._states)

    def state(self, entity_id, *, allow_stale=False):
        with self._lock:
            if self._phase != "READY" and not (allow_stale and self._has_snapshot):
                raise HAUnavailable("HA state cache unavailable")
            return copy.deepcopy(self._states.get(entity_id))

    def _resource(self, key, allow_stale):
        value = self._resources.get(key)
        if value is None or value["value"] is None or not (
                value["fresh"] and self._connected or allow_stale):
            raise HAUnavailable("HA resource cache unavailable: " + key)
        return copy.deepcopy(value["value"])

    def config(self, *, allow_stale=False):
        with self._lock:
            return self._resource("config", allow_stale)

    def timezone(self, *, allow_stale=False):
        return self.config(allow_stale=allow_stale).get("time_zone")

    def catalog(self, *, allow_stale=False):
        with self._lock:
            return {"states": list(self.states(allow_stale=allow_stale).values()),
                    **{key: self._resource(key, allow_stale)
                       for key in ("entities", "devices", "areas")}}

    def start(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="dh-ha-ws",
                                            daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()
        with self._lock:
            sock, thread = self._socket, self._thread
        if sock is not None:
            try:
                sock.shutdown()
            except Exception:
                pass
        if thread is not None and thread is not threading.current_thread():
            thread.join(self._timeout + 2)
            if thread.is_alive():
                raise HAError("HA client stop deadline exceeded")

    def _send_locked(self, kind, fields, future=None):
        # Caller owns lock: allocation, registration and wire order are atomic.
        self._id += 1
        ident = self._id
        if future is not None:
            self._pending[ident] = future
        try:
            self._socket.send(json.dumps({**fields, "type": kind, "id": ident},
                                         allow_nan=False))
        except Exception:
            self._pending.pop(ident, None)
            # Force reader to invalidate cache and reconnect.
            self._connected = False
            self._phase = "RECONNECTING"
            try:
                self._socket.shutdown()
            except Exception:
                pass
            raise HAOutcomeUnknown("HA WebSocket send failed") from None
        return ident

    def request(self, command_type, *, timeout=None, **fields):
        """One request, no replay. Not callable from reader-thread callbacks."""
        if threading.current_thread() is self._thread:
            raise HAError("Blocking request from HA reader callback")
        if (not isinstance(command_type, str) or not command_type or
                command_type in {"auth", "ping", "subscribe_entities",
                                 "subscribe_events", "unsubscribe_events",
                                 "supported_features"} or
                "type" in fields or "id" in fields):
            raise ValueError("Reserved or invalid HA command")
        wait = self._timeout if timeout is None else _timeout(timeout)
        # Validate before touching the wire: invalid payload is not a disconnect.
        json.dumps(fields, allow_nan=False)
        future = Future()
        with self._lock:
            if self._phase != "READY" or not self._connected or self._stop.is_set():
                raise HAUnavailable("HA connection not ready")
            ident = self._send_locked(command_type, fields, future)
        try:
            return future.result(wait)
        except TimeoutError:
            with self._lock:
                self._pending.pop(ident, None)
            raise HAOutcomeUnknown("HA command response timeout") from None

    def call_service(self, domain, service, data=None, *, target=None,
                     return_response=False, timeout=None):
        if not all(isinstance(v, str) and SEGMENT.fullmatch(v)
                   for v in (domain, service)):
            raise ValueError("Invalid HA service")
        if data is not None and not isinstance(data, dict):
            raise ValueError("Service data must be a dictionary")
        if target is not None and not isinstance(target, dict):
            raise ValueError("Service target must be a dictionary")
        fields = {"domain": domain, "service": service, "service_data": data or {},
                  "return_response": return_response}
        if target is not None:
            fields["target"] = target
        return self.request("call_service", timeout=timeout, **fields)

    def _open(self):
        if self._connect is not None:
            return self._connect(WS, timeout=self._timeout)
        import websocket
        sock = websocket.create_connection(WS, timeout=self._timeout,
                                           redirect_limit=0,
                                           http_no_proxy=["supervisor"])
        if sock.getstatus() != 101:
            sock.close()
            raise HAError("HA WebSocket upgrade failed")
        return sock

    def _disconnect(self, sock, reason, stopped=False):
        with self._lock:
            self._socket = None
            self._connected = False
            self._ping = None
            self._subscription = None
            self._subscription_ack = False
            self._initial_deadline = None
            self._last_pong = None
            self._internal.clear()
            for resource in self._resources.values():
                resource.update(fresh=False, dirty=False, error=None,
                                subscription=None, request=None)
            pending, self._pending = self._pending, {}
            self._phase = "STOPPED" if stopped else "RECONNECTING"
            self._reason = reason
        for future in pending.values():
            future.set_exception(HAOutcomeUnknown("HA connection lost"))
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
            finally:
                # websocket-client close() is a no-op after receiving a
                # peer close frame. Always release the underlying TCP socket
                # before another connection can be established.
                try:
                    sock.shutdown()
                except Exception:
                    pass
        self._notify(self._status_listeners, self.status())

    def _apply_entities(self, event):
        with self._lock:
            initial = self._phase == "SYNCING"
            if initial:
                if not self._subscription_ack or "a" not in event or event.get("c") or event.get("r"):
                    raise HAError("Invalid initial entity snapshot")
                self._states = {key: _expand(key, value)
                                for key, value in event["a"].items()}
                self._generation += 1
                self._has_snapshot = True
                self._initial_deadline = None
                self._phase, self._reason = "READY", None
                changes = []
            elif self._phase == "READY":
                changes = []
                # Stage only touched entities; malformed batches must not
                # partially update the last known-good cache.
                staged = {}
                for key, value in event.get("a", {}).items():
                    staged[key] = _expand(key, value)
                for key, diff in event.get("c", {}).items():
                    old = staged.get(key, self._states.get(key))
                    if old is None:
                        raise HAError("Entity delta without baseline")
                    staged[key] = _patch(old, diff)
                for key in event.get("r", []):
                    staged[key] = None
                for key, new in staged.items():
                    old = self._states.get(key)
                    if new is None:
                        self._states.pop(key, None)
                    else:
                        self._states[key] = new
                    if old != new:
                        changes.append((key, old, new))
            else:
                return
        if initial:
            self._notify(self._status_listeners, self.status())
        else:
            for change in changes:
                self._notify(self._listeners, *change)

    def _internal_send(self, key, operation, kind, fields):
        ident = self._send_locked(kind, fields)
        self._internal[ident] = (key, operation, time.monotonic() + self._timeout)
        return ident

    def _refresh_resource(self, key):
        resource = self._resources[key]
        resource["fresh"] = False
        resource["dirty"] = False
        resource["error"] = None
        resource["request"] = self._internal_send(
            key, "read", _RESOURCES[key][1], {})

    def _setup_resources(self):
        for key, resource in self._resources.items():
            resource["subscription"] = self._internal_send(
                key, "subscribe", "subscribe_events",
                {"event_type": _RESOURCES[key][0]})

    def _resource_event(self, ident):
        with self._lock:
            for key, resource in self._resources.items():
                if resource["subscription"] == ident:
                    resource["fresh"] = False
                    if resource["request"] is not None:
                        resource["dirty"] = True
                    else:
                        self._refresh_resource(key)
                    break
            else:
                return
        self._notify(self._status_listeners, self.status())

    def _internal_result(self, ident, message):
        with self._lock:
            item = self._internal.pop(ident, None)
            if item is None:
                return False
            key, operation, _ = item
            resource = self._resources[key]
            success = message.get("success") is True
            if operation == "subscribe":
                if success:
                    self._refresh_resource(key)
                else:
                    resource.update(subscription=None, error="Subscription rejected")
            else:
                resource["request"] = None
                result = message.get("result")
                if success and isinstance(result, _RESOURCES[key][2]):
                    if resource["dirty"]:
                        self._refresh_resource(key)
                    else:
                        resource.update(value=result, fresh=True, error=None)
                elif resource["dirty"]:
                    self._refresh_resource(key)
                else:
                    resource.update(fresh=False, error="Resource request failed")
        self._notify(self._status_listeners, self.status())
        return True

    def _expire_internal(self, now):
        expired = False
        with self._lock:
            for ident, (key, operation, deadline) in list(self._internal.items()):
                if now < deadline:
                    continue
                self._internal.pop(ident)
                resource = self._resources[key]
                if operation == "subscribe":
                    # Do not duplicate an ambiguous subscription or disturb
                    # the healthy state stream. Retry on the next reconnect.
                    resource.update(subscription=None, fresh=False,
                                    error="Subscription timeout")
                    expired = True
                    continue
                resource.update(request=None, fresh=False, error="Resource timeout")
                if resource["dirty"]:
                    self._refresh_resource(key)
                expired = True
        if expired:
            self._notify(self._status_listeners, self.status())

    def _dispatch(self, msg):
        kind, ident = msg.get("type"), msg.get("id")
        if kind == "event" and ident == self._subscription:
            self._apply_entities(msg["event"])
        elif kind == "result" and ident == self._subscription:
            if msg.get("success") is not True:
                raise HAError("HA entity subscription rejected")
            self._subscription_ack = True
        elif kind == "pong":
            with self._lock:
                if self._ping is not None and ident == self._ping[0]:
                    self._ping = None
                    self._last_pong = time.time()
        elif kind == "event":
            self._resource_event(ident)
        elif kind == "result":
            if self._internal_result(ident, msg):
                return
            with self._lock:
                future = self._pending.pop(ident, None)
            if future is not None:
                if msg.get("success") is True:
                    future.set_result(msg.get("result"))
                else:
                    future.set_exception(HACommandError("HA command rejected"))

    def _run(self):
        delay = 1
        while not self._stop.is_set():
            sock = None
            reason = "Connection lost"
            try:
                self._set_phase("CONNECTING")
                sock = self._open()
                with self._lock:
                    self._socket = sock
                authenticate(sock, self._token)
                sock.settimeout(min(1, self._heartbeat, self._pong_timeout))
                with self._lock:
                    if self._stop.is_set():
                        break
                    self._connected = True
                    self._phase = "SYNCING"
                    self._initial_deadline = time.monotonic() + self._timeout
                    self._subscription = self._send_locked("subscribe_entities", {})
                    self._setup_resources()
                self._notify(self._status_listeners, self.status())
                next_ping = time.monotonic() + self._heartbeat
                while not self._stop.is_set():
                    now = time.monotonic()
                    with self._lock:
                        if not self._connected:
                            raise HAError("HA transport failed")
                        if self._initial_deadline is not None and now >= self._initial_deadline:
                            raise HAError("Initial snapshot timeout")
                        if self._ping is not None and now >= self._ping[1]:
                            raise HAError("PONG timeout")
                        if self._ping is None and now >= next_ping:
                            ident = self._send_locked("ping", {})
                            self._ping = (ident, now + self._pong_timeout)
                            next_ping = now + self._heartbeat
                    self._expire_internal(now)
                    try:
                        raw = sock.recv()
                    except (TimeoutError, OSError) as exc:
                        if isinstance(exc, TimeoutError):
                            continue
                        raise
                    except Exception as exc:
                        # websocket-client has its own timeout type. Lazy import
                        # keeps legacy REST clients free of extra dependencies.
                        if type(exc).__name__ == "WebSocketTimeoutException":
                            continue
                        raise
                    if not raw:
                        raise HAError("HA WebSocket closed")
                    messages = json.loads(raw)
                    for message in messages if isinstance(messages, list) else [messages]:
                        self._dispatch(message)
                    if self.ready:
                        delay = 1
            except HAError as exc:
                # Never surface arbitrary connector/server errors.
                reason = str(exc) if str(exc) in {
                    "HA WebSocket handshake failed", "HA WebSocket authorization failed",
                    "HA WebSocket upgrade failed", "HA WebSocket receive failed",
                    "HA WebSocket send failed", "HA WebSocket closed",
                    "HA transport failed", "Initial snapshot timeout", "PONG timeout",
                    "HA entity subscription rejected", "Invalid initial entity snapshot",
                    "Entity delta without baseline"
                } else "HA WebSocket failure"
            except Exception:
                reason = "HA WebSocket receive/connect failure"
            finally:
                self._disconnect(sock, None if self._stop.is_set() else reason,
                                 stopped=self._stop.is_set())
            if self._stop.wait(min(delay, self._reconnect_max)):
                break
            delay = min(delay * 2, self._reconnect_max)
        if self.status()["phase"] != "STOPPED":
            self._set_phase("STOPPED")
