"""Persistent Core transport. Independent of the App's MQTT and lifecycle."""
import copy
from collections import deque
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

    State/status callbacks run on the reader thread and must return promptly;
    never wait for a request from those callbacks. Public event callbacks run on
    a separate bounded FIFO dispatcher. No MQTT or App readiness dependency.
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
        self._retry_wake = threading.Event()
        self._reconnect_due = None
        self._connected_since = None
        self._last_response = None
        self._connections = 0
        self._last_error = None
        self._state_loaded_at = None
        self._state_started = None
        self._state_duration = None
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
        self._status_dirty = False
        self._resources = {
            key: {"value": None, "fresh": False, "dirty": False,
                  "error": None, "subscription": None, "request": None}
            for key in (_RESOURCES if registries else ("config",))
        }
        self._internal = {}
        self._resource_retry = {}
        self._event_listeners = {}
        self._event_wire = {}
        self._event_commands = {}
        self._event_retry = {}
        self._event_queue = deque()
        self._event_condition = threading.Condition(self._lock)
        self._event_epoch = 0
        self._event_worker = None
        self._event_dropped = 0
        self._event_callback_errors = 0
        self._event_queue_limit = 1024
        self._resource_events = {_RESOURCES[key][0]: key for key in self._resources}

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
            now = time.monotonic()
            events = self._event_status_locked()
            resources = {key: {
                "fresh": value["fresh"] and self._connected,
                "available": value["value"] is not None,
                "error": value["error"],
                "count": len(value["value"]) if isinstance(value["value"], list) else None,
                "last_loaded": value.get("last_loaded"),
                "load_duration": value.get("load_duration"),
                "retry_in": max(0, self._resource_retry[key] - now)
                    if key in self._resource_retry else None,
            } for key, value in self._resources.items()}
            states_ready = self._phase == "READY"
            cache_ready = states_ready and all(r["fresh"] for r in resources.values())
            subscriptions_ready = self._connected and self._subscription_ack and all(
                event["state"] == "active" for event in events.values()
                if event["listeners"] or event["shared_internal"])
            deadlines = list(self._resource_retry.values()) + list(self._event_retry.values())
            if self._reconnect_due is not None:
                deadlines.append(self._reconnect_due)
            retry_in = max(0, min(deadlines) - now) if deadlines else None
            return {"phase": self._phase, "connected": self._connected,
                    "ready": self._phase == "READY",
                    "stale": self._has_snapshot and self._phase != "READY",
                    "generation": self._generation,
                    "entities": len(self._states), "reason": self._reason,
                    "last_pong": self._last_pong,
                    "events": events,
                    "cache_ready": cache_ready,
                    "subscriptions_ready": subscriptions_ready,
                    "ha_ready": cache_ready and subscriptions_ready,
                    "connected_since": self._connected_since,
                    "last_response": self._last_response,
                    "reconnect_count": max(0, self._connections - 1),
                    "last_error": self._last_error,
                    "retry_interval": self._reconnect_max,
                    "retry_in": retry_in,
                    "retry_at": time.time() + retry_in if retry_in is not None else None,
                    "state_subscription": {
                        "state": ("active" if self._subscription_ack else "subscribing"
                                  if self._subscription is not None else "waiting"),
                    },
                    "state_cache": {"fresh": states_ready, "available": self._has_snapshot,
                                    "count": len(self._states),
                                    "last_loaded": self._state_loaded_at,
                                    "load_duration": self._state_duration},
                    "event_dispatch": {"queued": len(self._event_queue),
                                       "dropped": self._event_dropped,
                                       "callback_errors": self._event_callback_errors},
                    "resources": resources}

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

    def subscribe_event(self, event_type, callback):
        """Register callback(event), receiving the original HA event object.

        Each registration is independent. The returned function is idempotent;
        an already running callback may finish after unsubscribe. No replay.
        """
        if not isinstance(event_type, str) or not event_type.strip() or event_type == "*":
            raise ValueError("Specific HA event type required")
        if not callable(callback):
            raise TypeError("Callback required")
        token = object()
        with self._lock:
            self._event_listeners.setdefault(event_type, {})[token] = callback
            self._reconcile_event_locked(event_type)
            self._status_dirty = True

        def unsubscribe():
            with self._lock:
                listeners = self._event_listeners.get(event_type)
                if listeners is None or token not in listeners:
                    return
                del listeners[token]
                if not listeners:
                    del self._event_listeners[event_type]
                self._reconcile_event_locked(event_type)
                self._status_dirty = True
        return unsubscribe

    def _event_status_locked(self):
        result = {}
        for event_type in self._event_listeners.keys() | self._event_wire.keys() | self._resource_events.keys():
            wire = self._event_wire.get(event_type, {})
            key = self._resource_events.get(event_type)
            if key is not None:
                resource = self._resources[key]
                ident = resource["subscription"]
                state = ("active" if resource.get("event_ack") else
                         "subscribing" if ident is not None else
                         "error" if resource.get("event_error") else "waiting")
                error = resource.get("event_error")
            else:
                ident, state, error = (wire.get("id"), wire.get("state", "waiting"),
                                       wire.get("error"))
            result[event_type] = {
                "listeners": len(self._event_listeners.get(event_type, {})),
                "state": state if self._connected else "waiting",
                "subscription_id": ident if self._connected else None,
                "shared_internal": key is not None,
                "error": error if self._connected else None,
                "retry_attempt": wire.get("rejections", 0),
                "retry_in": max(0, self._event_retry[event_type] - time.monotonic())
                    if event_type in self._event_retry else
                    max(0, self._resource_retry[key] - time.monotonic())
                    if key in self._resource_retry and not self._resources[key].get("event_ack") else None,
            }
        return result

    def _reconcile_event_locked(self, event_type, *, retry=False):
        if event_type in self._resource_events:
            return  # Registry/config subscription already belongs to this client.
        desired = bool(self._event_listeners.get(event_type))
        wire = self._event_wire.get(event_type)
        if wire is not None and wire["state"] == "error" and not desired:
            self._event_wire.pop(event_type)
            self._event_retry.pop(event_type, None)
            return
        if not self._connected or self._stop.is_set():
            return
        try:
            if desired and (wire is None or (retry and wire["state"] == "error")):
                ident = self._send_locked("subscribe_events", {"event_type": event_type})
                self._event_wire[event_type] = {"id": ident, "state": "subscribing",
                                                "rejections": wire.get("rejections", 0) if wire else 0}
                self._event_retry.pop(event_type, None)
                self._event_commands[ident] = (event_type, "subscribe", time.monotonic() + self._timeout)
            elif not desired and wire is not None and wire["state"] == "active":
                ident = self._send_locked("unsubscribe_events", {"subscription": wire["id"]})
                wire["state"] = "unsubscribing"
                self._event_commands[ident] = (event_type, "unsubscribe", time.monotonic() + self._timeout)
        except HAOutcomeUnknown:
            # Transport shutdown already requested by _send_locked. Local
            # intent survives and is reconciled on the next connection.
            return

    def _event_result(self, ident, msg):
        with self._lock:
            command = self._event_commands.pop(ident, None)
            if command is None:
                return False
            event_type, operation, _ = command
            wire = self._event_wire[event_type]
            if operation == "subscribe":
                if msg.get("success") is True:
                    wire.update(state="active", rejections=0, error=None)
                else:
                    count = wire.get("rejections", 0) + 1
                    wire.update(id=None, state="error", error="Subscription rejected", rejections=count)
                    self._event_retry[event_type] = time.monotonic() + self._reconnect_max
                    self._last_error = "Event subscription rejected"
            elif msg.get("success") is True:
                del self._event_wire[event_type]
            else:
                # Cannot establish whether the server still holds the old
                # subscription; close the session rather than duplicate it.
                raise HAError("Event unsubscribe rejected")
            self._reconcile_event_locked(event_type)
        # Public subscription ACK/error is a real status transition. Existing
        # status callbacks run on the reader, outside the transport lock.
        self._notify(self._status_listeners, self.status())
        return True

    def _retry_events_locked(self, now):
        # Same owner/lock as reconnect and unsubscribe; do not replace local
        # listener tokens, and never tear down an already active subscription.
        changed = False
        for event_type, due in list(self._event_retry.items()):
            if now >= due:
                self._reconcile_event_locked(event_type, retry=True)
                changed = True
        return changed

    def _queue_event(self, ident, event):
        if not isinstance(event, dict):
            return
        event_type = event.get("event_type")
        if not isinstance(event_type, str):
            return
        with self._lock:
            if not self._connected or self._stop.is_set():
                return
            listeners = self._event_listeners.get(event_type)
            if not listeners:
                return
            key = self._resource_events.get(event_type)
            if key is not None:
                resource = self._resources[key]
                valid = resource["subscription"] == ident and resource.get("event_ack")
            else:
                wire = self._event_wire.get(event_type, {})
                valid = wire.get("id") == ident and wire.get("state") == "active"
            if not valid:
                return
            if len(self._event_queue) >= self._event_queue_limit:
                self._event_dropped += 1
                return
            self._event_queue.append((self._event_epoch, event_type, tuple(listeners), event))
            if self._event_worker is None:
                self._event_worker = threading.Thread(target=self._dispatch_events,
                                                      name="dh-ha-events", daemon=True)
                self._event_worker.start()
            self._event_condition.notify()

    def _dispatch_events(self):
        while True:
            with self._lock:
                while not self._event_queue and not self._stop.is_set():
                    self._event_condition.wait()
                if self._stop.is_set():
                    self._event_worker = None
                    return
                epoch, event_type, tokens, event = self._event_queue.popleft()
            for token in tokens:
                with self._lock:
                    if self._stop.is_set() or epoch != self._event_epoch:
                        break
                    callback = self._event_listeners.get(event_type, {}).get(token)
                if callback is not None:
                    try:
                        callback(copy.deepcopy(event))
                    except Exception:
                        with self._lock:
                            self._event_callback_errors += 1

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
            self._retry_wake.clear()
            self._thread = threading.Thread(target=self._run, name="dh-ha-ws",
                                            daemon=True)
            self._thread.start()

    def retry_now(self):
        """Advance scheduled recovery only; the existing reader owns all sends."""
        with self._lock:
            if self._stop.is_set():
                return False
            now = time.monotonic()
            if self._phase == "RECONNECTING" and self._reconnect_due is not None:
                self._reconnect_due = now
                self._retry_wake.set()
                return True
            if not self._connected:
                return False
            pending = bool(self._resource_retry or self._event_retry)
            for retries in (self._resource_retry, self._event_retry):
                for key in retries:
                    retries[key] = now
            return pending

    def stop(self):
        self._stop.set()
        self._retry_wake.set()
        with self._lock:
            self._event_dropped += len(self._event_queue)
            self._event_queue.clear()
            self._event_epoch += 1
            self._event_condition.notify_all()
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
            self._event_wire.clear()
            self._event_commands.clear()
            self._event_retry.clear()
            self._resource_retry.clear()
            self._connected_since = None
            self._reconnect_due = None if stopped else time.monotonic() + self._reconnect_max
            if not stopped and reason:
                self._last_error = reason
            for resource in self._resources.values():
                resource.update(fresh=False, dirty=False, error=None,
                                subscription=None, request=None, event_ack=False, event_error=None)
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
                self._state_loaded_at = time.time()
                self._state_duration = time.monotonic() - self._state_started if self._state_started is not None else None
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
        self._resource_retry.pop(key, None)
        resource["started"] = time.monotonic()
        resource["request"] = self._internal_send(
            key, "read", _RESOURCES[key][1], {})

    def _subscribe_resource(self, key):
        resource = self._resources[key]
        self._resource_retry.pop(key, None)
        resource["subscription"] = self._internal_send(
            key, "subscribe", "subscribe_events",
            {"event_type": _RESOURCES[key][0]})

    def _setup_resources(self):
        for key in self._resources:
            self._subscribe_resource(key)

    def _fail_resource(self, key, error):
        resource = self._resources[key]
        resource.update(fresh=False, error=error)
        self._last_error = key + ": " + error
        self._resource_retry[key] = time.monotonic() + self._reconnect_max

    def _retry_resources_locked(self, now):
        changed = False
        for key, due in list(self._resource_retry.items()):
            if now < due:
                continue
            resource = self._resources[key]
            if resource["request"] is not None:
                continue
            if resource.get("event_ack"):
                self._refresh_resource(key)
                changed = True
            elif resource["subscription"] is None:
                self._subscribe_resource(key)
                changed = True
        return changed

    def _resource_event(self, ident):
        with self._lock:
            for key, resource in self._resources.items():
                if resource["subscription"] == ident:
                    resource["fresh"] = False
                    if resource["request"] is not None:
                        resource["dirty"] = True
                    elif key not in self._resource_retry:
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
                    resource.update(event_ack=True, event_error=None)
                    self._refresh_resource(key)
                else:
                    resource.update(subscription=None, event_ack=False,
                                    event_error="Subscription rejected")
                    self._fail_resource(key, "Subscription rejected")
            else:
                resource["request"] = None
                result = message.get("result")
                if success and isinstance(result, _RESOURCES[key][2]):
                    if resource["dirty"]:
                        self._refresh_resource(key)
                    else:
                        resource.update(value=result, fresh=True, error=None,
                                        last_loaded=time.time(),
                                        load_duration=time.monotonic() - resource["started"])
                else:
                    self._fail_resource(key, "Resource request failed")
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
                    # An ambiguous subscription may exist on the server.
                    # Close the old session before any re-subscription.
                    raise HAError("Resource subscription response timeout")
                resource["request"] = None
                self._fail_resource(key, "Resource timeout")
                expired = True
        if expired:
            self._notify(self._status_listeners, self.status())

    def _dispatch(self, msg):
        kind, ident = msg.get("type"), msg.get("id")
        with self._lock:
            self._last_response = time.time()
        if kind == "event" and ident == self._subscription:
            self._apply_entities(msg["event"])
        elif kind == "result" and ident == self._subscription:
            if msg.get("success") is not True:
                raise HAError("HA entity subscription rejected")
            self._subscription_ack = True
        elif kind == "pong":
            matched = False
            with self._lock:
                if self._ping is not None and ident == self._ping[0]:
                    self._ping = None
                    self._last_pong = time.time()
                    matched = True
            if matched:
                self._notify(self._status_listeners, self.status())
        elif kind == "event":
            self._queue_event(ident, msg.get("event"))
            self._resource_event(ident)
        elif kind == "result":
            if self._event_result(ident, msg) or self._internal_result(ident, msg):
                return
            with self._lock:
                future = self._pending.pop(ident, None)
            if future is not None:
                if msg.get("success") is True:
                    future.set_result(msg.get("result"))
                else:
                    future.set_exception(HACommandError("HA command rejected"))

    def _run(self):
        while not self._stop.is_set():
            with self._lock:
                self._reconnect_due = None
                self._retry_wake.clear()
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
                    self._connected_since = self._last_response = time.time()
                    self._connections += 1
                    self._phase = "SYNCING"
                    self._state_started = time.monotonic()
                    self._initial_deadline = self._state_started + self._timeout
                    self._subscription = self._send_locked("subscribe_entities", {})
                    self._setup_resources()
                    for event_type in self._event_listeners:
                        self._reconcile_event_locked(event_type)
                self._notify(self._status_listeners, self.status())
                next_ping = time.monotonic() + self._heartbeat
                while not self._stop.is_set():
                    now = time.monotonic()
                    with self._lock:
                        changed = self._status_dirty
                        self._status_dirty = False
                        if not self._connected:
                            raise HAError("HA transport failed")
                        if any(now >= deadline for _, _, deadline in self._event_commands.values()):
                            raise HAError("Event subscription response timeout")
                        if self._event_retry:
                            changed = self._retry_events_locked(now) or changed
                        if self._resource_retry:
                            changed = self._retry_resources_locked(now) or changed
                        if self._initial_deadline is not None and now >= self._initial_deadline:
                            raise HAError("Initial snapshot timeout")
                        if self._ping is not None and now >= self._ping[1]:
                            raise HAError("PONG timeout")
                        if self._ping is None and now >= next_ping:
                            ident = self._send_locked("ping", {})
                            self._ping = (ident, now + self._pong_timeout)
                            next_ping = now + self._heartbeat
                    if changed:
                        self._notify(self._status_listeners, self.status())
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
            except HAError as exc:
                # Never surface arbitrary connector/server errors.
                reason = str(exc) if str(exc) in {
                    "HA WebSocket handshake failed", "HA WebSocket authorization failed",
                    "HA WebSocket upgrade failed", "HA WebSocket receive failed",
                    "HA WebSocket send failed", "HA WebSocket closed",
                    "HA transport failed", "Initial snapshot timeout", "PONG timeout",
                    "HA entity subscription rejected", "Invalid initial entity snapshot",
                    "Entity delta without baseline", "Event subscription response timeout",
                    "Event unsubscribe rejected", "Resource subscription response timeout"
                } else "HA WebSocket failure"
            except Exception:
                reason = "HA WebSocket receive/connect failure"
            finally:
                self._disconnect(sock, None if self._stop.is_set() else reason,
                                 stopped=self._stop.is_set())
            with self._lock:
                due = self._reconnect_due
            if self._stop.is_set():
                break
            if due is not None:
                self._retry_wake.wait(max(0, due - time.monotonic()))
        with self._lock:
            self._reconnect_due = None
            stopped = self._phase == "STOPPED"
        if not stopped:
            self._set_phase("STOPPED")
