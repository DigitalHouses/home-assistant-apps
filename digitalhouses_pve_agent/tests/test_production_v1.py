import json
from pathlib import Path

from app.disk_temperature import DiskTemperatureSample
from app.production_v1 import (
    ResilientProductionCollectors,
    boot_time_iso,
    parse_primary_ip,
)
from app.state_store import StateStore
from app.topology import GuestStorageSource

FIX = Path(__file__).parent / "fixtures" / "disks"
GUEST_FIX = Path(__file__).parent / "fixtures" / "guests"


def _collector(tmp_path, topology=None):
    return ResilientProductionCollectors(
        node_name="PVE",
        disk_state_store=StateStore(tmp_path / "disks.json"),
        topology=topology,
    )


def test_host_helpers_return_ready_to_publish_values():
    assert boot_time_iso(1788813522) == "2026-09-07T20:38:42+00:00"
    assert parse_primary_ip(
        '[{"dst":"1.1.1.1","gateway":"192.168.11.1","prefsrc":"192.168.11.30","dev":"vmbr0"}]'
    ) == "192.168.11.30"
    assert parse_primary_ip("not json") is None



def test_host_collection_exposes_boot_time_and_route_ip_without_real_host_io(tmp_path, monkeypatch):
    from app.app import CollectorSample
    from app.production import ProductionCollectors

    monkeypatch.setattr(ProductionCollectors, "host",
                        lambda self: CollectorSample({"boot_time_epoch": 1788813522}, {}))
    monkeypatch.setattr("app.production_v1._run",
                        lambda argv, **kwargs: '[{"prefsrc":"192.0.2.10"}]')
    collector = _collector(tmp_path)
    sample = collector.host()
    assert sample.data["boot_time"] == "2026-09-07T20:38:42+00:00"
    assert sample.data["primary_ip"] == "192.0.2.10"
    assert sample.metrics["boot_time"].value == sample.data["boot_time"]
    assert sample.metrics["primary_ip"].value == sample.data["primary_ip"]
    def unavailable(*args, **kwargs):
        raise OSError("route unavailable")
    monkeypatch.setattr("app.production_v1._run", unavailable)
    sample = collector.host()
    assert sample.data["primary_ip"] is None
    assert "primary_ip" not in sample.metrics


def test_one_smart_read_failure_marks_only_that_disk_unavailable(tmp_path, monkeypatch):
    collector = _collector(tmp_path)
    raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: raw)

    first = collector.smart()
    disk_id = next(iter(first.data))
    assert first.data[disk_id]["available"] is True

    def fail(entry):
        raise TimeoutError("smartctl timeout")

    monkeypatch.setattr(collector, "_smart_read", fail)
    second = collector.smart()

    assert list(second.data) == [disk_id]
    assert second.data[disk_id]["available"] is False
    assert "smartctl timeout" in second.data[disk_id]["error"]
    assert second.metrics[f"{disk_id}.available"].value is False


def test_missing_disk_requires_three_authoritative_scans_before_removal(tmp_path, monkeypatch):
    collector = _collector(tmp_path)
    raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: raw)

    first = collector.smart()
    disk_id = next(iter(first.data))

    monkeypatch.setattr(collector, "_smart_scan", lambda: ())
    second = collector.smart()
    third = collector.smart()
    fourth = collector.smart()

    assert disk_id in second.data
    assert disk_id in third.data
    assert second.data[disk_id]["available"] is False
    assert third.data[disk_id]["available"] is False
    assert disk_id not in fourth.data


def test_resilient_smart_state_is_json_serializable(tmp_path, monkeypatch):
    collector = _collector(tmp_path)
    raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: raw)

    sample = collector.smart()
    json.dumps(sample.data)
    json.dumps({key: metric.value for key, metric in sample.metrics.items()})


def test_health_smart_keeps_temperature_in_snapshot_but_not_temperature_metric(tmp_path, monkeypatch):
    collector = _collector(tmp_path)
    raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: raw)

    sample = collector.smart()
    disk_id = next(iter(sample.data))

    assert sample.data[disk_id]["temperature_c"] == 57.0
    assert f"{disk_id}.temperature_c" not in sample.metrics


