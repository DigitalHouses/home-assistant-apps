"""Optional local HA Event Bus notification runtime, independent of MQTT gates."""
from copy import deepcopy
from collections import deque
from contextlib import contextmanager
import json
import hashlib
import errno
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
import uuid

from dh_lib_ha import HAError, HAUnavailable
from journal_events import format_bytes
from notification_core import (NotificationQueue, NotificationError, QueueCapacityError,
                               Recipient, PERSISTENT, text_value, HISTORY_CLEANUP_INTERVAL, history_stats,
                               DEFAULT_HISTORY_RECORDS, MAX_HISTORY_RECORDS, DEFAULT_HISTORY_DAYS, MAX_HISTORY_DAYS)

LOG = logging.getLogger(__name__)

TOAST_LEVELS = {
    "notification_manager_enabled":"success", "notification_manager_disabled":"info",
    "notification_settings_saved":"success", "notification_recipient_added":"success",
    "notification_recipient_removed":"success", "notification_internet_unconfigured":"warning",
    "notification_internet_available":"success", "notification_internet_lost":"error",
    "notification_internet_restored":"success", "notification_internet_unknown":"warning",
    "notification_backlog_delivered":"success",
    "notification_storage_failure":"error", "notification_storage_restored":"success",
    "notification_queue_full":"warning", "notification_event_loss":"warning",
    "notification_event_gap":"warning",
}
RECOVERY_DELAY = 5
CATALOG_PRESENTATION_TTL = 10
RECOVERABLE_SQLITE = {sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED,sqlite3.SQLITE_FULL,sqlite3.SQLITE_IOERR,sqlite3.SQLITE_CANTOPEN}


def recoverable_storage_error(exc):
    if isinstance(exc,sqlite3.Error):
        code=getattr(exc,"sqlite_errorcode",None)
        return code is not None and code & 0xff in RECOVERABLE_SQLITE
    return isinstance(exc,OSError) and exc.errno in (errno.ENOSPC,errno.EIO,errno.EBUSY,errno.EAGAIN)


EVENT = "dh_notify"
REGISTRY_ID = re.compile(r"[0-9a-f]{32}\Z")
DEFAULT = {"enabled": False, "internet_sensor": None, "recipients": [],
           "history_max_records":DEFAULT_HISTORY_RECORDS,"history_retention_days":DEFAULT_HISTORY_DAYS}
RECIPIENT_KEYS = {"key","target","requires_internet","consolidate","max_length","enabled"}
FORMAT_DEFAULT = {"layout":"multiline","include_time":True,"home":"","note":"","messages_per_minute":60}


def validate(config):
    if not isinstance(config, dict):
        raise NotificationError("Invalid notification settings")
    config = deepcopy(config)
    config.setdefault("history_max_records",DEFAULT_HISTORY_RECORDS)
    config.setdefault("history_retention_days",DEFAULT_HISTORY_DAYS)
    if set(config) != set(DEFAULT) or type(config["enabled"]) is not bool:
        raise NotificationError("Invalid notification settings")
    if type(config["history_max_records"]) is not int or not 0<=config["history_max_records"]<=MAX_HISTORY_RECORDS:
        raise NotificationError("Invalid history record limit")
    if type(config["history_retention_days"]) is not int or not 0<=config["history_retention_days"]<=MAX_HISTORY_DAYS:
        raise NotificationError("Invalid history retention days")
    if not config["history_max_records"] and not config["history_retention_days"]:
        raise NotificationError("At least one history limit must be enabled")
    sensor = config["internet_sensor"]
    if sensor is not None and (not isinstance(sensor, str) or not re.fullmatch(r"binary_sensor\.[a-z0-9_]+", sensor)):
        raise NotificationError("Invalid internet sensor")
    if not isinstance(config["recipients"], list):
        raise NotificationError("Invalid recipients")
    keys = set()
    for item in config["recipients"]:
        if not isinstance(item, dict):
            raise NotificationError("Invalid recipient")
        item.setdefault("messages_per_minute",60)
        if set(item) != RECIPIENT_KEYS | set(FORMAT_DEFAULT):
            raise NotificationError("Invalid recipient")
        r = Recipient(**item)
        r.validate()
        # Keep the legacy field for rollback compatibility, but never add a
        # house-name prefix to newly accepted messages. Existing deliveries
        # already contain immutable rendered text and are not rewritten.
        item["home"] = ""
        if not r.requires_internet:
            item["consolidate"] = False
        if r.target != PERSISTENT and not REGISTRY_ID.fullmatch(r.key):
            raise NotificationError("Invalid recipient registry ID")
        if r.key in keys or (r.key == PERSISTENT) != (r.target == PERSISTENT):
            raise NotificationError("Duplicate or invalid recipient identity")
        keys.add(r.key)
    return deepcopy(config)


