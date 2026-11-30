#!/usr/bin/env bash
# Test the actual locally available container image (including immutable digests).
set -euo pipefail
product="$1"
image="$2"
docker run --rm --entrypoint /bin/sh "$image" -ec 'test -x /run.sh; python3 --version'
case "$product" in
  digitalhouses_actions_app)
    code='import sys; sys.path.insert(0, "/app"); from actions.runtime import Application; import paho.mqtt.client; print("Actions App MQTT runtime OK")'
    ;;
  digitalhouses_zigbee_monitor_app)
    code='import sys; sys.path.insert(0, "/app"); import paho.mqtt.client as mqtt; from zigbee_monitor.mqtt_compat import create_mqtt_client; c = create_mqtt_client(mqtt, client_id="dh-zigbee-image-smoke"); assert c is not None; print("HAOS container MQTT client OK")'
    ;;
  digitalhouses_sync_app)
    code='import sys; sys.path.insert(0, "/app"); from app import create_mqtt_client, on_connect; from resource_preview import PreviewCatalog; from local_audit import LocalAuditor; c = create_mqtt_client(); assert c is not None; assert PreviewCatalog(); assert LocalAuditor(); print("HAOS MQTT + preview + local audit imports OK")'
    ;;
  digitalhouses_system_globals_app)
    code='import sys; sys.path.insert(0, "/app"); from runtime import Session; from service import Service; from discovery import discovery; assert Session("127.0.0.1",1883,None,None); assert discovery("0.1.0")'
    ;;
  digitalhouses_network_app)
    docker run --rm --entrypoint /bin/sh "$image" -ec 'test -x /usr/local/bin/dh-network'
    exit 0
    ;;
  *) exit 0 ;;
esac
docker run --rm --entrypoint python3 "$image" -c "$code"
