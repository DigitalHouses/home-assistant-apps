"""Optional local HA Event Bus notification runtime, independent of MQTT gates."""
from copy import deepcopy
import json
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
from notification_core import (NotificationQueue, NotificationError, QueueCapacityError,
                               Recipient, PERSISTENT, text_value, HISTORY_CLEANUP_INTERVAL)

LOG = logging.getLogger(__name__)
EVENT = "dh_notify"
REGISTRY_ID = re.compile(r"[0-9a-f]{32}\Z")
SYSTEM_DEFAULT = {"app":False,"ha":False,"mqtt":False,"zigbee2mqtt":False,"sync":False,"telemetry":False,"system_ready":False}
SYSTEM_WINDOW = 5.0
SYSTEM_STOP_WAIT = 2.0
DEFAULT = {"enabled": False, "internet_sensor": None, "recipients": [], "system_events":SYSTEM_DEFAULT,"system_aggregate":False}
LEGACY_KEYS = {"enabled","home","include_time","internet_sensor","recipients"}
RECIPIENT_KEYS = {"key","target","requires_internet","consolidate","max_length","enabled"}
FORMAT_DEFAULT = {"layout":"multiline","include_time":True,"home":"","note":""}


def validate(config):
    if not isinstance(config, dict):
        raise NotificationError("Invalid notification settings")
    config = deepcopy(config)
    if set(config) == LEGACY_KEYS:
        if type(config["include_time"]) is not bool:
            raise NotificationError("Invalid timestamp flag")
        text_value(config["home"], "home", max_size=256)
        if not isinstance(config["recipients"],list) or any(
                not isinstance(r,dict) or set(r)!=RECIPIENT_KEYS for r in config["recipients"]):
            raise NotificationError("Invalid legacy recipients")
        # The old global home prefix is intentionally not copied into messages;
        # each recipient now has an explicitly opt-in, initially empty prefix.
        config["recipients"] = [{**r,**FORMAT_DEFAULT,"include_time":config["include_time"]}
                                for r in config["recipients"]]
        del config["home"],config["include_time"]
        config["system_events"] = deepcopy(SYSTEM_DEFAULT)
    if set(config)==set(DEFAULT)-{"system_aggregate"}:
        config["system_aggregate"]=False
    if set(config) != set(DEFAULT) or type(config["enabled"]) is not bool or type(config["system_aggregate"]) is not bool:
        raise NotificationError("Invalid notification settings")
    flags=config["system_events"]
    if isinstance(flags,dict) and set(flags)=={"ha","mqtt","zigbee2mqtt","system_ready"}:
        flags={**SYSTEM_DEFAULT,**flags}
        config["system_events"]=flags
    if not isinstance(flags,dict) or set(flags)!=set(SYSTEM_DEFAULT) or any(type(v) is not bool for v in flags.values()):
        raise NotificationError("Invalid system notification flags")
    sensor = config["internet_sensor"]
    if sensor is not None and (not isinstance(sensor, str) or not re.fullmatch(r"binary_sensor\.[a-z0-9_]+", sensor)):
        raise NotificationError("Invalid internet sensor")
    if not isinstance(config["recipients"], list):
        raise NotificationError("Invalid recipients")
    keys, targets = set(), set()
    for item in config["recipients"]:
        if not isinstance(item, dict):
            raise NotificationError("Invalid recipient")
        # 0.1.28 recipient settings remain readable. Notes are UI metadata only.
        if set(item) == (RECIPIENT_KEYS | set(FORMAT_DEFAULT)) - {"note"}:
            item["note"] = ""
        if set(item) != RECIPIENT_KEYS | set(FORMAT_DEFAULT):
            raise NotificationError("Invalid recipient")
        r = Recipient(**item)
        r.validate()
        if not r.requires_internet:
            item["consolidate"] = False
        if r.target != PERSISTENT and not REGISTRY_ID.fullmatch(r.key):
            raise NotificationError("Invalid recipient registry ID")
        if r.key in keys or r.target in targets or (r.key == PERSISTENT) != (r.target == PERSISTENT):
            raise NotificationError("Duplicate or invalid recipient identity")
        keys.add(r.key)
        targets.add(r.target)
    return deepcopy(config)


