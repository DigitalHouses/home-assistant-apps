ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && PYTHONPATH=/app python3 -B -c 'import sqlite3, websocket; from service import Service; from notification_core import NotificationQueue; assert sqlite3.sqlite_version and websocket.__version__ == "1.8.0"'
