"""Local Ingress and SQLite with an isolated test HA transport."""
from pathlib import Path
import sys
import tempfile

from dh_lib_journal import Journal
from ingress import serve
from journal_events import LOCALES
from notification_core import NotificationQueue
from notifications import Notifications
from service import Service
from test_notifications import HA

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    journal = Journal(root / "journal.sqlite3", product="digitalhouses_notify_app", product_name="DH Notify", locales=LOCALES)
    journal.start("0.1.19-dev.3")
    # Exercise an initialized, empty history with the dispatcher disabled.
    NotificationQueue(root / "notifications.sqlite3").close()
    notifications = Notifications(HA(), root, journal)
    service = Service(notifications, "0.1.19-dev.3", language="ru", journal=journal)
    server = serve(service, host="127.0.0.1", port=0, allowed={"127.0.0.1"})
    print(server.server_address[1], flush=True)
    try:
        sys.stdin.readline()
    finally:
        server.shutdown()
        server.server_close()
        notifications.close()
        journal.close()
