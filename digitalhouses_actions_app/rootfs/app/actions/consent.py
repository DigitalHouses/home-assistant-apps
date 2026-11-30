"""Policy 3 acceptance via the existing native HA option, not a new UI.

The one-time migration state lives in an app-owned table alongside the
action ledger. Never modify the telemetry identity or action history.
"""
from contextlib import closing
import logging
import sqlite3

LOG = logging.getLogger(__name__)
LEGACY_FILES = ("bindings.json", "telemetry.json", "actions_log.sqlite3",
                "last_scan.json", "lights.json", "sensor_timers.json", "schedule_history.json")


def authorize(raw, supervisor_factory, data):
    """Return (activation allowed, telemetry authorized).

    An upgrade must observe a cleared native option before accepting a new
    true value. Fresh installations see the Policy 3 disclosure from day one.
    A storage or Supervisor failure never authorizes transmission.
    """
    enabled = raw.get("telemetry_enabled") is True
    legacy = any((data / name).exists() for name in LEGACY_FILES)
    if not legacy and not enabled:
        return False, False
    try:
        with closing(sqlite3.connect(str(data / "actions_log.sqlite3"), timeout=.15)) as db:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS app_migration (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
                row = db.execute("SELECT value FROM app_migration WHERE name='telemetry_policy_3'").fetchone()
                if row is None and legacy:
                    supervisor = supervisor_factory()
                    options = supervisor.read()
                    if options.get("telemetry_enabled") is True:
                        supervisor.write({**options, "telemetry_enabled": False})
                        if supervisor.read().get("telemetry_enabled") is not False:
                            raise RuntimeError("Native consent reset not confirmed")
                    elif options.get("telemetry_enabled") is not False:
                        raise RuntimeError("Native consent unavailable")
                    db.execute("INSERT INTO app_migration VALUES ('telemetry_policy_3','pending')")
                    LOG.warning("Policy 3 migration: review and accept the updated terms in App Configuration, then start Actions")
                    return False, False
                if row is not None and row[0] not in ("pending", "accepted"):
                    raise ValueError("Invalid migration state")
                if not enabled:
                    return False, False
                db.execute("INSERT INTO app_migration VALUES ('telemetry_policy_3','accepted') ON CONFLICT(name) DO UPDATE SET value='accepted'")
                return True, True
    except Exception:
        LOG.error("Policy 3 acceptance cannot be persisted or verified; telemetry suspended")
        # Preserve control on storage/Supervisor faults, without any reporting.
        return enabled, False
