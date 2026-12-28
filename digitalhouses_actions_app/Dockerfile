FROM ghcr.io/home-assistant/base:latest

ARG BUILD_VERSION="0.4.19-dev.1"
ARG BUILD_ARCH

ENV APP_VERSION="$BUILD_VERSION" PYTHONUNBUFFERED="1"

LABEL io.hass.version="$BUILD_VERSION" \
      io.hass.type="app" \
      io.hass.arch="$BUILD_ARCH"

RUN apk add --no-cache \
        ca-certificates \
        tzdata \
        python3 \
        py3-paho-mqtt \
        py3-websocket-client \
        py3-yaml
COPY rootfs /
RUN chmod a+x /run.sh && python3 -c 'import sqlite3; assert sqlite3.sqlite_version' && python3 -m compileall -q /app
CMD ["/run.sh"]