def test_slow_disk_temperature_uses_persisted_inventory_without_full_smart_scan(tmp_path, monkeypatch):
    collector = _collector(tmp_path)
    raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: raw)
    health = collector.smart()
    disk_id = next(iter(health.data))

    monkeypatch.setattr(
        collector,
        "_smart_scan",
        lambda: (_ for _ in ()).throw(AssertionError("full SMART scan must not run")),
    )
    monkeypatch.setattr(
        collector._disk_temperature_reader,
        "read",
        lambda path: DiskTemperatureSample(path, 42.0, "sysfs"),
    )

    sample = collector.disk_temperature()

    assert sample.data[disk_id]["temperature_c"] == 42.0
    assert sample.data[disk_id]["source"] == "sysfs"
    assert sample.metrics[f"{disk_id}.temperature_c"].value == 42.0


class FakeTopology:
    def __init__(self):
        self.status = "running"
        self.commands = []
        self.source = GuestStorageSource(
            guest_id="700",
            guest_name="TrueNAS",
            guest_status="running",
            device_path="/dev/sdb",
            model="Samsung SSD 850 EVO 1TB",
            serial="S2PWNX0H603177N",
            wwn="0x5002538d41046527",
            size_bytes=1000204886016,
            transport="sata",
            passthrough_hostpci="hostpci0",
        )

    def vm_storage_sources(self):
        source = self.source
        if source.guest_status == self.status:
            return (source,)
        return (GuestStorageSource(**{**source.__dict__, "guest_status": self.status}),)

    def guest_status(self, guest_id):
        assert guest_id == "700"
        return self.status

    def qga_state(self, guest_id):
        return "available" if self.status == "running" else "unavailable"

    def guest_exec(self, guest_id, command, *, timeout=12.0):
        assert guest_id == "700"
        self.commands.append(command)
        if self.status != "running":
            raise RuntimeError("guest is not running")
        if "smartctl -a -j /dev/sdb" in command:
            return (GUEST_FIX / "samsung_850_evo_smart.json").read_text()
        if "smartctl -A -j -n standby /dev/sdb" in command:
            return '{"temperature":{"current":36}}'
        raise AssertionError(command)


def _find_serial(sample, serial):
    return next(value for value in sample.data.values() if value.get("serial") == serial)


def test_smart_merges_local_nvme_and_vm700_passthrough_ssd(tmp_path, monkeypatch):
    topology = FakeTopology()
    collector = _collector(tmp_path, topology=topology)
    local_raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: local_raw)

    sample = collector.smart()
    local = _find_serial(sample, "S7M3NL0Y413841D")
    guest = _find_serial(sample, "S2PWNX0H603177N")
    assert local["available"] is True
    assert guest["model"] == "Samsung SSD 850 EVO 1TB"
    assert guest["available"] is True
    assert guest["source_type"] == "guest"
    assert guest["source_guest_id"] == "700"
    assert guest["source_guest_name"] == "TrueNAS"
    assert guest["source_device_path"] == "/dev/sdb"
    assert guest["passthrough_hostpci"] == "hostpci0"


def test_slow_guest_disk_temperature_uses_bounded_guest_smart_not_full_health(tmp_path, monkeypatch):
    topology = FakeTopology()
    collector = _collector(tmp_path, topology=topology)
    local_raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: local_raw)
    health = collector.smart()
    guest_id = next(
        disk_id for disk_id, item in health.data.items() if item.get("source_type") == "guest"
    )
    topology.commands.clear()
    monkeypatch.setattr(
        collector._disk_temperature_reader,
        "read",
        lambda path: DiskTemperatureSample(path, 40.0, "sysfs"),
    )

    sample = collector.disk_temperature()

    assert sample.data[guest_id]["temperature_c"] == 36.0
    assert sample.data[guest_id]["source"] == "guest_smartctl"
    assert topology.commands == ["smartctl -A -j -n standby /dev/sdb"]
    assert all(" -a " not in f" {command} " for command in topology.commands)


