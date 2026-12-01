FROM ghcr.io/home-assistant/base:latest

ARG BUILD_VERSION="0.2.2"
ARG BUILD_ARCH

ENV APP_VERSION="${BUILD_VERSION}" \
    PYTHONUNBUFFERED="1"

LABEL \
    io.hass.version="${BUILD_VERSION}" \
    io.hass.type="app" \
    io.hass.arch="${BUILD_ARCH}"

RUN apk add --no-cache \
        py3-paho-mqtt \
        py3-paramiko \
        py3-psycopg2 \
        py3-pymysql \
        python3 \
        tzdata

COPY rootfs /

RUN python3 -c "import sqlite3; assert sqlite3.sqlite_version_info >= (3, 25, 0)" \
    && chmod a+x /run.sh \
    && python3 -m py_compile \
        /app/app.py \
        /app/config.py \
        /app/contracts.py \
        /app/control.py \
        /app/discovery.py \
        /app/identity_migration.py \
        /app/metrics.py \
        /app/rankings.py \
        /app/storage.py \
        /app/runtime_settings.py \
        /app/dh_lib_telemetry/__init__.py \
        /app/dh_lib_sync/__init__.py \
        /app/telemetry.py \
        /app/db/__init__.py \
        /app/db/base.py \
        /app/db/postgres.py \
        /app/db/mariadb.py \
        /app/db/sqlite.py

CMD ["/run.sh"]
