"""Current Presence capability contract and denied privilege escalation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validators.common import ValidationError
from validators.products.presence_app import validate_presence_network_policy


def approved():
    return {
        "host_network": True, "privileged": ["NET_RAW"], "ingress": True,
        "ingress_port": 8099, "panel_admin": False,
    }


class PresencePrivilegedPilotTests(unittest.TestCase):
    def test_current_minimal_network_rights_pass(self):
        validate_presence_network_policy(approved())

    def test_version_number_does_not_change_privilege_policy(self):
        for version in ("0.1.43", "1.0.0", "20.0.0"):
            with self.subTest(version=version):
                validate_presence_network_policy({**approved(), "version": version})
                with self.assertRaises(ValidationError):
                    validate_presence_network_policy({
                        **approved(), "version": version,
                        "privileged": ["NET_RAW", "NET_ADMIN"],
                    })

    def test_disallow_net_admin_full_access_docker_api_and_disabled_apparmor(self):
        for additional in (
            {"privileged": ["NET_RAW", "NET_ADMIN"]},
            {"privileged": ["SYS_ADMIN"]},
            {"full_access": True},
            {"docker_api": True},
            {"apparmor": False},
            {"hassio_role": "manager"},
            {"host_pid": True},
            {"host_ipc": True},
            {"host_dbus": True},
            {"host_uts": True},
            {"map": ["homeassistant_config:rw"]},
        ):
            with self.subTest(additional=additional):
                with self.assertRaises(ValidationError):
                    validate_presence_network_policy({**approved(), **additional})

    def test_disallow_any_public_ports_or_disabled_ingress(self):
        for extra in (
            {"ingress": False},
            {"ingress_port": 9999},
            {"panel_admin": True},
            {"ports": {"8099/tcp": 8099}},
            {"ports_description": {"8099/tcp": "UI"}},
            {"privileged": []},
            {"host_network": False},
        ):
            with self.subTest(extra=extra):
                with self.assertRaises(ValidationError):
                    validate_presence_network_policy({**approved(), **extra})


if __name__ == "__main__":
    unittest.main()
