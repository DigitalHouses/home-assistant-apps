"""HAOS App service. A single event loop owns all authoritative mutations."""
from concurrent.futures import ThreadPoolExecutor, Future
from copy import deepcopy
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from queue import Queue, Empty, Full
import secrets
import signal
import threading
import time
import uuid

from core import Engine, Store, Publication, GLOBAL, PRODUCT, ContractError
from runtime import Session, TransportError, COMMANDS
from discovery import (ID, PREFIX, AVAIL, LEASE, PROBE, LOOP, DISCOVERY, HA_STATUS, GATE_EVENT,
                       CTRL, FIELD, OPS, GATES, state_topic, discovery, retired_discovery, RETIRED_ENTITIES, sync, projections, translate, scalar)
from gates import Gates, Z2MRegistry, ha_probe, bridge_topic
from dh_lib_ha import HAClient, HAError, HATimezone, SupervisorAPI
from dh_lib_runtime import Operations, AppLifecycle
from ha_timezone import timezone_value
from lifecycle import Lifecycle
from ingress import serve
from notifications import Notifications
from notification_core import NotificationError
from journal_events import GlobalsJournal, LOCALES, PRODUCT_NAME, VALUE_LOCALES, ICONS
from dh_lib_journal import Journal

LOG = logging.getLogger(ID)
PERIOD = 5
TTL = 20
PROBE_TIMEOUT = 10


def utcnow():
    return datetime.now(timezone.utc)


