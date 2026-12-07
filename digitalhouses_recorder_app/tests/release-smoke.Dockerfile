ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && PYTHONPATH=/app python3 -B -c "import sqlite3, paho.mqtt.client, paramiko, psycopg2, pymysql; from app import DatabaseMonitorApp; from discovery import build_discovery_payload; assert sqlite3.sqlite_version_info >= (3, 25, 0); assert build_discovery_payload('1.0.0')['components']"
