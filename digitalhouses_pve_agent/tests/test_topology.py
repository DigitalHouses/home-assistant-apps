from __future__ import annotations

import json
from pathlib import Path

from app.topology import TopologyManager

FIX = Path(__file__).parent / "fixtures" / "guests"

LSPCI = """0000:00:02.0 VGA compatible controller [0300]: Intel Corporation Alder Lake-N [UHD Graphics] [8086:46d1]\n0000:00:17.0 SATA controller [0106]: Intel Corporation Device [8086:54d3]\n"""


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, *, timeout=20.0, check=True):
        argv = tuple(argv)
        self.calls.append(argv)
        if argv == ("lspci", "-Dnn"):
            return LSPCI
        if argv and argv[0] == "perl" and argv[1].endswith("pve-pci-inventory"):
            if getattr(self, "native_failure", False):
                raise RuntimeError("native helper unavailable")
            usb_devices = [
                {"guest_id": vmid, "config_key": "usb0",
                 "vendor_id": "1a86", "product_id": "7523"}
                for vmid in ("110", "99100") if vmid in argv[2:]
            ]
            if getattr(self, "native_inventory", None) is not None:
                payload = dict(self.native_inventory)
                payload.setdefault("usb_devices", usb_devices)
                payload.setdefault("usb_errors", [])
                return json.dumps(payload)
            devices = []
            if "700" in argv[2:]:
                devices.append({
                    "guest_id": "700", "config_key": "hostpci0",
                    "pci_address": "0000:00:17.0", "pci_class": "0x010601",
                    "vendor_id": "0x8086", "device_id": "0x54d3",
                })
            if "501" in argv[2:]:
                devices.append({
                    "guest_id": "501", "config_key": "hostpci0",
                    "pci_address": "0000:00:02.0", "pci_class": "0x030000",
                    "vendor_id": "0x8086", "device_id": "0x46d1",
                })
            return json.dumps({"schema": 1, "devices": devices, "errors": [],
                               "usb_devices": usb_devices, "usb_errors": []})
        if argv[:2] == ("qm", "agent"):
            return ""
        if argv[:4] == ("udevadm", "info", "--query=property", "--path"):
            path = argv[4]
            if path.endswith("/1-3"):
                return """ID_VENDOR_FROM_DATABASE=QinHeng Electronics
ID_MODEL_FROM_DATABASE=CH340 serial converter
"""
            if path.endswith("/1-4"):
                return """ID_VENDOR_FROM_DATABASE=Cyber Power System, Inc.
ID_MODEL_FROM_DATABASE=PR1500LCDRT2U UPS
"""
            if path.endswith("/1-10"):
                return """ID_VENDOR_FROM_DATABASE=Intel Corp.
ID_MODEL_FROM_DATABASE=AX201 Bluetooth
"""
            return ""
        if argv[:3] == ("qm", "guest", "exec") and argv[3] == "700":
            return (FIX / "qga_lsblk_vm700.json").read_text()
        raise AssertionError(f"unexpected command: {argv}")


def config_reader(kind: str, guest_id: str) -> str:
    if kind == "vm" and guest_id == "700":
        return (FIX / "vm_700.conf").read_text()
    if kind == "vm" and guest_id == "501":
        return (FIX / "vm_501.conf").read_text()
    if kind == "vm" and guest_id in {"110", "99100"}:
        return "agent: 1\nname: haos\nusb0: host=1a86:7523\n"
    if kind == "vm":
        return "agent: 1\nname: haos\n"
    return "hostname: recorder\n"