class Service:
    def __init__(self, engine, version, opts, *, clock=time.monotonic, ha_fn=ha_probe, journal=None, ha_timezone=None, ha_api=None, supervisor_api=None, notifications=None):
        self.journal=journal
        self.notifications=notifications
        self.ha_timezone=ha_timezone
        self.ha_language=opts.get("ha_language")
        self.telemetry_client=None
        self.journal_observer=GlobalsJournal(journal, clock=clock) if journal else None
        self.mqtt_failure_logged=False
        self.engine=engine
        self.version=version
        self.started_at=utcnow().isoformat()
        self.opts=opts
        self.clock=clock
        self.ha_fn=ha_fn
        self.ha_api=ha_api
        self.ha_wakeup=threading.Event()
        self.ha_shutdown=threading.Event()
        self.ha_status_dirty=threading.Event()
        self.ha_status_dirty.set()
        self.ha_cache_epoch=None
        self.notification_ha_state=None
        self.ha_unsubscribe=[]
        if supervisor_api is None:
            try:
                supervisor_api=SupervisorAPI(timeout=10)
            except HAError:
                pass
        self.app_lifecycle=AppLifecycle(ID,version,supervisor_api)
        self.gates=Gates(require_z2m=opts["require_z2m"],ttl=TTL)
        self.z=Z2MRegistry(TTL,PROBE_TIMEOUT)
        self.life=Lifecycle()
        self.executor=ThreadPoolExecutor(max_workers=2,thread_name_prefix="dh-probe")
        self.session=None
        self.session_id=None
        self.loop_nonce=None
        self.loop_deadline=0
        self.ha_future=None
        self.ha_generation=0
        self.ha_deadline=0
        self.next_probe=0
        self.next_lease=0
        self.prev_gates=None
        self.next_projection=0
        self.commands=Queue(maxsize=32)
        self.view_lock=threading.Lock()
        self._view={}
        self.operations=Operations(names=("refresh",),clock=clock)
        self.work_started=None  # Existing readiness evidence / worker timeout, not UI state.
        self.restart_future=None
        self.last_refresh=None
        self.last_life=None
        self.update_view()

    def _start_ha(self):
        if self.ha_api is None:
            return
        self.ha_unsubscribe=[
            self.ha_api.on_status(self._ha_status_callback),
            self.ha_api.subscribe(self._ha_entity_callback),
        ]
        self.ha_api.start()

    def _ha_status_callback(self, status):
        # Reader thread: no product mutations or synchronous HA requests.
        self.ha_status_dirty.set()
        self.ha_wakeup.set()

    def _ha_entity_callback(self, entity, old, new):
        if entity=="sensor."+PREFIX+"_ha_probe":
            self.ha_wakeup.set()

    def _observe_ha_status(self):
        if self.ha_api is None or not self.ha_status_dirty.is_set():
            return
        self.ha_status_dirty.clear()
        status=self.ha_api.status()
        epoch=(status["generation"],status["ready"],status["resources"]["config"]["fresh"])
        if epoch!=self.ha_cache_epoch:
            self.ha_cache_epoch=epoch
            self.ha_generation+=1
            self.gates.invalidate("ha_ready","ha_cache_changed")
            self.next_probe=0
        try:
            cfg=self.ha_api.config()
        except HAError:
            if not status.get("connected") and self.notification_ha_state is not None:
                self.notification_ha_state="UNAVAILABLE"
            return
        if cfg.get("state") in ("RUNNING","STOPPING","STOPPED","NOT_RUNNING","STARTING"):
            self.notification_ha_state=cfg["state"]
        if self.ha_timezone is not None:
            self.ha_timezone.update(cfg.get("time_zone"))
        if isinstance(cfg.get("language"),str):
            self.ha_language=cfg["language"]

    def app_lifecycle_snapshot(self):
        result=self.app_lifecycle.snapshot()
        if self.restart_future is not None and result["operation"]=="idle":
            result["operation"]="restarting"
        return result

    def send(self, pubs):
        if self.session:
            self.session.publish(pubs)

    def entity(self,key,value,retain=True):
        return Publication(state_topic(key),scalar(value),retain)

    def update_view(self, *, observe_journal=True):
        management=self.app_lifecycle_snapshot()
        with self.view_lock:
            self._view={"state":self.engine.state,"gates":self.gates.states(self.clock()),
                        "diagnostics":self.gates.diagnostics(self.clock()),"zigbee_bridges":self.z.diagnostics(self.clock()),"lifecycle":self.life.values(utcnow()),
                        "card":self.operations.snapshot()["card"],"version":self.version,"app_management":management,
                        "mqtt_connected":self.session is not None,
                        "ha_language":self.ha_language,
                        "ha_timezone":timezone_value(self.ha_timezone),
                        "telemetry_status":self.telemetry_client.delivery_status if self.telemetry_client else ("unknown" if self.opts.get("telemetry_enabled") else "disabled"),
                        "journal_debug":bool(self.opts.get("journal_debug",False))}
            view=self._view if self.journal_observer else None
        if self.notifications is not None and observe_journal:
            states={("ha",""):self.notification_ha_state,
                    ("mqtt",""):self.session is not None,
                    ("sync",""):"unknown",
                    ("telemetry",""):self._view["telemetry_status"],
                    ("system_ready",""):self._view["gates"]["system_ready"]}
            self.notifications.observe_system(states,self.ha_language)
        if self.journal_observer and observe_journal:
            try:
                self.journal_observer.observe(view)
            except Exception:
                self.journal.report_failure()

    def view(self):
        with self.view_lock:
            result=deepcopy(self._view)
        if self.notifications is not None:
            result['notifications']=self.notifications.view()
        return result

    def submit(self,topic,payload):
        future=Future()
        try:
            self.commands.put_nowait((topic,payload,future))
        except Full:
            raise ContractError("Command queue full")
        try:
            return future.result(timeout=15)
        except TimeoutError:
            future.cancel()
            raise ContractError("Command confirmation timed out; read current state")

    def drain(self):
        while True:
            try:
                topic,payload,future=self.commands.get_nowait()
            except Empty:
                break
            if not future.set_running_or_notify_cancel():
                continue
            try:
                self.command(topic,payload)
                self.update_view()
                future.set_result(self.view())
            except ContractError as e:
                if self.journal:
                    self.journal.warning("command_rejected",notify=True)
                future.set_exception(e)
            except (TransportError,OSError) as e:
                future.set_exception(ContractError("Transport/storage failure; check current state"))
                raise

    def command(self,topic,payload):
        if topic in ("internal/notifications/config","internal/notifications/test","internal/notifications/clear"):
            if self.notifications is None:
                raise ContractError("Notifications unavailable")
            try:
                if topic.endswith("/config"):
                    self.notifications.configure(payload)
                elif topic.endswith("/clear"):
                    if (not isinstance(payload,dict) or set(payload)!={"confirm","count","token"}
                            or payload["confirm"] is not True or type(payload["count"]) is not int
                            or not isinstance(payload["token"],str)):
                        raise NotificationError("Explicit queue confirmation required")
                    self.notifications.clear_pending(payload["count"],payload["token"])
                else:
                    if not isinstance(payload,dict) or set(payload)!={"key"} or (payload["key"] is not None and not isinstance(payload["key"],str)):
                        raise NotificationError("Invalid test recipient")
                    self.notifications.test(payload["key"])
            except (NotificationError,OSError) as exc:
                raise ContractError(str(exc) if isinstance(exc,NotificationError) else "Notification storage failure") from None
            return
        if topic=="internal/restart":
            if payload != {"confirm":True} or type(payload.get("confirm")) is not bool:
                raise ContractError("Explicit confirmation required")
            if self.active_operation or self.lifecycle_busy():
                raise ContractError("Operation already in progress")
            self.start_restart()
            return
        if topic==CTRL+"check_updates":
            # Legacy MQTT automation: harmless no-op, never perform version I/O.
            if payload!="PRESS":
                raise ContractError("Invalid retired operation")
            return
        if topic.startswith(CTRL):
            op=topic[len(CTRL):]
            if op not in OPS or payload!="PRESS":
                raise ContractError("Invalid operation")
            self.start_operation(op)
            return
        if topic.startswith(FIELD):
            topic,payload=translate(topic,payload)
        pubs=(self.engine.import_settings(payload,utcnow()) if topic=="internal/import"
              else self.engine.command(topic,payload,utcnow()))
        if self.journal and pubs:
            self.journal.debug("command_applied")
        # State first, projections next, event last.
        self.send([p for p in pubs if p.retain])
        if pubs:
            self.send(projections(self.engine.state))
        self.send([p for p in pubs if not p.retain])

    def connect(self,host,port,user,password):
        self.session_id=str(uuid.uuid4())
        self.gates.reset()
        self.z=Z2MRegistry(TTL,PROBE_TIMEOUT)
        self.loop_nonce=None
        self.ha_generation+=1
        self.prev_gates=None
        self.next_probe=self.next_lease=0
        s=Session(host,port,user,password,commands=COMMANDS+(FIELD+"+/set",CTRL+"+"),
                  observations=(LOOP,HA_STATUS),discover_bridges=True,
                  availability=AVAIL)
        try:
            s.open()
        except BaseException:
            s.close()
            raise
        self.session=s
        self.mqtt_failure_logged=False
        # Fence old retained state before advertising availability.
        self.send([Publication(AVAIL,"offline")])
        self.publish_gates(force=True,events=False)
        self.engine.tick(utcnow())
        self.publish_snapshot()
        self.send([Publication(AVAIL,"online")])
        self.update_view()
        LOG.info("MQTT connected; readiness requires new session probes")

    def publish_snapshot(self):
        self.send([Publication(DISCOVERY,retired_discovery(self.version)),
                   Publication(DISCOVERY,discovery(self.version))])
        try:
            self.send([sync(self.version)])
        except Exception:
            LOG.warning("DH Sync announcement failed; application continues")
        self.send([Publication(state_topic(k),"") for k,_ in RETIRED_ENTITIES])
        self.send(self.engine.snapshot()+projections(self.engine.state))
        self.send([self.entity("version",self.version),self.entity("started_at",self.started_at),
                   self.entity("last_refresh",self.last_refresh)])
        self.publish_operation()
        self.publish_lifecycle(force=True)

    def publish_gates(self,force=False,events=True):
        now=self.clock()
        values=self.gates.states(now)
        changes=[k for k in GATES if force or self.prev_gates is None or values[k]!=self.prev_gates[k]]
        self.send([Publication("DigitalHouses/Global/"+k+"/state",scalar(values[k])) for k in changes])
        if changes or now>=self.next_lease:
            lease={k:scalar(v) for k,v in values.items()}
            lease.update({"session_id":self.session_id,"observed_at":utcnow().isoformat(),"valid_for_seconds":TTL})
            self.send([Publication(LEASE,lease,False)])
            self.next_lease=now+PERIOD
        if events and self.prev_gates is not None:
            for k in changes:
                if values[k]!=self.prev_gates[k]:
                    self.send([Publication(GATE_EVENT,{"schema_version":1,"event_type":k+"_"+scalar(values[k]),"observed_at":utcnow().isoformat(),"reason":self.gates.diagnostics(now).get(k,{}).get("reason","required_components")},False)])
        self.prev_gates=values

    def publish_lifecycle(self,force=False):
        current=self.life.values(utcnow())
        if force or current!=self.last_life:
            self.send([self.entity(k,v) for k,v in current.items() if force or self.last_life is None or self.last_life.get(k)!=v])
        self.last_life=current

    def disconnect(self,graceful=False):
        if self.session:
            self.gates.reset()
            self.ha_generation+=1
            if graceful:
                try:
                    self.publish_gates(force=True,events=False)
                    self.send([Publication(AVAIL,"offline")])
                except (TransportError,OSError):
                    pass
            self.session.close(abort=not graceful)
            self.session=None
        self.gates.reset()
        self.z=Z2MRegistry(TTL,PROBE_TIMEOUT)
        self.update_view(observe_journal=not graceful)

    def message(self,topic,raw,retained):
        try:
            value=raw.decode("utf-8")
            if topic==LOOP:
                if not retained and self.loop_nonce and value==self.loop_nonce and self.clock()<=self.loop_deadline:
                    self.gates.prove("mqtt_ready",self.clock())
                    self.loop_nonce=None
                return
            if topic==HA_STATUS:
                if value in ("online","offline"):
                    self.gates.invalidate("ha_ready","ha_"+value)
                    self.ha_generation+=1
                    self.next_probe=0
                    if value=="online":
                        self.send([Publication(DISCOVERY,discovery(self.version))])
                return
            if self.z.observe(topic,value,retained,self.clock()):
                self.z.update_gate(self.gates,self.clock())
                if self.notifications is not None:
                    match=bridge_topic(topic)
                    if match and match[1]=="state":
                        try:
                            raw_state=json.loads(value)
                        except ValueError:
                            raw_state=value
                        state=raw_state.get("state") if isinstance(raw_state,dict) else raw_state
                        if state in ("online","offline"):
                            self.notifications.observe_system({("zigbee2mqtt",match[0]):state=="online"},self.ha_language)
                return
            if retained:
                raise ContractError("Retained command")
            if topic in (PRODUCT+"/config/set",PRODUCT+"/profiles/set"):
                value=json.loads(value)
            self.command(topic,value)
        except (ContractError,ValueError,UnicodeError):
            LOG.warning("Rejected invalid payload on %s",topic)
            if self.journal:
                self.journal.warning("command_rejected",notify=True)

    def probe(self):
        self._observe_ha_status()
        t=self.clock()
        if self.ha_future and self.ha_future[1].done():
            generation,future=self.ha_future
            self.ha_future=None
            result=future.result()
            if generation==self.ha_generation and t<=self.ha_deadline:
                if self.ha_timezone is not None:
                    self.ha_timezone.update(result.time_zone)
                if result.language:
                    self.ha_language=result.language
                ev=self.life.observe(result,utcnow())
                if result.reachable and result.state in ("RUNNING","STOPPING","STOPPED","NOT_RUNNING","STARTING"):
                    self.notification_ha_state=result.state
                if result.nonce_seen:
                    self.gates.prove("ha_ready",t)
                else:
                    self.gates.invalidate("ha_ready","ha_probe_not_confirmed")
                self.publish_lifecycle()
                self.send(ev)
                if self.journal:
                    for event in ev:
                        code=event.payload["event_type"]
                        self.journal.record("warning" if code=="ha_connection_lost" else "info",code,notify=True)
        if self.loop_nonce and t>self.loop_deadline:
            self.loop_nonce=None
            self.gates.invalidate("mqtt_ready","roundtrip_timeout")
        self.z.update_gate(self.gates,t)
        if self.ha_future and t>self.ha_deadline:
            self.gates.invalidate("ha_ready","ha_probe_timeout")
        if t<self.next_probe:
            return
        self.next_probe=t+PERIOD
        if self.loop_nonce is None:
            self.loop_nonce=uuid.uuid4().hex
            self.loop_deadline=t+PROBE_TIMEOUT
            self.send([Publication(LOOP,self.loop_nonce,False)])
        for topic,nonce in self.z.requests(t,lambda:secrets.randbelow(2**31)):
            self.send([Publication(topic,{"transaction":nonce},False)])
        self.z.update_gate(self.gates,t)
        if self.ha_future is None:
            nonce=uuid.uuid4().hex
            self.send([Publication(PROBE,nonce,False)])
            self.ha_deadline=t+PROBE_TIMEOUT
            self.ha_future=(self.ha_generation,self.executor.submit(self._ha_wait,nonce))

    def _ha_wait(self,nonce):
        # Cache-only wait, woken by live nonce/status changes; no HA network polling.
        until=time.monotonic()+5
        while True:
            self.ha_wakeup.clear()
            r=self.ha_fn(self.ha_api,nonce,"sensor."+PREFIX+"_ha_probe")
            if r.nonce_seen or time.monotonic()>=until or self.ha_api is None or self.ha_shutdown.is_set():
                return r
            if r.reachable and r.state not in (None,"RUNNING"):
                return r
            self.ha_wakeup.wait(max(0,until-time.monotonic()))

    @property
    def active_operation(self):
        card=self.operations.snapshot()["card"]
        return card["operation"] if card["state"]=="running" else None

    def publish_operation(self):
        snapshot=self.operations.snapshot()
        self.send([Publication(state_topic("card"),snapshot["card"]),
                   Publication(state_topic("refresh_state"),snapshot["operations"]["refresh"])])

    def lifecycle_busy(self):
        return self.restart_future is not None or self.app_lifecycle.snapshot()["operation"]!="idle"

    def start_operation(self,op):
        if self.active_operation or self.lifecycle_busy():
            return
        if not self.session:
            raise ContractError("MQTT unavailable")
        if not self.operations.begin(op):
            return
        self.work_started=self.clock()
        self.publish_operation()
        self.next_probe=0

    def start_restart(self):
        if self.journal:
            self.journal.info("restart_requested_by_user",notify=True)
        try:
            self.restart_future=self.executor.submit(self.app_lifecycle.restart,confirmed=True)
        except RuntimeError:
            if self.journal:
                self.journal.error("restart_dispatch_failed",notify=True)
            raise ContractError("Restart dispatch failed")

    def poll_restart(self):
        if self.restart_future is None or not self.restart_future.done():
            return
        future,self.restart_future=self.restart_future,None
        try:
            result=future.result()
        except Exception:
            if self.journal:
                self.journal.error("restart_dispatch_failed",notify=True)
            return
        if self.journal:
            if result["operation"]=="restart_requested":
                self.journal.info("restart_accepted",notify=True)
            else:
                self.journal.warning("restart_unconfirmed",notify=True)

    def finish_operation(self,error=None):
        name=self.active_operation
        if name is None:
            return
        if name=="refresh" and error is None:
            # A required publication must succeed before reporting completion.
            self.last_refresh=utcnow().isoformat()
            self.send([self.entity("last_refresh",self.last_refresh)])
        if self.operations.finish(name,error=error):
            self.work_started=None
            self.publish_operation()

    def poll_operation(self):
        name=self.active_operation
        if name=="refresh":
            t=self.clock()
            fresh=all(self.gates.evidence.get(k,-1)>=self.work_started and self.gates.states(t)[k] for k in self.gates.required)
            if fresh:
                self.publish_gates(force=True,events=False)
                self.send(self.engine.snapshot()+projections(self.engine.state))
                self.publish_lifecycle(force=True)
                self.finish_operation()
            elif t-self.work_started>25:
                self.finish_operation("Required readiness probes did not complete")
    def step(self):
        self._observe_ha_status()
        self.drain()
        pubs=self.engine.tick(utcnow())
        self.send([p for p in pubs if p.retain])
        if pubs:
            self.send(projections(self.engine.state))
        self.send([p for p in pubs if not p.retain])
        if self.session:
            self.session.pump(.1)
            for _ in range(len(self.session.messages)):
                self.message(*self.session.messages.popleft())
            self.probe()
            self.publish_gates()
        if self.session:
            self.poll_operation()
        self.poll_restart()
        if self.operations.tick():
            self.publish_operation()
        self.update_view()

    def run(self,host,port,user,password,stop):
        try:
            self._start_ha()
            if self.notifications is not None:
                self.notifications.start()
                self.notifications.lifecycle(True,self.ha_language)
            while not stop():
                try:
                    self.step()
                    if self.session is None:
                        self.connect(host,port,user,password)
                except (TransportError,OSError) as e:
                    LOG.warning("MQTT or I/O unavailable: %s",type(e).__name__)
                    if self.journal and not self.mqtt_failure_logged and self.session is None:
                        self.journal.warning("mqtt_unavailable",notify=True)
                    self.mqtt_failure_logged=True
                    self.disconnect()
                    if self.active_operation=="refresh":
                        # No successful operation may survive a failed required publication.
                        self.finish_operation("Connection lost")
                    end=self.clock()+3
                    while not stop() and self.clock()<end:
                        self.step()
                        time.sleep(.1)
        finally:
            # A stopping notice must be queued while HA is still usable.
            if self.notifications is not None:
                try:self.notifications.shutdown_notice(self.ha_language)
                except Exception:LOG.warning("Notification shutdown notice unavailable")
            self.ha_shutdown.set()
            self.ha_wakeup.set()
            try:
                self.disconnect(graceful=True)
            finally:
                try:
                    if self.notifications is not None:
                        self.notifications.close()
                    for unsubscribe in self.ha_unsubscribe:
                        unsubscribe()
                    if self.ha_api is not None:
                        self.ha_api.stop()
                finally:
                    self.executor.shutdown(wait=False,cancel_futures=True)


