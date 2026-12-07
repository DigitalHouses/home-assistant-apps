ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && PYTHONPATH=/app python3 -B -c "import paho.mqtt.client as mqtt; from zigbee_monitor.mqtt_compat import create_mqtt_client; assert create_mqtt_client(mqtt, client_id='dh-zigbee-image-smoke') is not None"