class SettingsCommitUncertain(NotificationError):
    """Atomic rename succeeded, but directory durability was not confirmed."""


def save_config(path, value):
    fd, name = tempfile.mkstemp(prefix=".notify-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        try:
            fd = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            raise SettingsCommitUncertain("Settings commit uncertain; restart and verify the saved configuration") from None
    finally:
        if os.path.exists(name):
            os.unlink(name)


def catalog(ha):
    """Only fresh cache, no network I/O. Never infer identity from entity_id."""
    raw = ha.catalog()
    states = {s["entity_id"]: s for s in raw["states"]}
    items = []
    for e in raw["entities"]:
        entity = e.get("entity_id", "")
        key = e.get("id")
        if (not isinstance(entity, str) or not entity.startswith(("notify.", "binary_sensor."))
                or not isinstance(key, str) or not REGISTRY_ID.fullmatch(key) or e.get("disabled_by")):
            continue
        state = states.get(entity)
        if state is None:
            continue
        items.append({"entity_id":entity, "key":key,
                      "name": e.get("name") or state.get("attributes",{}).get("friendly_name") or e.get("original_name") or entity,
                      "integration": e.get("platform"), "state":state.get("state"),
                      "dh_internet": entity.startswith("binary_sensor.") and e.get("platform") == "mqtt" and e.get("unique_id") == "dh_internet_app_internet"})
    return items


def config_revision(config):
    return hashlib.sha256(json.dumps(config,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()


class Runtime:
    def __init__(self, ha, config, path, report, timezone_name=lambda:None, language=lambda:"en", internet_notice=lambda sensor,online:None):
        self.ha, self.config, self.report = ha, config, report
        self.timezone_name = timezone_name
        self.language = language
        self.internet_notice = internet_notice
        self.recipients = [Recipient(**r) for r in config["recipients"]]
        self.generation=0
        self._catalog_dirty=threading.Event()
        self._catalog_dirty.set()
        self._catalog_items=[]
        self._catalog_until=0.0
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.closing = threading.Event()
        self.dispatch_lock = threading.Lock()
        self.wake = threading.Event()
        self.queue = NotificationQueue(path)
        self.unsub = []
        self.event_unsub = None
        self.subscription_failed = False
        counters=ha.status().get("event_dispatch",{})
        self.event_loss_seen = (counters.get("dropped",0),counters.get("callback_errors",0))
        self.worker = None
        self.last_test = None
        self.last_error = None
        self.accepted = self.rejected = self.capacity_rejected = 0
        self.capacity_warning=False
        self.next_cleanup = 0
        self.history_dirty = threading.Event()
        self.internet_changes=deque()
        self.internet_changes_lock=threading.Lock()
        try:
            self.event_unsub = ha.subscribe_event(EVENT, self.receive)
            self.unsub.append(ha.on_status(self.status_changed))
            self.unsub.append(ha.subscribe(self.changed))
            self.worker = threading.Thread(target=self.run, name="dh-notify", daemon=True)
            self.worker.start()
        except BaseException:
            self.close()
            raise

    def status_changed(self, _status):
        # HA's reader must not wait on the runtime/queue locks.
        self._catalog_dirty.set()
        self.wake.set()

    def presentation_catalog(self, status):
        # Only UI projection is cached. Configure and dispatch always consult
        # the fresh HA registry directly and use immutable target UUIDs.
        resources=status.get("resources")
        if not self.ha.ready or resources is not None and not all(
                resources.get(key,{}).get("fresh") for key in ("entities","devices","areas")):
            self._catalog_dirty.set()
            return [],False
        now=time.monotonic()
        if self._catalog_dirty.is_set() or now>=self._catalog_until:
            self._catalog_dirty.clear()
            try:
                self._catalog_items=catalog(self.ha)
            except HAError:
                self._catalog_dirty.set()
                return [],False
            self._catalog_until=now+CATALOG_PRESENTATION_TTL
        return deepcopy(self._catalog_items),True

    def changed(self, entity, old, new):
        if entity.startswith(("notify.","binary_sensor.")):
            def projection(value):
                return None if value is None else (value.get("state"),value.get("attributes",{}).get("friendly_name"))
            if projection(old)!=projection(new):self._catalog_dirty.set()
        with self.internet_changes_lock:
            if self.closing.is_set():return
            if entity == self.config["internet_sensor"]:
                value=(new or {}).get("state")
                online=True if value=="on" else False if value=="off" else None
                if not self.internet_changes or self.internet_changes[-1][0] is not online:
                    self.internet_changes.append((online,time.time()))
                self.wake.set()
            elif entity.startswith("notify.") and (old or {}).get("state")!=(new or {}).get("state"):
                self.wake.set()

    def reconfigure(self, config, persist):
        # A live settings cutover keeps the same queue, worker and event listener.
        # In-flight HA action may finish; no new reservation uses the old generation.
        with self.dispatch_lock, self.lock:
            self.observe_internet()
            try:
                persist()
            except SettingsCommitUncertain:
                # Do not send under an ambiguous persisted configuration.
                self.closing.set()
                self.wake.set()
                raise
            with self.internet_changes_lock:
                if config["internet_sensor"]!=self.config["internet_sensor"]:
                    self.internet_changes.clear()
                self.config=config
                self.recipients=[Recipient(**r) for r in config["recipients"]]
                self.generation+=1
            self.history_dirty.set()
            self.next_cleanup=0
            self.wake.set()

    def observe_internet(self):
        # State callbacks are on HA's reader: only append observations there.
        # Serialize processing with the existing worker/event acceptance lock.
        with self.lock:
            sensor=self.config["internet_sensor"]
            with self.internet_changes_lock:
                online=self.internet()
                changes=list(self.internet_changes)
            before=self.queue.record_count
            for value,at in changes:
                # Remove each observation only after the SQLite transaction
                # commits. An error must not discard the remaining transitions.
                self.queue.observe_internet(sensor,value,self.recipients,observed_at=at)
                with self.internet_changes_lock:self.internet_changes.popleft()
                self.internet_notice(sensor,value)
            # Reconcile the cache snapshot taken before processing changes.
            # Later callbacks remain queued and wake the worker.
            self.queue.observe_internet(sensor,online,self.recipients)
            self.internet_notice(sensor,online)
            if self.queue.record_count>before:self.history_dirty.set()
            return online

    def accept(self, ident, data, event_at, recipients):
        allowed = {"title","message","source","severity","message_id","group_id"}
        if not isinstance(data, dict) or set(data)-allowed or "message" not in data:
            raise NotificationError("Invalid event data")
        online=self.observe_internet()
        accepted=self.queue.enqueue(ident, data["message"], recipients,
            title=data.get("title",""), source=data.get("source"), severity=data.get("severity"),
            event_at=event_at, group_id=data.get("group_id","default"), timezone_name=self.timezone_name(),
            internet_online=online if any(r.enabled and r.requires_internet for r in recipients) else None)
        if accepted:self.history_dirty.set()
        return accepted

    def receive(self, event):
        with self.lock:
            if self.closing.is_set():
                return
            try:
                if event.get("event_type") != EVENT:
                    return
                if self.last_error:
                    raise NotificationError("Notification runtime unavailable")
                data = event.get("data")
                if not isinstance(data, dict):
                    raise NotificationError("Invalid event data")
                ident = data.get("message_id")
                if ident is None:
                    ident = "ha:" + uuid.uuid4().hex
                else:
                    text_value(ident, "message ID", required=True, max_size=240)
                    ident = "event:" + ident
                if self.accept(ident, data, event.get("time_fired"), self.recipients):
                    self.accepted += 1
                    self.capacity_warning=False
                    self.report("notification_accepted")
            except QueueCapacityError:
                self.rejected += 1
                self.capacity_rejected += 1
                if not self.capacity_warning:
                    self.capacity_warning=True
                    self.report("notification_queue_full")
            except (NotificationError, sqlite3.Error, OSError, TypeError, AttributeError, OverflowError):
                self.rejected += 1
                self.report("notification_rejected")
            finally:
                self.wake.set()

    def test(self, key=None):
        with self.lock:
            if self.closing.is_set() or self.last_error:
                raise NotificationError("Notifications disabled or unavailable")
            recipients = [r for r in self.recipients if r.enabled and (key is None or r.key == key)]
            if not recipients:
                raise NotificationError("No enabled recipients")
            ident = "test:" + uuid.uuid4().hex
            self.accept(ident, {"title":"DH Notify","message":"Notification delivery test"},
                        None, recipients)
            self.last_test = ident
            self.report("notification_test_accepted")
            self.wake.set()

    def internet(self):
        if not self.config["internet_sensor"]:
            return None
        try:
            state = self.ha.state(self.config["internet_sensor"])
        except HAError:
            return None
        value = state.get("state") if state else None
        return True if value == "on" else False if value == "off" else None

    def available(self, r, items):
        if r.target == PERSISTENT:
            return True
        return any(x["key"] == r.key and x["entity_id"].startswith("notify.")
                   and x["state"] != "unavailable" for x in items)

    def check_subscription(self):
        """Observe library-owned subscription transitions; never re-register."""
        status = self.ha.status()
        counters=status.get("event_dispatch",{})
        current=(counters.get("dropped",0),counters.get("callback_errors",0))
        delta=tuple(max(0,a-b) for a,b in zip(current,self.event_loss_seen))
        self.event_loss_seen=current
        if any(delta):
            self.report("notification_event_loss",dropped=delta[0],errors=delta[1])
        state = status.get("events", {}).get(EVENT, {}).get("state", "waiting")
        if state == "error" and not self.subscription_failed:
            self.subscription_failed = True
            self.report("notification_subscription_failed")
        elif state == "active" and self.subscription_failed:
            self.subscription_failed = False
            self.report("notification_subscription_restored")

    def dispatch(self, r, batch, generation):
        # Fresh checks can block; complete them before reserving the HA handoff.
        if r.target != PERSISTENT and not self.available(r, catalog(self.ha)):
            raise HAUnavailable("Recipient identity unavailable")
        if batch.requires_internet and self.internet() is not True:
            raise HAUnavailable("Internet unavailable")
        with self.dispatch_lock:
            # Linearization: once reserved, this is the sole in-flight action;
            # close waits for it, and no later reservation is allowed.
            if self.closing.is_set() or self.stop_event.is_set() or generation!=self.generation:
                raise HAUnavailable("Stopping or settings changed")
            if r.target == PERSISTENT:
                data={"message":batch.text}
                if batch.native_message is not None:
                    data={"title":batch.native_title,"message":batch.native_message}
                self.ha.call_service("persistent_notification","create",data)
            else:
                # Native HA script action resolves immutable registry UUID
                # server-side. Never pass mutable entity_id or interpolate
                # message into executable YAML/Jinja. A fixed mapping template
                # preserves string types, whitespace and literal template text.
                if not REGISTRY_ID.fullmatch(r.key):
                    raise HAUnavailable("Invalid registry ID")
                self.ha.request("execute_script", sequence=[{
                    "action":"notify.send_message",
                    "target":{"entity_id":r.key},
                    "data":"{{ {'message': dh_message} }}"
                }], variables={"dh_message":batch.text})

    def run(self):
        while not self.closing.is_set():
            try:
                if self.last_error:
                    with self.lock:self.queue.recover_interrupted()
                self._run_loop()
                return
            except (sqlite3.Error,OSError,NotificationError,HAError,TypeError,ValueError) as exc:
                first_failure=self.last_error is None
                self.last_error="storage_or_queue_failure"
                if first_failure:self.report("notification_storage_failure")
                if not recoverable_storage_error(exc):return
                # Same worker and queue. An interrupted external action is
                # marked uncertain before any retry. Notify recovery only once
                # a complete dispatch/maintenance pass succeeds.
                self.stop_event.wait(RECOVERY_DELAY)

    def maintain_history(self, *, force_count=False):
        with self.lock:
            if self.closing.is_set():return
            config=self.config
            generation=self.generation
            check_age=time.monotonic()>=self.next_cleanup
            dirty=self.history_dirty.is_set()
            self.history_dirty.clear()
            if not check_age and not ((dirty or force_count) and self.queue.record_count>(config["history_max_records"] or MAX_HISTORY_RECORDS)):
                return

        @contextmanager
        def current_policy():
            with self.lock:
                yield not self.closing.is_set() and generation==self.generation

        try:
            self.queue.prune_history(config["history_max_records"],config["history_retention_days"],
                                     check_age=check_age,guard=current_policy)
        except Exception:
            self.history_dirty.set()
            raise
        with self.lock:
            # Never overwrite the schedule or dirty flag from a newer save.
            if check_age and generation==self.generation and not self.closing.is_set():
                self.next_cleanup=time.monotonic()+HISTORY_CLEANUP_INTERVAL

    def _run_loop(self):
        while not self.closing.is_set():
            self.wake.clear()
            with self.lock:
                self.queue.reconcile_clock()
                online=self.observe_internet()
                generation=self.generation
                recipients=self.recipients
            self.maintain_history()
            deadline = time.time()+max(0,self.next_cleanup-time.monotonic())
            self.check_subscription()
            if self.ha.ready:
                pending_keys={row["recipient"] for row in self.queue.pending()}
                items=None
                for r in recipients:
                    if self.closing.is_set():
                        break
                    if not r.enabled or r.key not in pending_keys:
                        continue
                    with self.lock:
                        if generation!=self.generation:break
                        if online is False:self.queue.note_internet_offline(r)
                    if r.requires_internet and online is not True:
                        continue
                    if r.target!=PERSISTENT and items is None:
                        try:items=catalog(self.ha)
                        except HAError:items=[]
                    if not self.available(r, items or []):
                        continue
                    with self.lock:
                        if self.closing.is_set() or generation!=self.generation:
                            break
                        batch = self.queue.claim(r, ha_ready=self.ha.ready, internet_online=online,language=self.language())
                    if batch:
                        try:
                            self.dispatch(r,batch,generation)
                        except HAUnavailable:
                            self.queue.fail(batch)
                            if not self.closing.is_set():
                                self.report("notification_retry")
                        except HAError:
                            # A service error is not proof of no external side effects.
                            self.queue.fail(batch, outcome="unknown")
                            self.report("notification_retry")
                        else:
                            if self.queue.complete(batch):
                                self.report("notification_backlog_delivered")
                            self.maintain_history(force_count=True)
                            self.report("notification_sent")
                    reason = self.queue.waiting_reason(r, ha_ready=self.ha.ready, internet_online=online)
                    due = self.queue.next_due(r.key)
                    if due is not None and reason in ("ready","retry","unknown","rate_limit"):
                        deadline = due if deadline is None else min(deadline,due)
            if self.last_error:
                with self.lock:self.last_error=None
                self.report("notification_storage_restored")
            if not self.closing.is_set():
                self.wake.wait(None if deadline is None else max(0,deadline-time.time()))
    def clear_pending(self, count, token):
        with self.lock:
            if self.closing.is_set() or self.last_error:
                raise NotificationError("Notifications disabled or unavailable")
            self.queue.clear_pending(count=count,token=token)
            self.history_dirty.set()
            self.report("notification_queue_cancelled")
            self.wake.set()

    def snapshot(self):
        with self.lock:
            pending = self.queue.pending()
            ha_status=self.ha.status()
            items,fresh=self.presentation_catalog(ha_status)
            online = self.internet()
            statuses = {}
            for r in self.recipients:
                reason = self.queue.waiting_reason(r, ha_ready=self.ha.ready, internet_online=online)
                if r.target != PERSISTENT and not self.available(r, items):
                    reason = "recipient_unavailable"
                statuses[r.key] = {"reason":reason,"batch":self.queue.status(r.key)}
            configured = {r.key for r in self.recipients}
            return {"pending":pending,"clear_confirmation":self.queue.pending_confirmation(),
                    "orphaned":sum(x["count"] for x in pending if x["recipient"] not in configured),
                    "statuses":statuses,"catalog":items,"catalog_fresh":fresh,
                    "internet_online":online,"accepted":self.accepted,"rejected":self.rejected,
                    "capacity_rejected":self.capacity_rejected,
                    "error":self.last_error,"worker_alive":bool(self.worker and self.worker.is_alive()),
                    "subscription":ha_status.get("events",{}).get(EVENT,{}),
                    "event_dispatch":ha_status.get("event_dispatch",{}),
                    "test": self.queue.message_status(self.last_test) if self.last_test else None}

    def close(self):
        with self.lock:
            self.closing.set()
            if self.event_unsub is not None:
                self.event_unsub()
                self.event_unsub = None
            for unsubscribe in self.unsub:
                unsubscribe()
            self.unsub.clear()
            self.wake.set()
        # Do not hold the state lock while waiting for the active HA action.
        with self.dispatch_lock:
            self.stop_event.set()
        if self.worker:
            self.worker.join()
        self.queue.close()


class Notifications:
    """Settings holder; disabled means no queue, callbacks or delivery worker."""
    def __init__(self, ha, directory, journal=None, timezone_name=lambda:None):
        self.ha, self.journal = ha, journal
        self.timezone_name = timezone_name
        self.directory = Path(directory)
        self.path = self.directory / "notification-settings.json"
        self.language_path=self.directory/"notification-language.json"
        self.ui_language=None
        self.ha_language=None
        try:
            language=json.loads(self.language_path.read_text()).get("language")
            if language in ("en","ru"):self.ui_language=language
        except (OSError,ValueError,TypeError,AttributeError):
            pass
        self.lock = threading.RLock()
        self.runtime = None
        self._startup_retry = None
        self._internet_notice = None
        self._last_known_internet = None
        self.error = None
        self._needs_normalized_save=False
        try:
            raw=json.loads(self.path.read_text())
            self.config = validate(raw)
            self._needs_normalized_save=raw!=self.config
        except FileNotFoundError:
            self.config = deepcopy(DEFAULT)
        except (ValueError,OSError,TypeError):
            self.config = deepcopy(DEFAULT)
            self.error = "invalid_settings"

    def message_language(self):
        return self.ui_language or ("ru" if (self.ha_language or "").lower().split("-")[0]=="ru" else "en")

    def set_language(self, language):
        if language not in ("en","ru"):
            raise NotificationError("Unsupported notification language")
        with self.lock:
            if self.ui_language!=language:
                save_config(self.language_path,{"language":language})
                self.ui_language=language

    def internet_notice(self, sensor, online):
        # Called by the serialized runtime observation path only. Preserve across
        # settings saves; reset on explicit disable or a changed sensor.
        current=(sensor,online)
        previous=self._internet_notice
        if previous==current:return
        if previous is None or previous[0]!=sensor:self._last_known_internet=None
        self._internet_notice=current
        if not sensor:code="notification_internet_unconfigured"
        elif online is None:code="notification_internet_unknown"
        elif online is False:code="notification_internet_lost"
        elif self._last_known_internet is False:code="notification_internet_restored"
        else:code="notification_internet_available"
        if online is not None:self._last_known_internet=online
        self.report(code)

    def report(self, code, **params):
        if self.journal:
            try:
                level = ("error" if code == "notification_storage_failure" else
                         "warning" if code in ("notification_rejected","notification_retry","notification_subscription_failed","notification_queue_cancelled","notification_queue_full") else "info")
                getattr(self.journal, TOAST_LEVELS.get(code,level))(code,notify=code in TOAST_LEVELS,**params)
            except Exception:
                self.journal.report_failure()
        if code in ("notification_rejected","notification_storage_failure","notification_queue_full"):
            LOG.warning("%s", code)

    def _cancel_startup_retry(self):
        timer=self._startup_retry
        self._startup_retry=None
        if timer is not None:timer.cancel()

    def _schedule_startup_retry(self):
        # Only exists during a transient startup fault. A stale callback
        # cannot reopen the queue after disable, reconfigure or shutdown.
        def retry():
            with self.lock:
                if self._startup_retry is not timer:return
                self._startup_retry=None
                self.start()
        timer=threading.Timer(RECOVERY_DELAY,retry)
        timer.daemon=True
        self._startup_retry=timer
        timer.start()

    def start(self):
        with self.lock:
            self._cancel_startup_retry()
            if not self.config["enabled"] or self.runtime is not None:
                return
            if self.ha is None:
                self.error = "ha_unavailable"
                return
            recovering=self.error=="runtime_start_failed"
            try:
                self.runtime = Runtime(self.ha,self.config,self.directory/"notifications.sqlite3",self.report,self.timezone_name,self.message_language,self.internet_notice)
                self.error = None
                if recovering:self.report("notification_storage_restored")
            except (NotificationError,sqlite3.Error,OSError,HAError) as exc:
                self.error = "runtime_start_failed"
                if not recovering:self.report("notification_storage_failure")
                if recoverable_storage_error(exc):self._schedule_startup_retry()

    def configure(self, config, *, expected_revision=None):
        config = validate(config)
        with self.lock:
            # New destinations must be explicitly selected from fresh registry.
            previous=self.config
            if self.error in ("invalid_settings","settings_commit_uncertain"):
                raise NotificationError("Invalid or uncertain settings file; restore a valid backup before enabling")
            if expected_revision is not None and expected_revision!=config_revision(previous):
                raise NotificationError("Settings changed in another session; reload before saving")
            if config==previous and (not config["enabled"] or self.runtime is not None and not self.runtime.last_error):
                if self._needs_normalized_save:
                    try:save_config(self.path,config)
                    except SettingsCommitUncertain:
                        self.close()
                        self.error="settings_commit_uncertain"
                        self.report("notification_storage_failure")
                        raise
                    self._needs_normalized_save=False
                return
            old = {r["key"] for r in previous["recipients"]}
            current = {r["key"] for r in config["recipients"]}
            added=current-old
            removed=old-current
            new={(r["key"],r["target"]) for r in config["recipients"]
                 if r["key"] in added and r["key"]!=PERSISTENT}
            if new:
                try:
                    available = {(r["key"],r["entity_id"]) for r in catalog(self.ha)} if self.ha else set()
                except HAError:
                    available = set()
                if not new <= available:
                    raise NotificationError("Recipient registry identity not confirmed")
            try:
                if config["enabled"] and self.runtime is not None and not self.runtime.last_error:
                    self.runtime.reconfigure(config,lambda:save_config(self.path,config))
                    self.config=config
                else:
                    save_config(self.path, config)
                    self.close()
                    self.config = config
                    self.error = None
                    if not config["enabled"]:
                        self._internet_notice=None
                        self._last_known_internet=None
                    self.start()
            except SettingsCommitUncertain:
                self.close()
                self.error="settings_commit_uncertain"
                self.report("notification_storage_failure")
                raise
            self._needs_normalized_save=False
            if previous["enabled"]!=config["enabled"]:
                if not config["enabled"]:self.report("notification_manager_disabled")
                elif self.runtime is not None and not self.runtime.last_error:self.report("notification_manager_enabled")
            if any(previous[k]!=config[k] for k in config if k!="enabled"):
                self.report("notification_settings_saved")
            if added:self.report("notification_recipient_added",count=len(added))
            if removed:self.report("notification_recipient_removed",count=len(removed))

    def test(self, key=None):
        with self.lock:
            if self.runtime is None:
                raise NotificationError("Notifications disabled or unavailable")
            try:
                self.runtime.test(key)
            except (sqlite3.Error,OSError):
                raise NotificationError("Notification storage failure") from None

    def clear_pending(self, count, token):
        with self.lock:
            if self.runtime is None:
                raise NotificationError("Notifications disabled or unavailable")
            try:
                self.runtime.clear_pending(count,token)
            except (sqlite3.Error,OSError):
                raise NotificationError("Notification storage failure") from None

    def history(self):
        with self.lock:
            path=self.directory/"notifications.sqlite3"
            if not path.is_file():
                return {"records":0,"oldest_at":None,"database_bytes":0,"reclaimable_bytes":0,"can_vacuum":False}
            try:
                db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=0.25)
                try:
                    db.execute("BEGIN")
                    result=history_stats(db,path)
                finally:
                    db.close()
                result["can_vacuum"]=self.runtime is not None and not self.runtime.last_error
                return result
            except (sqlite3.Error,OSError):
                raise NotificationError("History statistics unavailable") from None

    def vacuum(self):
        with self.lock:
            rt=self.runtime
            if rt is None or rt.last_error:
                raise NotificationError("Enable Notification Manager before VACUUM")
            try:
                with rt.lock:
                    result=rt.queue.vacuum()
            except (sqlite3.Error,OSError):
                raise NotificationError("VACUUM failed; queue preserved") from None
            if self.journal:
                try:
                    self.journal.success("notification_vacuum_size",before=format_bytes(result["before_bytes"]),after=format_bytes(result["after_bytes"]),notify=True)
                except Exception:
                    self.journal.report_failure()
            return result

    def view(self):
        with self.lock:
            try:
                snapshot = self.runtime.snapshot() if self.runtime else None
            except (sqlite3.Error, OSError, NotificationError):
                return {"config":deepcopy(self.config), "error":"storage_or_queue_failure", "runtime":None,"config_revision":config_revision(self.config)}
            result = {"config":deepcopy(self.config), "error":self.error, "runtime":snapshot,"config_revision":config_revision(self.config)}
            if snapshot is None:
                try:
                    result.update(catalog=catalog(self.ha) if self.ha else [], catalog_fresh=self.ha is not None)
                except HAError:
                    result.update(catalog=[], catalog_fresh=False)
            return result

    def close(self):
        with self.lock:
            self._cancel_startup_retry()
            if self.runtime is not None:
                self.runtime.close()
                self.runtime = None
