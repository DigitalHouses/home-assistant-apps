"""Check actual producer catalogs, MQTT Discovery, and parsed HA automations."""
import unittest
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parents[1]

# Previously published event IDs must not silently disappear from both ends.
PUBLIC_EVENT_IDS = {
    'cpu_temperature_high', 'cpu_temperature_normal', 'cpu_throttling_started',
    'cpu_throttling_cleared', 'storage_usage_high', 'storage_usage_normal',
    'storage_nfs_unavailable', 'storage_nfs_restored', 'disk_temperature_high',
    'disk_temperature_normal', 'gpu_temperature_high', 'gpu_temperature_normal',
    'fan_control_restore_failed', 'fan_control_restored', 'disk_smart_failed',
    'disk_smart_restored', 'nut_unavailable', 'nut_restored',
    'power_state_unknown', 'power_state_restored', 'line_power_lost',
    'line_power_restored', 'low_battery_started', 'low_battery_cleared',
    'high_battery_started', 'high_battery_cleared', 'replace_battery_started',
    'replace_battery_cleared', 'bypass_started', 'bypass_ended',
    'calibration_started', 'calibration_ended', 'output_off',
    'output_restored', 'overload_started', 'overload_cleared',
    'trim_started', 'trim_ended', 'boost_started',
    'boost_ended', 'forced_shutdown_started', 'forced_shutdown_cleared',
    'alarm_started', 'alarm_cleared', 'battery_discharge_level_crossed',
    'battery_fully_charged', 'shutdown_committed', 'config_changed',
}


