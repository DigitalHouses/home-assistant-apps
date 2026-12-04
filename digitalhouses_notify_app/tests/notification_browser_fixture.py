"""Local Ingress and SQLite with an isolated test HA transport."""
from pathlib import Path
import tempfile

from ingress import serve
from notifications import Notifications
from service import Service
from test_notifications import HA

with tempfile.TemporaryDirectory() as directory:
    notifications = Notifications(HA(), Path(directory))
    service = Service(notifications, "0.1.0", language="ru")
    server = serve(service, host="127.0.0.1", port=0, allowed={"127.0.0.1"})
    print(server.server_address[1], flush=True)
    try:
        input()
    finally:
        server.shutdown()
        server.server_close()
        notifications.close()
