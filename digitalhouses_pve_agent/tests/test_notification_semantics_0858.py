from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = [
    ROOT / "packages/locales/ru/dh_pve_agent_notification_local_package.yaml",
    *sorted((ROOT / "examples/packages").rglob("*notification*.yaml")),
]
ENV = Environment(undefined=StrictUndefined)


def branch(path, event_id):
    package = next(iter(yaml.safe_load(path.read_text()).values()))
    choices = package["automation"][0]["actions"][0]["choose"]
    for item in choices:
        ids = item["conditions"][0]["id"]
        if event_id in (ids if isinstance(ids, list) else [ids]):
            return item["sequence"][0]["data"]
    raise AssertionError(event_id)


def render(template, attrs):
    return ENV.from_string(template).render(trigger={"to_state": {"attributes": attrs}})


@pytest.mark.parametrize("path", PACKAGES)
def test_smart_failure_zero_is_not_unknown(path):
    data = branch(path, "disk_smart_failed")
    msg = render(data["message"], {
        "health_reasons": ["smart_failed"], "temperature_c": 42,
        "wear_used_percent": 0, "media_errors": 0,
        "unsafe_shutdowns": 0, "crc_errors": 0,
    })
    assert "SMART: FAILED" in msg
    assert "media errors: 0" in msg
    assert "CRC errors: 0" in msg
    assert "unsafe shutdowns: 0" in msg
    unknown = render(data["message"], {"health_reasons": [], "crc_errors": None})
    assert "CRC errors: —" in unknown


@pytest.mark.parametrize("path", PACKAGES)
def test_storage_capacity_recovery_is_scoped(path):
    title = render(branch(path, "storage_usage_normal")["title"], {"object_name": "local"})
    assert "ниже порога" in title or "usage below threshold" in title


def test_pbs_degraded_pool_notification_does_not_diagnose_disk():
    path = ROOT.parent / "digitalhouses_pbs_agent/packages/locales/ru/dh_pbs_agent_notification_local_package.yaml"
    msg = render(branch(path, "zfs_pool_degraded")["message"], {"pool": "test_pool", "zpool_state": "DEGRADED"})
    assert "DEGRADED" in msg
    assert "Необходимость замены диска не установлена" in msg
    assert "резервные копии" in msg