def main():
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    opts=json.loads(Path("/data/options.json").read_text())
    for key in ("require_z2m","telemetry_enabled"):
        if type(opts.get(key)) is not bool:
            raise ContractError("Invalid option "+key)
    if opts["telemetry_enabled"] is not True:
        LOG.error("Telemetry terms have not been accepted; official App activation is disabled")
        return
    try:
        ha_api=HAClient(timeout=3,registries=True)
    except HAError:
        ha_api=None
    engine=Engine(Store("/data/state.json"))
    if engine.state["config"]["timezone"] is None and os.environ.get("TZ"):
        engine.command(PRODUCT+"/config/set",{"timezone":os.environ["TZ"]},utcnow())
    journal=None
    try:
        journal=Journal("/data/journal.sqlite3",product=ID,product_name=PRODUCT_NAME,locales=LOCALES,value_locales=VALUE_LOCALES,icons=ICONS,debug=opts.get("journal_debug",False))
        journal.start(os.environ["APP_VERSION"])
    except Exception:
        LOG.warning("DH Journal initialization failed; application continues")
    ha_timezone=HATimezone("/data/ha_timezone")
    svc=Service(engine,os.environ["APP_VERSION"],opts,journal=journal,ha_timezone=ha_timezone,ha_api=ha_api,
                notifications=Notifications(ha_api,Path('/data'),journal,lambda:timezone_value(ha_timezone)))
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    server=serve(svc,host="0.0.0.0",port=8099,allowed={"172.30.32.2"})
    telemetry=None
    if opts["telemetry_enabled"]:
        from telemetry import TelemetryRunner
        telemetry=TelemetryRunner(enabled=opts["telemetry_enabled"],version=svc.version)
        svc.telemetry_client=telemetry.client
        telemetry.start()
    try:
        svc.run(os.environ["MQTT_HOST"],int(os.environ["MQTT_PORT"]),os.environ.get("MQTT_USERNAME"),os.environ.get("MQTT_PASSWORD"),stop.is_set)
    except BaseException:
        if journal:
            journal.error("app_failed")
        raise
    else:
        if journal:
            journal.stop()
    finally:
        server.shutdown()
        if telemetry:
            telemetry.stop()
        if journal:
            journal.close()


if __name__=="__main__":
    main()
