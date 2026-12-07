from pathlib import Path

import pytest

from app.config import ConfigError, load_config


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "digitalhouses_pve_agent.conf"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_config_uses_expected_defaults(tmp_path: Path):
    path = write_config(tmp_path, "[mqtt]\nhost = 192.168.11.33\n")
    config = load_config(path)
    assert config.general.instance_id == ""
    assert config.general.node_name == "PVE"
    assert config.general.log_level == "info"
    assert config.mqtt.port == 1883
    assert config.mqtt.topic_prefix == "DigitalHouses/Global/digitalhouses_pve_agent"
    assert config.mqtt.discovery_prefix == "homeassistant"
    assert config.mqtt.keepalive_seconds == 60
    assert config.telemetry.enabled is False


def test_load_config_requires_mqtt_host(tmp_path: Path):
    path = write_config(tmp_path, "[mqtt]\nport = 1883\n")
    with pytest.raises(ConfigError, match=r"mqtt\.host is required"):
        load_config(path)


def test_load_config_validates_explicit_instance_id(tmp_path: Path):
    path = write_config(tmp_path, "[general]\ninstance_id = Bad-ID\n[mqtt]\nhost = broker\n")
    with pytest.raises(ConfigError, match="general.instance_id"):
        load_config(path)


def test_ups_defaults_to_fixed_collection_cadence(tmp_path: Path):
    path = write_config(tmp_path, "[mqtt]\nhost = broker\n")
    config = load_config(path)
    assert config.ups.enabled is False
    assert config.ups.name == "ups"
    assert config.ups.host == "127.0.0.1"
    assert config.ups.port == 3493
    assert config.ups.poll_interval_seconds == 10.0
    assert config.ups.command_timeout_seconds == 3.0
    assert not hasattr(config.ups, "policy_apply_enabled")


def test_legacy_ups_poll_interval_is_ignored_for_upgrade_compatibility(tmp_path: Path):
    path = write_config(
        tmp_path,
        """[mqtt]
host = broker
[ups]
enabled = true
name = rackups
host = 127.0.0.1
port = 3493
poll_interval_seconds = 1
command_timeout_seconds = 2
""",
    )
    config = load_config(path)
    assert config.ups.enabled is True
    assert config.ups.name == "rackups"
    assert config.ups.host == "127.0.0.1"
    assert config.ups.port == 3493
    assert config.ups.poll_interval_seconds == 10.0
    assert config.ups.command_timeout_seconds == 2.0


def test_ups_config_validation(tmp_path: Path):
    bad = write_config(
        tmp_path,
        """[mqtt]
host = broker
[ups]
enabled = maybe
""",
    )
    with pytest.raises(ConfigError, match="ups.enabled"):
        load_config(bad)


def test_legacy_policy_apply_gate_is_ignored_for_upgrade_compatibility(tmp_path: Path):
    path = write_config(
        tmp_path,
        """[mqtt]
host = broker
[ups]
policy_apply_enabled = maybe
""",
    )
    config = load_config(path)
    assert not hasattr(config.ups, "policy_apply_enabled")


def test_telemetry_requires_explicit_true_opt_in(tmp_path: Path):
    path = write_config(
        tmp_path,
        """[mqtt]
host = broker
[telemetry]
enabled = true
""",
    )
    assert load_config(path).telemetry.enabled is True


def test_telemetry_rejects_non_boolean_value(tmp_path: Path):
    path = write_config(
        tmp_path,
        """[mqtt]
host = broker
[telemetry]
enabled = maybe
""",
    )
    with pytest.raises(ConfigError, match="telemetry.enabled"):
        load_config(path)


def test_distributed_example_is_safe_and_uses_current_defaults():
    example = Path(__file__).resolve().parents[1] / "examples/digitalhouses_pve_agent.conf.example"
    config = load_config(example)
    assert config.mqtt.topic_prefix == "DigitalHouses/Global/digitalhouses_pve_agent"
    assert config.events.pve_problem_debounce_seconds == 30.0
    assert not config.telemetry.enabled
    assert not config.telemetry.activation_allowed