def test_stopped_vm_marks_guest_disk_unavailable_without_removing_local_disk(tmp_path, monkeypatch):
    topology = FakeTopology()
    collector = _collector(tmp_path, topology=topology)
    local_raw = (FIX / "nvme_samsung_990_evo.json").read_text()
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: local_raw)

    first = collector.smart()
    assert _find_serial(first, "S2PWNX0H603177N")["available"] is True

    topology.status = "stopped"
    second = collector.smart()
    assert _find_serial(second, "S2PWNX0H603177N")["available"] is False
    assert _find_serial(second, "S7M3NL0Y413841D")["available"] is True



def test_unsafe_shutdown_growth_is_queued_atomically_once_per_observation(tmp_path, monkeypatch):
    collector = _collector(tmp_path)
    scan = json.loads((FIX / "nvme_samsung_990_evo.json").read_text())
    counter = scan["nvme_smart_health_information_log"]
    monkeypatch.setattr(collector, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
    monkeypatch.setattr(collector, "_smart_read", lambda entry: json.dumps(scan))
    store = collector.disk_state_store

    first = collector.smart()
    disk_id = next(iter(first.data))
    assert store.load()["pending_unsafe_shutdown_events"] == []

    counter["unsafe_shutdowns"] = 27
    second = collector.smart()
    assert second.data[disk_id]["health_state"] == "WARNING"
    queued = store.load()["pending_unsafe_shutdown_events"]
    assert len(queued) == 1
    event = queued[0]
    assert event["event_type"] == "disk_unsafe_shutdowns_increased"
    assert event["object_id"] == disk_id
    assert event["metric"] == "unsafe_shutdowns"
    assert event["previous_value"] == 25
    assert event["current_value"] == 27
    assert event["delta"] == 2
    assert event["cause"] == "unknown"
    assert event["event_id"]
    assert event["observed_at"]

    collector.smart()
    assert len(store.load()["pending_unsafe_shutdown_events"]) == 1

    # Replacement/firmware reset of an accumulating counter is a new baseline.
    counter["unsafe_shutdowns"] = 1
    collector.smart()
    assert len(store.load()["pending_unsafe_shutdown_events"]) == 1

    counter["unsafe_shutdowns"] = 2
    collector.smart()
    queued = store.load()["pending_unsafe_shutdown_events"]
    assert len(queued) == 2
    assert queued[-1]["previous_value"] == 1
    assert queued[-1]["current_value"] == 2


def test_unsafe_shutdown_growth_requires_existing_numeric_baseline(tmp_path):
    from dataclasses import replace
    from app.collectors.smart import parse_smart_json
    from app.production_v1 import unsafe_shutdown_growth_event

    snapshot = parse_smart_json(
        json.loads((FIX / "nvme_samsung_990_evo.json").read_text()),
        "/dev/nvme0",
    )
    assert unsafe_shutdown_growth_event("nvme", snapshot, None) is None
    assert unsafe_shutdown_growth_event("nvme", snapshot, {}) is None
    assert unsafe_shutdown_growth_event("nvme", snapshot, {"unsafe_shutdowns": True}) is None
    assert unsafe_shutdown_growth_event("nvme", replace(snapshot, unsafe_shutdowns=None), {"unsafe_shutdowns": 24}) is None
    assert unsafe_shutdown_growth_event("nvme", snapshot, {"unsafe_shutdowns": 26}) is None
    assert unsafe_shutdown_growth_event("nvme", snapshot, {"unsafe_shutdowns": 25}) is None
    assert unsafe_shutdown_growth_event("nvme", snapshot, {"unsafe_shutdowns": 24})["delta"] == 1


def test_wearout_checkpoint_and_outbox_survive_restart_and_metric_reset(tmp_path, monkeypatch):
    scan = json.loads((FIX / "nvme_samsung_990_evo.json").read_text())
    counter = scan["nvme_smart_health_information_log"]
    def collector():
        result = _collector(tmp_path)
        monkeypatch.setattr(result, "_smart_scan", lambda: (("/dev/nvme0", "-d", "nvme"),))
        monkeypatch.setattr(result, "_smart_read", lambda entry: json.dumps(scan))
        return result
    c = collector()
    c.smart()
    counter["percentage_used"] = 69
    c = collector()
    c.smart()
    pending = c.disk_state_store.load()["pending_unsafe_shutdown_events"]
    assert len(pending) == 1
    assert pending[0]["severity"] == "info"
    assert pending[0]["previous_value"] == 3
    counter["percentage_used"] = 92
    c.smart()
    pending = c.disk_state_store.load()["pending_unsafe_shutdown_events"]
    assert pending[-1]["crossed_thresholds"] == [70, 90]
    assert pending[-1]["severity"] == "critical"
    assert pending[-1]["delta"] == 23
    assert len(pending) == 2
    c.smart()
    assert c.disk_state_store.load()["pending_unsafe_shutdown_events"] == pending
    counter["percentage_used"] = 1
    c.smart()
    assert c.disk_state_store.load()["pending_unsafe_shutdown_events"] == pending
    counter["percentage_used"] = 3
    c.smart()
    events = c.disk_state_store.load()["pending_unsafe_shutdown_events"]
    assert len(events) == 3
    assert len({e["event_id"] for e in events}) == 3


def test_wearout_requires_verified_identity_and_same_metric_source():
    from dataclasses import replace
    from app.production import _checkpoint
    from app.production_v1 import wearout_growth_event
    from app.collectors.smart import parse_smart_json
    snapshot = parse_smart_json(json.loads((FIX / "nvme_samsung_990_evo.json").read_text()), "/dev/nvme0")
    previous = _checkpoint(snapshot)
    new = replace(snapshot, wear_used_percent=4)
    assert wearout_growth_event("fallback_123", new, previous) is None
    assert wearout_growth_event("serial_test", new, {}) is None
    assert wearout_growth_event("serial_test", replace(new, wear_event_source=None), previous) is None
    assert wearout_growth_event("serial_test", replace(new, wear_used_percent=None), previous) is None
    assert wearout_growth_event("serial_test", replace(new, wear_used_percent=float("nan")), previous) is None
    assert wearout_growth_event("serial_test", replace(new, wear_event_source="ata_Percentage_Used"), previous) is None
    event = wearout_growth_event("serial_test", new, previous, source={"source_type":"guest", "source_guest_id":"700"})
    assert event["event_type"] == "disk_wearout_increased"
    assert event["source_guest_id"] == "700"


def test_unsafe_shutdown_id_does_not_collide_after_reset():
    from dataclasses import replace
    from app.collectors.smart import parse_smart_json
    from app.production_v1 import unsafe_shutdown_growth_event
    snapshot = parse_smart_json(json.loads((FIX / "nvme_samsung_990_evo.json").read_text()), "/dev/nvme0")
    snapshot = replace(snapshot, unsafe_shutdowns=27)
    a = unsafe_shutdown_growth_event("serial_test", snapshot, {"unsafe_shutdowns": 25})
    b = unsafe_shutdown_growth_event("serial_test", snapshot, {"unsafe_shutdowns": 1})
    assert a["event_id"] != b["event_id"]


def test_samsung_850_wear_upgrade_baseline_and_growth(tmp_path, monkeypatch):
    data = json.loads((FIX / "samsung_850_evo_1tb_wear.json").read_text())
    attr = data["ata_smart_attributes"]["table"][0]

    def collector():
        c = _collector(tmp_path)
        monkeypatch.setattr(c, "_smart_scan", lambda: (("/dev/sdb", "-d", "ata"),))
        monkeypatch.setattr(c, "_smart_read", lambda entry: json.dumps(data))
        return c

    c = collector()
    c.smart()
    state = c.disk_state_store.load()
    disk_id = next(iter(state["checkpoints"]))
    # Simulate the checkpoint from 0.6.1, which had no verified source.
    state["checkpoints"][disk_id].pop("wear_event_source")
    state["checkpoints"][disk_id].pop("wear_used_percent")
    c.disk_state_store.save(state)
    c = collector()
    c.smart()
    state = c.disk_state_store.load()
    assert state["checkpoints"][disk_id]["wear_used_percent"] == 2
    assert state["pending_unsafe_shutdown_events"] == []
    attr["raw"]["value"] = 30
    c.smart()
    assert c.disk_state_store.load()["pending_unsafe_shutdown_events"] == []
    attr["value"] = 97
    c = collector()
    c.smart()
    events = c.disk_state_store.load()["pending_unsafe_shutdown_events"]
    assert len(events) == 1
    assert events[0]["event_type"] == "disk_wearout_increased"
    assert events[0]["previous_value"] == 2
    assert events[0]["delta"] == 1
    c.smart()
    assert c.disk_state_store.load()["pending_unsafe_shutdown_events"] == events


def test_guest_temperature_batch_preserves_individual_errors(tmp_path, monkeypatch):
    topology = FakeTopology()
    collector = _collector(tmp_path, topology=topology)
    paths = ["/dev/sdb", "/dev/sdc", "/dev/sdd"]
    collector.disk_state_store.save({
        "inventory": {str(n): {"source_type": "guest"} for n in range(3)},
        "last_data": {str(n): {"source_type": "guest", "source_guest_id": "700",
                              "source_device_path": path} for n, path in enumerate(paths)},
    })
    calls = []
    def run(guest_id, command, *, timeout):
        calls.append(command)
        assert guest_id == "700"
        assert timeout == 36.0
        assert all(f"smartctl -A -j -n standby {path}" in command for path in paths)
        return ("DH_TEMP_BEGIN_0\n{\"temperature\":{\"current\":36}}\nDH_TEMP_END_0:0\n"
                "DH_TEMP_BEGIN_1\n{}\nDH_TEMP_END_1:2\n"
                "DH_TEMP_BEGIN_2\n{\"temperature\":{\"current\":42}}\nDH_TEMP_END_2:0\n")
    monkeypatch.setattr(topology, "guest_exec", run)
    sample = collector.disk_temperature()
    assert len(calls) == 1
    assert [sample.data[str(n)]["temperature_c"] for n in range(3)] == [36.0, None, 42.0]
    assert "exitcode=2" in sample.data["1"]["error"]
    assert not sample.data["1"]["available"]


def test_guest_temperature_batch_framing_failure_uses_single_disk_fallback(tmp_path, monkeypatch):
    topology = FakeTopology()
    collector = _collector(tmp_path, topology=topology)
    collector.disk_state_store.save({
        "inventory": {str(n): {"source_type": "guest"} for n in range(2)},
        "last_data": {str(n): {"source_type": "guest", "source_guest_id": "700",
                              "source_device_path": path} for n, path in enumerate(["/dev/sdb", "/dev/sdc"])},
    })
    calls = []
    def run(guest_id, command, *, timeout):
        calls.append(command)
        if "DH_TEMP_BEGIN" in command:
            return "truncated"
        return '{"temperature":{"current":35}}'
    monkeypatch.setattr(topology, "guest_exec", run)
    result = collector.disk_temperature()
    assert len(calls) == 3
    assert all(r["temperature_c"] == 35 for r in result.data.values())
    topology.status = "stopped"
    calls.clear()
    assert not any(r["available"] for r in collector.disk_temperature().data.values())
    assert calls == []


def test_guest_temperature_batch_timeout_does_not_repeat_guest_work(tmp_path, monkeypatch):
    topology = FakeTopology()
    collector = _collector(tmp_path, topology=topology)
    collector.disk_state_store.save({
        "inventory": {str(n): {"source_type": "guest"} for n in range(2)},
        "last_data": {str(n): {"source_type": "guest", "source_guest_id": "700",
                              "source_device_path": path} for n, path in enumerate(["/dev/sdb", "/dev/sdc"])},
    })
    calls = []
    def run(guest_id, command, *, timeout):
        calls.append(command)
        raise TimeoutError("guest command did not complete")
    monkeypatch.setattr(topology, "guest_exec", run)
    result = collector.disk_temperature()
    assert len(calls) == 1
    assert all(not r["available"] and "TimeoutError" in r["error"] for r in result.data.values())
