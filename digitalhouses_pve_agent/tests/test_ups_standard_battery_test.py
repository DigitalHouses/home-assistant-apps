import subprocess

import pytest

from app.config import MqttConfig, UpsConfig
from app.discovery_ups import build_ups_discovery_payload
from app.identity import HostIdentity
from app.ups_control import (
    list_ups_commands,
    parse_upscmd_list_output,
)


def _mqtt():
    return MqttConfig(
        host="mqtt", port=1883, username="", password="",
        topic_prefix="DigitalHouses/Global/digitalhouses_pve_agent",
        discovery_prefix="homeassistant", keepalive_seconds=60,
    )


def _identity():
    return HostIdentity(
        machine_id="0123456789abcdef0123456789abcdef",
        instance_id="node_a", hostname="pve", node_name="PVE",
    )


def _components(caps):
    return build_ups_discovery_payload(
        _mqtt(), _identity(), version="0.5.52",
        snapshot=None, capabilities=caps,
    )["components"]


def test_snmp_standard_only_is_not_assumed_quick_or_deep():
    caps = parse_upscmd_list_output(
        "test.battery.start - Start a battery test\n"
        "calibrate.start - Start runtime calibration\n"
        "shutdown.return - Turn off UPS\n"
    )
    assert caps.battery_tests == ("standard",)
    assert caps.supports_test("standard")
    assert not caps.supports_test("quick")
    assert not caps.supports_test("deep")
    components = _components(caps)
    assert "test_standard" in components
    assert "test_quick" not in components
    assert "test_deep" not in components
    assert "test_stop" not in components
    assert components["test_standard"]["command_topic"].endswith("/ups/test/standard")
    assert components["standard_test_supported"]["default_entity_id"] == (
        "binary_sensor.dh_pve_agent_ups_standard_test_supported"
    )
    assert components["standard_test_supported"]["entity_category"] == "diagnostic"


def test_ietf_separate_commands_remain_separate():
    caps = parse_upscmd_list_output(
        "test.battery.start - General systems test\n"
        "test.battery.start.quick - Quick battery test\n"
        "test.battery.start.deep - Deep calibration\n"
        "test.battery.stop - Abort test\n"
    )
    assert caps.battery_tests == ("standard", "quick", "deep", "stop")
    for key in ("test_standard", "test_quick", "test_deep", "test_stop"):
        assert key in _components(caps)


@pytest.mark.parametrize("actions", [("standard",), ("standard", "quick", "deep", "stop")])
def test_battery_test_buttons_require_capabilities_and_credentials(actions):
    commands = {"standard": "test.battery.start", "quick": "test.battery.start.quick",
                "deep": "test.battery.start.deep", "stop": "test.battery.stop"}

    def runner(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="".join(
            f"{commands[action]} - Battery test\n" for action in actions), stderr="")

    for authorized in (False, True):
        config = UpsConfig(name="ups", command_username="operator" if authorized else "",
                           command_password="secret" if authorized else "")
        caps = list_ups_commands(config, runner=runner)
        assert set(caps.commands) == {commands[action] for action in actions}
        components = _components(caps)
        assert "capabilities" in components
        for action in commands:
            expected = authorized and action in actions
            assert caps.supports_test(action) is expected
            assert (f"test_{action}" in components) is expected
        assert caps.as_dict()["standard_test_supported"] is authorized
