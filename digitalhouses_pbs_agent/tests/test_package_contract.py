"""PBS-owned package and standalone View contracts."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_product_files(self):
        for path in (
            "VERSION", "install.sh", "requirements.txt", "bin/dh-pbs-agent",
            "systemd/digitalhouses_pbs_agent.service", "app/collector.py",
            "app/events.py", "app/config.py", "app/cli.py", "app/mqtt.py",
            "app/main.py", "app/telemetry.py", "tests/test_telemetry.py",
            "dashboards/ru/13_pbs.yaml",
            "packages/locales/ru/dh_pbs_agent_notification_local_package.yaml",
        ):
            self.assertTrue((APP / path).is_file(), path)

    def test_standalone_view_and_package(self):
        view = yaml.safe_load((APP / "dashboards/ru/13_pbs.yaml").read_text())
        self.assertIsInstance(view, dict)
        self.assertEqual(view.get("path"), "dh_pbs_agent")
        self.assertEqual(view.get("type"), "sections")
        self.assertIsInstance(view.get("sections"), list)
        self.assertNotIn("views", view)
        self.assertNotIn("dashboard", view)
        package = yaml.safe_load((APP / "packages/locales/ru/dh_pbs_agent_notification_local_package.yaml").read_text())
        self.assertIsInstance(package, dict)
        self.assertEqual(list(package), ["dh_pbs_agent_notification_local_package"])
