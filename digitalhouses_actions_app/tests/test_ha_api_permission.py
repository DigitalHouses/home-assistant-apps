"""Regression: HA Core proxy access is required to scan Aqara switches."""
from __future__ import annotations
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import yaml

from actions.ha_registry import HARegistryClient


ROOT = Path(__file__).resolve().parents[1]


class HAPermissionsTest(unittest.TestCase):
    def test_manifest_grants_minimum_ha_api_and_mqtt(self):
        conf = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
        self.assertTrue(conf["homeassistant_api"], "Supervisor must permit Core WebSocket at explicit Scan")
        self.assertTrue(conf["hassio_api"], "Read own App system options")
        self.assertEqual(conf["hassio_role"], "default", "Do not escalate Supervisor privileges")
        self.assertIn("mqtt:need", conf["services"])
        self.assertEqual(conf["boot"], "manual")
        self.assertEqual(conf["version"], "0.4.15")

    def test_registry_adapter_uses_shared_cache(self):
        from unittest.mock import Mock
        core=Mock()
        core.catalog.return_value={"devices":[{"id":"d"}],"areas":[],"entities":[],"states":[]}
        core.states.return_value={"sun.sun":{"entity_id":"sun.sun"}}
        adapter=HARegistryClient(core)
        self.assertEqual(adapter.fetch(),([{"id":"d"}],[],[]))
        self.assertEqual(adapter.fetch_states(),[{"entity_id":"sun.sun"}])
        core.catalog.assert_called_once_with()
        core.states.assert_called_once_with()
        core.request.assert_not_called()

    def test_unavailable_registry_never_returns_fake_empty_registry(self):
        from unittest.mock import Mock
        from dh_lib_ha import HAUnavailable
        core=Mock()
        core.catalog.side_effect=HAUnavailable("registry stale")
        with self.assertRaises(HAUnavailable):HARegistryClient(core).fetch()

if __name__ == "__main__":
    unittest.main()
