"""Standalone notification app lifecycle and Ingress commands."""
import json
import logging
import os
from pathlib import Path
import signal
import sqlite3
import threading
from collections import deque

from dh_lib_ha import HAClient, HAError, HATimezone
from dh_lib_journal import Journal
from ha_timezone import timezone_value
from ingress import serve
from journal_events import LOCALES
from notification_core import NotificationError
from notifications import Notifications
from telemetry import PRODUCT, TelemetryRunner

LOG = logging.getLogger(__name__)


class Service:
    def __init__(self, notifications, version, *, ha_timezone=None, journal=None,
                 telemetry=None, language=None):
        self.notifications = notifications
        self.version = version
        self.ha_timezone = ha_timezone
        self.journal = journal
        self.telemetry = telemetry
        self.language = language
        self.notifications.ha_language=language
        self.stopping = False
        # Transfer meaningful ordered transitions to the existing lifecycle
        # thread, never perform journal disk I/O on the HA reader.
        self.status_wake = threading.Event()
        self.status_lock = threading.Lock()
        self.status_pending = deque()
        self.status_signature = None
        self.notify_subscription_active = False
        self.notify_subscription_gaps = 0

    def capture_ha_status(self, snapshot):
        signature = (snapshot.get("phase"),snapshot.get("connected"),snapshot.get("reason"),
                     snapshot.get("cache_ready"),snapshot.get("subscriptions_ready"),
                     tuple(sorted((k,v.get("fresh"),v.get("error")) for k,v in snapshot.get("resources",{}).items())),
                     tuple(sorted((k,v.get("state"),v.get("error")) for k,v in snapshot.get("events",{}).items())))
        with self.status_lock:
            if signature == self.status_signature:
                return
            self.status_signature=signature
            self.status_pending.append(snapshot)
            self.status_wake.set()

    def drain_ha_status(self):
        with self.status_lock:
            items=list(self.status_pending)
            self.status_pending.clear()
            self.status_wake.clear()
        if self.journal:
            for snapshot in items:
                self.journal.ha_status(snapshot)
                event=snapshot.get("events",{}).get("dh_notify",{})
                active=event.get("state")=="active"
                if self.notify_subscription_active and not active and not self.stopping and self.notifications.config["enabled"] and (not snapshot.get("connected") or event.get("state")=="error"):
                    self.notify_subscription_gaps+=1
                    self.notifications.report("notification_event_gap")
                self.notify_subscription_active=active

    def update_ha_config(self, _status):
        try:
            config = self.notifications.ha.config()
        except HAError:
            return
        self.ha_timezone.update(config.get("time_zone"))
        if isinstance(config.get("language"), str):
            self.language = config["language"]
            self.notifications.ha_language=self.language

    def view(self):
        ha = self.notifications.ha
        status = ha.status() if ha else {}
        return {
            "version": self.version,
            "ha_language": self.language,
            "notification_language": self.notifications.ui_language,
            "ha_timezone": timezone_value(self.ha_timezone),
            "ha_ready": status.get("ha_ready") is True,
            "ha_status": status,
            "notify_subscription_gaps": self.notify_subscription_gaps,
            "telemetry_status": self.telemetry.client.delivery_status if self.telemetry else "unknown",
            "notifications": self.notifications.view(),
        }

    def submit(self, topic, payload):
        with self.notifications.lock:
            if self.stopping:
                raise NotificationError("App is stopping")
            vacuum=None
            try:
                if topic == "internal/ha/retry":
                    if payload != {}:
                        raise NotificationError("Invalid HA retry request")
                    if self.notifications.ha:
                        self.notifications.ha.retry_now()
                elif topic == "internal/notifications/config":
                    if not isinstance(payload,dict) or set(payload)!={"config","revision"} or not isinstance(payload["revision"],str):
                        raise NotificationError("Settings revision required; reload the app")
                    self.notifications.configure(payload["config"],expected_revision=payload["revision"])
                elif topic == "internal/notifications/language":
                    if not isinstance(payload,dict) or set(payload)!={"language"} or not isinstance(payload["language"],str):
                        raise NotificationError("Invalid notification language")
                    self.notifications.set_language(payload["language"])
                elif topic == "internal/notifications/clear":
                    if (not isinstance(payload, dict) or set(payload) != {"confirm", "count", "token"}
                            or payload["confirm"] is not True or type(payload["count"]) is not int
                            or not isinstance(payload["token"], str)):
                        raise NotificationError("Explicit queue confirmation required")
                    self.notifications.clear_pending(payload["count"], payload["token"])
                elif topic == "internal/notifications/vacuum":
                    if not isinstance(payload,dict) or set(payload)!={"confirm"} or payload["confirm"] is not True:
                        raise NotificationError("Explicit VACUUM confirmation required")
                    vacuum=self.notifications.vacuum()
                elif topic == "internal/notifications/test":
                    if (not isinstance(payload, dict) or set(payload) != {"key"}
                            or (payload["key"] is not None and not isinstance(payload["key"], str))):
                        raise NotificationError("Invalid test recipient")
                    self.notifications.test(payload["key"])
                else:
                    raise NotificationError("Invalid command")
            except (OSError,sqlite3.Error):
                raise NotificationError("Notification storage failure") from None
            result=self.view()
            if vacuum is not None:result["vacuum"]=vacuum
            return result

    def close(self):
        with self.notifications.lock:
            self.stopping = True
            self.notifications.close()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    data = Path("/data")
    opts = json.loads((data / "options.json").read_text())
    if opts.get("telemetry_enabled") is not True:
        LOG.error("Accept the telemetry terms in Supervisor before activating DH Notify")
        return
    version = os.environ["APP_VERSION"]
    zone = HATimezone(data / "ha_timezone")
    ha = HAClient(timeout=3, registries=True, reconnect_max=30)
    journal = Journal(data / "journal.sqlite3", product=PRODUCT, product_name="DH Notify",
                      locales=LOCALES, debug=opts.get("journal_debug", False))
    notifications = Notifications(ha, data, journal, lambda: timezone_value(zone))
    telemetry = TelemetryRunner(enabled=True, version=version)
    service = Service(notifications, version, ha_timezone=zone, journal=journal, telemetry=telemetry)
    stopped = threading.Event()
    def stop_signal(*_):
        stopped.set()
        service.status_wake.set()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop_signal)
    unsubscribe = ha.on_status(service.capture_ha_status)
    server = None
    try:
        journal.start(version)
        ha.start()
        notifications.start()
        server = serve(service, host="0.0.0.0", port=8099, allowed={"172.30.32.2"})
        telemetry.start()
        while not stopped.is_set():
            service.status_wake.wait()
            service.drain_ha_status()
            service.update_ha_config(None)
    except BaseException:
        journal.error("app_failed")
        raise
    finally:
        if stopped.is_set():journal.stopping()
        if server:
            server.shutdown()
            server.server_close()
        service.close()
        ha.stop()
        unsubscribe()
        service.drain_ha_status()
        telemetry.stop()
        if stopped.is_set():
            journal.stop()
        journal.close()


if __name__ == "__main__":
    main()
