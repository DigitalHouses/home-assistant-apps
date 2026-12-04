#!/usr/bin/with-contenv bashio
set -Eeuo pipefail
: "${APP_VERSION:?APP_VERSION required}"
if ! bashio::config.true 'telemetry_enabled'; then
    bashio::log.error "DigitalHouses telemetry consent is required for official App activation."
    exit 1
fi
export TZ="$(bashio::supervisor.timezone)"
exec python3 /app/service.py