def _write_pve_cache(root: Path, *, vm700_status: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / ".vmlist").write_text(
        json.dumps(
            {
                "version": 9,
                "ids": {
                    "110": {"node": "pve", "type": "qemu", "version": 1},
                    "501": {"node": "pve", "type": "qemu", "version": 2},
                    "700": {"node": "pve", "type": "qemu", "version": 3},
                    "99100": {"node": "pve", "type": "qemu", "version": 4},
                    "500": {"node": "pve", "type": "lxc", "version": 5},
                },
            }
        ),
        encoding="utf-8",
    )
    (root / ".rrd").write_text(
        "\n".join(
            [
                "pve2.3-vm/110:0:haos:stopped:0:100:4:U:4294967296:U:34359738368:8589934592:U:U:U:U",
                "pve2.3-vm/501:600:plex-vm:running:0:100:2:0.1:2147483648:1073741824:34359738368:8589934592:1:2:3:4",
                f"pve2.3-vm/700:{'600' if vm700_status == 'running' else '0'}:TrueNAS:{vm700_status}:0:100:4:{'0.1' if vm700_status == 'running' else 'U'}:4294967296:{'2147483648' if vm700_status == 'running' else 'U'}:34359738368:8589934592:1:2:3:4",
                "pve2.3-vm/99100:0:ha-prod:stopped:0:100:4:U:4294967296:U:34359738368:8589934592:U:U:U:U",
                "pve2.3-vm/500:600:recorder:running:0:100:2:0.1:2147483648:1073741824:34359738368:8589934592:1:2:3:4",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _write_usb_device(
    root: Path,
    name: str,
    *,
    vendor: str,
    product_id: str,
    manufacturer: str | None = None,
    product: str | None = None,
    serial: str | None = None,
    busnum: int = 1,
    devnum: int = 1,
) -> None:
    device = root / name
    device.mkdir(parents=True, exist_ok=True)
    (device / "idVendor").write_text(vendor + "\n")
    (device / "idProduct").write_text(product_id + "\n")
    (device / "busnum").write_text(str(busnum) + "\n")
    (device / "devnum").write_text(str(devnum) + "\n")
    if manufacturer is not None:
        (device / "manufacturer").write_text(manufacturer + "\n")
    if product is not None:
        (device / "product").write_text(product + "\n")
    if serial is not None:
        (device / "serial").write_text(serial + "\n")


def _write_usb_inventory(root: Path) -> Path:
    usb_root = root / "usb"
    _write_usb_device(
        usb_root,
        "1-3",
        vendor="1a86",
        product_id="7523",
        product="USB Serial",
        devnum=2,
    )
    _write_usb_device(
        usb_root,
        "1-4",
        vendor="0764",
        product_id="0601",
        manufacturer="CPS",
        product="PR3000ELCDSL",
        serial="PTJGW2000085",
        devnum=3,
    )
    _write_usb_device(
        usb_root,
        "1-10",
        vendor="8087",
        product_id="0026",
        devnum=4,
    )
    return usb_root


def _manager(tmp_path: Path, runner: FakeRunner) -> TopologyManager:
    return TopologyManager(
        runner=runner,
        dri_to_pci={},
        file_passthrough_reader=None,
        config_reader=config_reader,
        pve_root=tmp_path,
        usb_sys_root=tmp_path / "usb",
        node_name="pve",
        now_epoch=lambda: 110.0,
    )


def test_full_scan_builds_vm700_storage_and_vm501_gpu_ownership_without_guest_list_commands(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    runner = FakeRunner()
    manager = _manager(tmp_path, runner)

    snapshot = manager.full_scan()

    assert snapshot.vms["700"].name == "TrueNAS"
    assert snapshot.pci["0000:00:17.0"].owner_id == "700"
    assert snapshot.pci["0000:00:17.0"].device.pci_class.startswith("01")
    assert snapshot.pci["0000:00:02.0"].owner_id == "501"
    sources = manager.vm_storage_sources()
    assert len(sources) == 1
    assert sources[0].guest_id == "700"
    assert sources[0].device_path == "/dev/sdb"
    assert not any(call and call[0] in {"pvesh", "pct"} for call in runner.calls)
    assert not any(call[:2] in {("qm", "list"), ("qm", "config"), ("pct", "config")} for call in runner.calls)


def test_full_scan_discovers_vm700_storage_with_functionless_hostpci(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    runner = FakeRunner()

    def read_slot_only_config(kind: str, guest_id: str) -> str:
        config = config_reader(kind, guest_id)
        if kind == "vm" and guest_id == "700":
            return config.replace("hostpci0: 0000:00:17.0", "hostpci0: 0000:00:17")
        return config

    manager = TopologyManager(
        runner=runner,
        dri_to_pci={},
        file_passthrough_reader=None,
        config_reader=read_slot_only_config,
        pve_root=tmp_path,
        usb_sys_root=tmp_path / "usb",
        node_name="pve",
        now_epoch=lambda: 110.0,
    )

    snapshot = manager.full_scan()

    assert snapshot.pci["0000:00:17.0"].owner_id == "700"
    assert snapshot.pci["0000:00:17.0"].device.pci_class == "0106"
    assert [source.device_path for source in manager.vm_storage_sources()] == ["/dev/sdb"]
    assert any(call[:4] == ("qm", "guest", "exec", "700") for call in runner.calls)


def test_multifunction_pci_inventory_keeps_every_function_and_single_hostpci_key(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    runner = FakeRunner()
    runner.native_inventory = {
        "schema": 1,
        "errors": [],
        "devices": [
            {
                "guest_id": "700", "config_key": "hostpci0",
                "pci_address": f"0000:00:17.{function}", "pci_class": "0x010601",
                "vendor_id": "0x8086", "device_id": "0x54d3",
            }
            for function in (0, 1)
        ],
    }
    manager = _manager(tmp_path, runner)
    snapshot = manager.full_scan()

    assert sorted(snapshot.pci) == ["0000:00:17.0", "0000:00:17.1"]
    assert [source.passthrough_hostpci for source in manager.vm_storage_sources()] == ["hostpci0"]


def test_native_failure_preserves_last_good_pci_assignment_and_reports_error(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    runner = FakeRunner()
    manager = _manager(tmp_path, runner)
    manager.full_scan()
    assert "0000:00:17.0" in manager.snapshot.pci

    runner.native_failure = True
    manager.full_scan()

    assert "0000:00:17.0" in manager.snapshot.pci
    assert "_global" in manager.pci_inventory_errors()
    assert manager.vm_storage_sources()[0].device_path == "/dev/sdb"


def test_unresolvable_mapping_does_not_publish_candidate_pci_devices(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    runner = FakeRunner()
    runner.native_inventory = {
        "schema": 1,
        "devices": [],
        "errors": [{"guest_id": "700", "config_key": "hostpci0",
                    "message": "PCI mapping is ambiguous"}],
    }
    manager = _manager(tmp_path, runner)
    snapshot = manager.full_scan()

    assert "0000:00:17.0" not in snapshot.pci
    assert manager.vm_storage_sources() == ()
    assert "700" in manager.pci_inventory_errors()


def test_targeted_rescan_uses_native_helper_only_after_guest_status_change(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="stopped")
    runner = FakeRunner()
    manager = _manager(tmp_path, runner)
    manager.full_scan()
    runner.calls.clear()

    manager.poll_guest_status()
    assert not any(call and call[0] == "perl" for call in runner.calls)

    _write_pve_cache(tmp_path, vm700_status="running")
    manager.poll_guest_status()
    assert any(call[0] == "perl" and call[-1] == "700" for call in runner.calls)


def test_native_usb_keeps_home_and_ruslan_unique_vid_pid_ownership(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    _write_usb_inventory(tmp_path)
    runner = FakeRunner()
    manager = _manager(tmp_path, runner)
    snapshot = manager.full_scan()

    for vmid in ("110", "99100"):
        record = snapshot.usb[f"usb_vm_{vmid}_usb0"]
        # Two configured VMs ask for the same USB VID/PID.
        # A unique physical device cannot be assigned to both.
        assert record.resolution == "ambiguous"
        assert record.device is None
    assert "1-3" in snapshot.host_usb
    assert "1-4" in snapshot.host_usb


def test_usb_single_vm_unique_physical_device_resolves(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    _write_usb_inventory(tmp_path)
    runner = FakeRunner()
    runner.native_inventory = {
        "schema": 1, "devices": [], "errors": [],
        "usb_devices": [
            {"guest_id": "110", "config_key": "usb0",
             "vendor_id": "1a86", "product_id": "7523"}
        ],
        "usb_errors": [],
    }
    manager = _manager(tmp_path, runner)
    snapshot = manager.full_scan()
    record = snapshot.usb["usb_vm_110_usb0"]
    assert record.resolution == "resolved"
    assert record.device.sysfs_name == "1-3"
    assert "1-3" not in snapshot.host_usb
    assert "1-4" in snapshot.host_usb


def test_duplicate_usb_vid_pid_never_assigns_first_or_hides_second(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    _write_usb_inventory(tmp_path)
    _write_usb_device(tmp_path / "usb", "1-5", vendor="1a86", product_id="7523")
    runner = FakeRunner()
    runner.native_inventory = {
        "schema": 1, "devices": [], "errors": [],
        "usb_devices": [
            {"guest_id": "110", "config_key": "usb0",
             "vendor_id": "1a86", "product_id": "7523"}
        ],
        "usb_errors": [],
    }
    manager = _manager(tmp_path, runner)
    snapshot = manager.full_scan()
    record = snapshot.usb["usb_vm_110_usb0"]
    assert record.device is None
    assert record.resolution == "ambiguous"
    assert "1-3" in snapshot.host_usb and "1-5" in snapshot.host_usb


def test_usb_explicit_port_resolves_before_vid_pid_and_targeted_rescan(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    _write_usb_inventory(tmp_path)
    _write_usb_device(tmp_path / "usb", "1-5", vendor="1a86", product_id="7523")
    runner = FakeRunner()
    runner.native_inventory = {
        "schema": 1, "devices": [], "errors": [],
        "usb_devices": [
            {"guest_id": "110", "config_key": "usb0", "physical_port": "1-3"},
            {"guest_id": "99100", "config_key": "usb0",
             "vendor_id": "1a86", "product_id": "7523"},
        ],
        "usb_errors": [],
    }
    manager = _manager(tmp_path, runner)
    snapshot = manager.full_scan()
    assert snapshot.usb["usb_vm_110_usb0"].device.sysfs_name == "1-3"
    assert snapshot.usb["usb_vm_99100_usb0"].device.sysfs_name == "1-5"
    assert "1-3" not in snapshot.host_usb and "1-5" not in snapshot.host_usb


def test_usb_native_mapping_failure_keeps_previous_identity_and_diagnostic(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    _write_usb_inventory(tmp_path)
    runner = FakeRunner()
    runner.native_inventory = {
        "schema": 1, "devices": [], "errors": [],
        "usb_devices": [
            {"guest_id": "110", "config_key": "usb0",
             "vendor_id": "1a86", "product_id": "7523"}
        ],
        "usb_errors": [],
    }
    manager = _manager(tmp_path, runner)
    manager.full_scan()
    assert manager.snapshot.usb["usb_vm_110_usb0"].device is not None

    runner.native_inventory = {
        "schema": 1, "devices": [], "errors": [],
        "usb_devices": [],
        "usb_errors": [
            {"guest_id": "110", "config_key": "usb0",
             "message": "USB mapping not found"}
        ],
    }
    snapshot = manager.full_scan()
    assert snapshot.usb["usb_vm_110_usb0"].device is not None
    assert "110" in manager.usb_inventory_errors()


def test_unchanged_status_poll_uses_only_pve_cache_and_no_guest_list_subprocesses(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    runner = FakeRunner()
    manager = _manager(tmp_path, runner)
    manager.full_scan()
    runner.calls.clear()

    status = manager.poll_guest_status()

    assert status.vms["700"].status == "running"
    assert runner.calls == []


def test_guest_status_transition_to_running_uses_rrd_then_targeted_rescan(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="stopped")
    runner = FakeRunner()
    manager = _manager(tmp_path, runner)
    manager.full_scan()
    runner.calls.clear()

    _write_pve_cache(tmp_path, vm700_status="running")
    status = manager.poll_guest_status()

    assert status.vms["700"].status == "running"
    assert ("vm", "700", "stopped", "running") in status.changed
    assert manager.vm_storage_sources()[0].device_path == "/dev/sdb"
    assert not any(call and call[0] in {"pvesh", "pct"} for call in runner.calls)
    assert not any(call[:2] in {("qm", "list"), ("qm", "config"), ("pct", "config")} for call in runner.calls)



def test_full_scan_recovers_passthrough_storage_after_qga_returns(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")

    class RecoveryRunner(FakeRunner):
        def __init__(self):
            super().__init__()
            self.vm700_qga_available = False

        def __call__(self, argv, *, timeout=20.0, check=True):
            argv = tuple(argv)
            if argv == ("qm", "agent", "700", "ping"):
                self.calls.append(argv)
                if not self.vm700_qga_available:
                    raise RuntimeError("guest-ping timeout")
                return ""
            return super().__call__(argv, timeout=timeout, check=check)

    runner = RecoveryRunner()
    manager = _manager(tmp_path, runner)

    snapshot = manager.full_scan()

    assert snapshot.qga["700"] == "unavailable"
    assert manager.vm_storage_sources() == ()

    runner.calls.clear()
    runner.vm700_qga_available = True

    snapshot = manager.full_scan()

    assert snapshot.qga["700"] == "available"
    sources = manager.vm_storage_sources()
    assert len(sources) == 1
    assert sources[0].device_path == "/dev/sdb"
    assert sources[0].serial == "S2PWNX0H603177N"
    assert ("qm", "agent", "700", "ping") in runner.calls
    assert any(
        call[:4] == ("qm", "guest", "exec", "700")
        for call in runner.calls
    )


def test_usb_topology_keeps_duplicate_vm_assignments_and_host_devices(tmp_path: Path):
    _write_pve_cache(tmp_path, vm700_status="running")
    _write_usb_inventory(tmp_path)
    runner = FakeRunner()
    manager = _manager(tmp_path, runner)

    snapshot = manager.full_scan()

    assert sorted(snapshot.usb) == ["usb_vm_110_usb0", "usb_vm_99100_usb0"]
    assert snapshot.usb["usb_vm_110_usb0"].device is None
    assert snapshot.usb["usb_vm_99100_usb0"].device is None
    assert snapshot.usb["usb_vm_110_usb0"].resolution == "ambiguous"
    assert snapshot.usb["usb_vm_99100_usb0"].resolution == "ambiguous"

    assert sorted(device.usb_id for device in snapshot.host_usb.values()) == [
        "0764:0601",
        "1a86:7523",
        "8087:0026",
    ]
    assert {
        device.usb_id: device.display_name
        for device in snapshot.host_usb.values()
    } == {
        "0764:0601": "Cyber Power System, Inc. PR3000ELCDSL",
        "1a86:7523": "QinHeng Electronics CH340 serial converter",
        "8087:0026": "Intel Corp. AX201 Bluetooth",
    }

    guests = manager.guest_payload()
    assert guests["vms"]["110"]["passthrough_count"] == 1
    assert guests["vms"]["99100"]["passthrough_count"] == 1


def test_files_first_topology_does_not_start_perl_and_falls_back_when_needed(tmp_path):
    _write_pve_cache(tmp_path, vm700_status="running")
    _write_usb_inventory(tmp_path)
    pci = tmp_path / "pci"
    for addr, pci_class, device in (("0000:00:02.0", "0x030000", "0x46d1"),
                                    ("0000:00:17.0", "0x010601", "0x54d3")):
        root = pci / addr
        root.mkdir(parents=True)
        for key, value in (("vendor", "0x8086"), ("device", device), ("class", pci_class)):
            (root / key).write_text(value + "\n")
    runner = FakeRunner()
    manager = TopologyManager(runner=runner, dri_to_pci={}, config_reader=config_reader,
        pve_root=tmp_path, pci_sys_root=pci, usb_sys_root=tmp_path / "usb",
        node_name="pve", now_epoch=lambda: 110.0)
    initial = manager.full_scan()
    assert initial.pci["0000:00:17.0"].owner_id == "700"
    assert initial.pci["0000:00:02.0"].owner_id == "501"
    assert initial.usb["usb_vm_110_usb0"].resolution == "ambiguous"
    assert not any(call[0] == "perl" for call in runner.calls)
    (pci / "0000:00:17.0" / "vendor").unlink()
    runner.calls.clear()
    fallback = manager.full_scan()
    assert fallback.pci == initial.pci
    assert fallback.usb == initial.usb
    assert len([call for call in runner.calls if call[0] == "perl"]) == 1
