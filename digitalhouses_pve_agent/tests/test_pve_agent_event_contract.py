"""Check actual producer catalogs, MQTT Discovery, and parsed HA automations."""
import sys
import unittest
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parents[2] / "digitalhouses_pve_agent"


class PveEventContract(unittest.TestCase):
    def test_producer_discovery_notification_parity(self):
        sys.path.insert(0, str(APP))
        try:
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
        finally:
            sys.path.remove(str(APP))

        pve_types = set(PVE_USER_EVENT_TYPES) | set(DISK_EVENT_TYPES) | set(MEMORY_EVENT_TYPES) | {
            "storage_nfs_unavailable", "storage_nfs_restored"}
        ups_types = {e for pair in _STATUS_USER_EVENTS.values() for e in pair} | set(_PROBLEM_EVENTS.values()) | {
            "battery_discharge_level_crossed", "battery_fully_charged", "shutdown_committed", "config_changed"}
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
            data = yaml.safe_load((APP / path).read_text())
            return [a for package in data.values() for a in package["automation"]]
        def check(automations, delivery):
            pairs, ids = set(), set()
            reminder = False
            for a in automations:
                self.assertNotIn(a["id"], ids)
                ids.add(a["id"])
                if a["id"] == "dh_pve_agent_replace_battery_reminder":
                    reminder = True
                    self.assertEqual(a["triggers"][0]["minutes"], "0")
                    self.assertEqual(a["conditions"][0]["entity_id"],
                                     "binary_sensor.dh_pve_agent_ups_replace_battery_problem")
                    self.assertEqual(a["conditions"][0]["state"], "on")
                    self.assertEqual(a["actions"][0]["action"], delivery)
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
                    branches = a["actions"][0]["choose"]
                    handled = []
                    for branch in branches:
                        condition = branch["conditions"][0]
                        self.assertEqual(condition["condition"], "trigger")
                        handled.extend(condition["id"])
                        self.assertEqual(branch["sequence"][0]["action"], delivery)
                        self.assertIn("message", branch["sequence"][0]["data"])
                    self.assertEqual(len(handled), len(set(handled)))
                    self.assertEqual(set(handled), set(triggers))
                else:
                    self.assertEqual(a["actions"][0]["action"], delivery)
            self.assertTrue(reminder)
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