class PveEventContract(unittest.TestCase):
    def test_producer_discovery_notification_parity(self):
        from app.config import AppConfig, GeneralConfig, MqttConfig
        from app.identity import HostIdentity
        from app.production_v1 import DISK_EVENT_TYPES
        from app.memory_diagnostics import MEMORY_EVENT_TYPES
        from app.pve_problem_events import PVE_USER_EVENT_TYPES
        from app.ups_status_events import _STATUS_USER_EVENTS
        from app.ups_problem_events import _PROBLEM_EVENTS
        from app.shutdown_discovery import (
            build_shutdown_aware_pve_discovery_payload,
            build_shutdown_aware_ups_discovery_payload,
        )
        from app.ups_nut import parse_upsc_output
        mqtt = MqttConfig(host="broker", port=1883, username="", password="",
                          topic_prefix="DigitalHouses/Global/digitalhouses_pve_agent",
                          discovery_prefix="homeassistant", keepalive_seconds=60)
        config = AppConfig(general=GeneralConfig(instance_id="", node_name="PVE", log_level="info"),
                           mqtt=mqtt)
        identity = HostIdentity(machine_id="0123456789abcdef0123456789abcdef",
                                instance_id="node_a", hostname="pve", node_name="PVE")
        pve = build_shutdown_aware_pve_discovery_payload(config, identity, version="0.6.1")
        ups = build_shutdown_aware_ups_discovery_payload(
            mqtt, identity, version="0.6.1",
            snapshot=parse_upsc_output("ups.status: OL\nbattery.charge: 100\n"),
            capabilities=None, shutdown_policy=None)

        pve_types = set(PVE_USER_EVENT_TYPES) | set(DISK_EVENT_TYPES) | set(MEMORY_EVENT_TYPES) | {
            "storage_nfs_unavailable", "storage_nfs_restored"}
        ups_types = {e for pair in _STATUS_USER_EVENTS.values() for e in pair} | set(_PROBLEM_EVENTS.values()) | {
            "battery_discharge_level_crossed", "battery_fully_charged", "shutdown_committed", "config_changed"}
        self.assertTrue(PUBLIC_EVENT_IDS <= pve_types | ups_types)
        backup_types = {"backup_job_completed", "backup_job_failed"}
        expected = {
            "event.dh_pve_agent_diagnostic": pve_types,
            "event.dh_pve_agent_ups_diagnostic": ups_types,
            "event.dh_pve_agent_backup": backup_types,
        }
        discovered = {}
        for payload in (pve, ups):
            for component in payload["components"].values():
                if component.get("platform") == "event":
                    entity = component["default_entity_id"]
                    self.assertNotIn(entity, discovered)
                    self.assertEqual(component["qos"], 1)
                    self.assertEqual(len(component["event_types"]), len(set(component["event_types"])))
                    discovered[entity] = set(component["event_types"])
        self.assertEqual(discovered, expected)
        expected_pairs = {(entity, e) for entity, types in expected.items() for e in types}
        expected_pairs.remove(("event.dh_pve_agent_backup", "backup_job_completed"))
        def read_automations(path):
            source = (APP / path).read_text()
            data = yaml.safe_load(source)
            if "backup_write2admins" not in path:
                self.assertEqual(list(data), ["dh_pve_agent_notification_local_package"])
            self.assertNotIn("Дом Асыл", source)
            self.assertNotIn("script.write2log", source)
            if "write2admins" in path:
                self.assertNotIn("persistent_notification.create", source)
            return [a for package in data.values() for a in package["automation"]]
        def check(automations, delivery):
            backup_id = ("dh_pve_agent_backup_failed_write2admins" if delivery == "script.write2admins"
                         else "dh_pve_agent_backup_failed_notification")
            pairs, ids = set(), set()
            reminder = False
            for a in automations:
                self.assertNotIn(a["id"], ids)
                ids.add(a["id"])
                if a["id"] == "dh_pve_agent_replace_battery_reminder":
                    reminder = True
                    self.assertEqual(a["triggers"], [{"trigger": "time_pattern", "minutes": "0"}])
                    self.assertEqual(len(a["conditions"]), 1)
                    self.assertEqual(len(a["actions"]), 1)
                    self.assertEqual(a["conditions"][0]["entity_id"],
                                     "binary_sensor.dh_pve_agent_ups_replace_battery_problem")
                    self.assertEqual(a["conditions"][0]["state"], "on")
                    self.assertEqual(a["actions"][0]["action"], delivery)
                    data = a["actions"][0]["data"]
                    for entity in ("sensor.dh_pve_agent_ups_battery_charge",
                                   "sensor.dh_pve_agent_ups_battery_voltage"):
                        self.assertIn(entity, data["message"])
                    if delivery == "persistent_notification.create":
                        self.assertEqual(data["notification_id"], "dh_pve_agent_ups_replace_battery")
                    continue
                triggers = {}
                for t in a["triggers"]:
                    self.assertEqual(t["trigger"], "event.received")
                    self.assertEqual(t["options"]["event_type"], [t["id"]])
                    pair = (t["target"]["entity_id"], t["id"])
                    self.assertNotIn(pair, pairs)
                    pairs.add(pair)
                    triggers[t["id"]] = pair
                if a["id"] == "dh_pve_agent_notifications":
                    self.assertEqual(set(triggers.values()), {
                        pair for pair in expected_pairs if pair[0] != "event.dh_pve_agent_backup"})
                    self.assertEqual(a["alias"], "DH PVE Agent · Notifications")
                    self.assertEqual(a["mode"], "queued")
                    self.assertFalse(a.get("conditions"))
                    self.assertEqual(len(a["actions"]), 1)
                    branches = a["actions"][0]["choose"]
                    handled = []
                    for branch in branches:
                        self.assertEqual(len(branch["conditions"]), 1)
                        self.assertEqual(len(branch["sequence"]), 1)
                        condition = branch["conditions"][0]
                        self.assertEqual(condition["condition"], "trigger")
                        self.assertEqual(len(condition["id"]), 1)
                        handled.extend(condition["id"])
                        self.assertEqual(branch["sequence"][0]["action"], delivery)
                        data = branch["sequence"][0]["data"]
                        self.assertTrue(data["title"])
                        self.assertTrue(data["message"])
                    self.assertEqual(len(handled), len(set(handled)))
                    self.assertEqual(set(handled), set(triggers))
                    if delivery == "script.write2admins":
                        self.assertEqual(handled, list(triggers))
                    self.assertIn("trigger.to_state.attributes", str(branches))
                else:
                    self.assertEqual(a["id"], backup_id)
                    self.assertEqual(set(triggers.values()), {
                        ("event.dh_pve_agent_backup", "backup_job_failed")})
                    self.assertEqual(len(a["actions"]), 1)
                    self.assertEqual(a["actions"][0]["action"], delivery)
                    self.assertTrue(a["actions"][0]["data"]["title"])
                    self.assertTrue(a["actions"][0]["data"]["message"])
            self.assertTrue(reminder)
            self.assertEqual(ids, {"dh_pve_agent_notifications",
                                   backup_id,
                                   "dh_pve_agent_replace_battery_reminder"})
            self.assertEqual(pairs, expected_pairs)

        for path in (
            "packages/locales/ru/dh_pve_agent_notification_local_package.yaml",
            "examples/packages/dh_pve_agent_notification_local_package.yaml",
            "examples/packages/locales/ru/dh_pve_agent_notification_local_package.yaml",
        ):
            with self.subTest(path=path):
                check(read_automations(path), "persistent_notification.create")
        check(read_automations("examples/packages/locales/ru/dh_pve_agent_notification_write2admins.yaml")
              + read_automations("examples/packages/locales/ru/dh_pve_agent_backup_write2admins.yaml"),
              "script.write2admins")