def save_config(path, value):
    fd, name = tempfile.mkstemp(prefix=".notify-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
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
                      "integration": e.get("platform"), "state":state.get("state")})
    return items


class Runtime:
    def __init__(self, ha, config, path, report, timezone_name=lambda:None):
        self.ha, self.config, self.report = ha, config, report
        self.timezone_name = timezone_name
        self.system_previous = {}
        self.system_mqtt = None
        self.system_deadline = None
        self.system_language = None
        self.system_lifecycle_title = None
        self.recipients = [Recipient(**r) for r in config["recipients"]]
        self.lock = threading.RLock()
        self.system_delivery = threading.Condition(self.lock)
        self.stop_event = threading.Event()
        self.closing = threading.Event()
        self.dispatch_lock = threading.Lock()
        self.wake = threading.Event()
        self.queue = NotificationQueue(path)
        self.unsub = []
        self.event_unsub = None
        self.subscription_failed = False
        self.worker = None
        self.last_test = None
        self.last_error = None
        self.accepted = self.rejected = self.capacity_rejected = 0
        self.next_cleanup = 0
        try:
            self.event_unsub = ha.subscribe_event(EVENT, self.receive)
            self.unsub.append(ha.on_status(lambda _:self.wake.set()))
            self.unsub.append(ha.subscribe(self.changed))
            self.worker = threading.Thread(target=self.run, name="dh-notify", daemon=True)
            self.worker.start()
        except BaseException:
            self.close()
            raise

    def changed(self, entity, old, new):
        if entity == self.config["internet_sensor"] or any(r.target == entity for r in self.recipients):
            self.wake.set()

    def accept(self, ident, data, event_at, recipients):
        allowed = {"title","message","source","severity","message_id","group_id"}
        if not isinstance(data, dict) or set(data)-allowed or "message" not in data:
            raise NotificationError("Invalid event data")
        return self.queue.enqueue(ident, data["message"], recipients,
            title=data.get("title",""), source=data.get("source"), severity=data.get("severity"),
            event_at=event_at, group_id=data.get("group_id","default"), timezone_name=self.timezone_name())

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
                    self.report("notification_accepted")
                self.wake.set()
            except QueueCapacityError:
                self.rejected += 1
                self.capacity_rejected += 1
                self.report("notification_queue_full")
            except (NotificationError, sqlite3.Error, OSError, TypeError, AttributeError):
                self.rejected += 1
                self.report("notification_rejected")

    @staticmethod
    def system_label(category, identity, state, language, previous=None):
        ru=language=="ru"
        title={"app":"DH System Globals","ha":"Home Assistant","mqtt":"MQTT",
               "zigbee2mqtt":"Zigbee2MQTT"+(" · "+identity if identity else ""),
               "sync":"DH Sync","telemetry":"Telemetry",
               "system_ready":"Система" if ru else "System"}[category]
        unknown=("Неизвестно","Unknown")
        if state is None or state=="unknown":
            words=unknown;positive=None
        elif category=="app":
            words=("Приложение запущено","App started") if state else ("Приложение останавливается","App stopping")
            positive=bool(state)
        elif category=="ha":
            words={
                "RUNNING":("Запущен" if previous in ("STOPPED","NOT_RUNNING","STARTING") else "Доступен",
                           "Started" if previous in ("STOPPED","NOT_RUNNING","STARTING") else "Available"),
                "STOPPING":("Останавливается","Stopping"),"STOPPED":("Остановлен","Stopped"),
                "NOT_RUNNING":("Остановлен","Stopped"),"UNAVAILABLE":("Связь потеряна","Connection lost"),
                "STARTING":("Запускается","Starting")}.get(state,unknown)
            positive=state=="RUNNING"
        elif category=="telemetry":
            words={"ok":("Отправка подтверждена","Delivery confirmed"),"warning":("Ошибка отправки","Delivery issue"),
                   "disabled":("Выключена","Disabled")}.get(state,unknown)
            positive=True if state=="ok" else False if state=="warning" else None
        else:
            positive=state is True
            words={"mqtt":(("Подключён","Connected"),("Отключён","Disconnected")),
                   "zigbee2mqtt":(("Online","Online"),("Offline","Offline")),
                   "sync":(("Подтверждён","Confirmed"),("Не подтверждён","Not confirmed")),
                   "system_ready":(("Готова","Ready"),("Не готова","Not ready"))}[category][0 if positive else 1]
        return ("🟢 " if positive is True else "🔴 " if positive is False else "⚪ ")+title,words[0 if ru else 1],positive

    def enqueue_system(self,title,message,positive):
        try:
            ident="system:"+uuid.uuid4().hex
            if self.accept(ident,{"title":title,"message":message,"source":"dh_system_globals",
                                  "severity":"warning" if positive is False else "info"},None,self.recipients):
                self.accepted+=1
                self.report("notification_accepted")
                self.wake.set()
                return ident
        except QueueCapacityError:
            self.rejected+=1;self.capacity_rejected+=1
            self.report("notification_queue_full")
        except (NotificationError,sqlite3.Error,OSError,TypeError):
            self.rejected+=1
            self.report("notification_rejected")
        return None

    def schedule_system(self,language):
        self.system_language=language
        if self.system_deadline is None:
            self.system_deadline=time.monotonic()+SYSTEM_WINDOW
            self.wake.set()

    def flush_system(self):
        # Caller owns runtime lock. Only existing worker performs timed flushes.
        if self.system_deadline is None:return None
        self.system_deadline=None
        language=self.system_language
        title=self.system_lifecycle_title or ("Состояние системы" if language=="ru" else "System status")
        self.system_lifecycle_title=None
        lines=[];bad=False
        for category,enabled in self.config["system_events"].items():
            if not enabled:continue
            items=sorted((identity,state) for (c,identity),state in self.system_previous.items() if c==category)
            if not items:items=[("",None)]
            for identity,state in items:
                if category=="zigbee2mqtt" and self.system_mqtt is False:state=None
                label,word,positive=self.system_label(category,identity,state,language)
                lines.append(label+" — "+word);bad=bad or positive is False
        if not lines:return None
        return self.enqueue_system("DH System Globals",title+"\n"+"\n".join(lines),not bad)

    def observe_system(self, states, language=None):
        # Baseline is silent; only known transitions trigger a notification.
        # Missing bridge state is never inferred from lost MQTT transport.
        with self.lock:
            if self.closing.is_set() or self.last_error:return
            if ("mqtt","") in states:self.system_mqtt=states[("mqtt","")]
            for (category,identity),state in states.items():
                if not self.config["system_events"].get(category) or state is None:continue
                key=(category,identity)
                previous=self.system_previous.get(key)
                if state==previous:continue
                self.system_previous[key]=state
                if previous is None:continue
                if category=="ha" and state in ("NOT_RUNNING","STOPPED") and previous in ("NOT_RUNNING","STOPPED"):continue
                if self.config["system_aggregate"]:
                    self.schedule_system(language)
                else:
                    title,message,positive=self.system_label(category,identity,state,language,previous)
                    self.enqueue_system(title,message,positive)

    def lifecycle(self, started, language=None):
        # Actual process lifecycle only, not settings save/reconfigure.
        with self.lock:
            if self.closing.is_set() or self.last_error or not self.config["system_events"]["app"]:return None
            self.system_previous[("app","")]=started
            title,message,positive=self.system_label("app","",started,language)
            if not self.config["system_aggregate"]:
                return self.enqueue_system(title,message,positive)
            self.system_lifecycle_title=message
            self.schedule_system(language)
            if not started:return self.flush_system()
            return None

    def shutdown_notice(self,language=None):
        # Persist stop notice first, use normal FIFO/recipient/internet gates.
        # At most two seconds additional wait; never bypass or discard backlog.
        ident=self.lifecycle(False,language)
        if ident is None:
            with self.lock:
                if not self.closing.is_set() and not self.last_error:ident=self.flush_system()
        if ident is None or not self.ha.ready:return
        deadline=time.monotonic()+SYSTEM_STOP_WAIT
        with self.system_delivery:
            while not self.last_error:
                rows=self.queue.message_status(ident)["deliveries"]
                if not rows or all(r["state"] in ("sent","cancelled") for r in rows):break
                remaining=deadline-time.monotonic()
                if remaining<=0:break
                self.system_delivery.wait(remaining)

    def test(self, key=None):
        with self.lock:
            if self.closing.is_set() or self.last_error:
                raise NotificationError("Notifications disabled or unavailable")
            recipients = [r for r in self.recipients if r.enabled and (key is None or r.key == key)]
            if not recipients:
                raise NotificationError("No enabled recipients")
            ident = "test:" + uuid.uuid4().hex
            self.accept(ident, {"title":"DH System Globals","message":"Notification delivery test"},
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
        return any(x["key"] == r.key and x["entity_id"] == r.target
                   and x["state"] != "unavailable" for x in items)

    def check_subscription(self):
        """Observe library-owned subscription transitions; never re-register."""
        state = self.ha.status().get("events", {}).get(EVENT, {}).get("state", "waiting")
        if state == "error" and not self.subscription_failed:
            self.subscription_failed = True
            self.report("notification_subscription_failed")
        elif state == "active" and self.subscription_failed:
            self.subscription_failed = False
            self.report("notification_subscription_restored")

    def dispatch(self, r, batch):
        # Fresh checks can block; complete them before reserving the HA handoff.
        if r.target != PERSISTENT and not self.available(r, catalog(self.ha)):
            raise HAUnavailable("Recipient identity unavailable")
        if batch.requires_internet and self.internet() is not True:
            raise HAUnavailable("Internet unavailable")
        with self.dispatch_lock:
            # Linearization: once reserved, this is the sole in-flight action;
            # close waits for it, and no later reservation is allowed.
            if self.closing.is_set() or self.stop_event.is_set():
                raise HAUnavailable("Stopping")
            if r.target == PERSISTENT:
                self.ha.call_service("persistent_notification","create",{"message":batch.text})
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
        try:
            while not self.closing.is_set():
                self.wake.clear()
                with self.lock:
                    if self.system_deadline is not None and time.monotonic()>=self.system_deadline:
                        self.flush_system()
                    system_deadline=self.system_deadline
                if time.monotonic() >= self.next_cleanup:
                    self.queue.prune_history()
                    self.next_cleanup = time.monotonic()+HISTORY_CLEANUP_INTERVAL
                deadline = time.time()+max(0,self.next_cleanup-time.monotonic())
                if system_deadline is not None:
                    deadline=min(deadline,time.time()+max(0,system_deadline-time.monotonic()))
                self.check_subscription()
                if self.ha.ready:
                    try:
                        items = catalog(self.ha)
                    except HAError:
                        items = []
                    online = self.internet()
                    for r in self.recipients:
                        if self.closing.is_set():
                            break
                        if not r.enabled or not self.available(r, items):
                            continue
                        if r.requires_internet and online is not True:
                            continue
                        with self.lock:
                            if self.closing.is_set():
                                break
                            batch = self.queue.claim(r, ha_ready=self.ha.ready, internet_online=online)
                        if batch:
                            try:
                                self.dispatch(r,batch)
                            except HAUnavailable:
                                self.queue.fail(batch)
                                if not self.closing.is_set():
                                    self.report("notification_retry")
                            except HAError:
                                # A service error is not proof of no external side effects.
                                self.queue.fail(batch, outcome="unknown")
                                self.report("notification_retry")
                            else:
                                self.queue.complete(batch)
                                self.report("notification_sent")
                            with self.system_delivery:
                                self.system_delivery.notify_all()
                        reason = self.queue.waiting_reason(r, ha_ready=self.ha.ready, internet_online=online)
                        due = self.queue.next_due(r.key)
                        if due is not None and reason in ("ready","retry","unknown","rate_limit"):
                            deadline = due if deadline is None else min(deadline,due)
                if not self.closing.is_set():
                    self.wake.wait(None if deadline is None else max(0,deadline-time.time()))
        except (sqlite3.Error, OSError, NotificationError, HAError, TypeError, ValueError):
            self.last_error = "storage_or_queue_failure"
            self.report("notification_storage_failure")

    def clear_pending(self, count, token):
        with self.lock:
            if self.closing.is_set() or self.last_error:
                raise NotificationError("Notifications disabled or unavailable")
            self.queue.clear_pending(count=count,token=token)
            self.report("notification_queue_cancelled")
            self.wake.set()

    def snapshot(self):
        with self.lock:
            pending = self.queue.pending()
            try:
                items = catalog(self.ha)
                fresh = True
            except HAError:
                items, fresh = [], False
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
                    "error":self.last_error,
                    "subscription":self.ha.status().get("events",{}).get(EVENT,{}),
                    "event_dispatch":self.ha.status().get("event_dispatch",{}),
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
        self.lock = threading.RLock()
        self.runtime = None
        self.app_running = None
        self.error = None
        try:
            self.config = validate(json.loads(self.path.read_text()))
        except FileNotFoundError:
            self.config = deepcopy(DEFAULT)
        except (ValueError,OSError,TypeError):
            self.config = deepcopy(DEFAULT)
            self.error = "invalid_settings"

    def report(self, code):
        if self.journal:
            try:
                level = ("error" if code == "notification_storage_failure" else
                         "warning" if code in ("notification_rejected","notification_retry","notification_subscription_failed","notification_queue_cancelled","notification_queue_full") else "info")
                getattr(self.journal, level)(code)
            except Exception:
                self.journal.report_failure()
        if code in ("notification_rejected","notification_storage_failure","notification_queue_full"):
            LOG.warning("%s", code)

    def start(self):
        with self.lock:
            if not self.config["enabled"] or self.runtime is not None:
                return
            if self.ha is None:
                self.error = "ha_unavailable"
                return
            try:
                self.runtime = Runtime(self.ha,self.config,self.directory/"notifications.sqlite3",self.report,self.timezone_name)
                self.error = None
            except (NotificationError,sqlite3.Error,OSError,HAError):
                self.error = "runtime_start_failed"
                self.report("notification_storage_failure")

    def configure(self, config):
        config = validate(config)
        with self.lock:
            # New destinations must be explicitly selected from fresh registry.
            old = {(r["key"],r["target"]) for r in self.config["recipients"]}
            new = {(r["key"],r["target"]) for r in config["recipients"]} - old
            new.discard((PERSISTENT,PERSISTENT))
            if new:
                try:
                    available = {(r["key"],r["entity_id"]) for r in catalog(self.ha)} if self.ha else set()
                except HAError:
                    available = set()
                if not new <= available:
                    raise NotificationError("Recipient registry identity not confirmed")
            save_config(self.path, config)
            previous={};previous_mqtt=None
            if self.runtime is not None:
                with self.runtime.lock:
                    previous=dict(self.runtime.system_previous)
                    previous_mqtt=self.runtime.system_mqtt
                    if config["enabled"] and self.runtime.system_deadline is not None:self.runtime.flush_system()
            self.close()
            self.config = config
            self.error = None
            self.start()
            if self.runtime is not None:
                with self.runtime.lock:
                    self.runtime.system_previous={k:v for k,v in previous.items() if config["system_events"].get(k[0])}
                    self.runtime.system_mqtt=previous_mqtt
                    if config["system_events"]["app"] and self.app_running is not None:
                        self.runtime.system_previous[("app","")]=self.app_running

    def lifecycle(self,started,language=None):
        with self.lock:
            self.app_running=started
            if self.runtime is not None:self.runtime.lifecycle(started,language)

    def shutdown_notice(self,language=None):
        with self.lock:
            if self.runtime is not None:self.runtime.shutdown_notice(language)

    def observe_system(self, states, language=None):
        with self.lock:
            if self.runtime is not None and any(self.config["system_events"].values()):
                self.runtime.observe_system(states,language)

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

    def view(self):
        with self.lock:
            try:
                snapshot = self.runtime.snapshot() if self.runtime else None
            except (sqlite3.Error, OSError, NotificationError):
                return {"config":deepcopy(self.config), "error":"storage_or_queue_failure", "runtime":None}
            return {"config":deepcopy(self.config), "error":self.error, "runtime":snapshot}

    def close(self):
        with self.lock:
            if self.runtime is not None:
                self.runtime.close()
                self.runtime = None
