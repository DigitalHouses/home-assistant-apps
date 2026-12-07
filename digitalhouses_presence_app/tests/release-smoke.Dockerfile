ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && PYTHONPATH=/app python3 -B -c "from dh_presence.core import Engine; from dh_presence.discovery import discovery; import paho.mqtt.client; assert Engine() and discovery('1.0.0', [])"
