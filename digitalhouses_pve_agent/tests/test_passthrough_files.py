import json
from pathlib import Path

import pytest

from app.passthrough_files import read_file_passthrough_inventory
from app.pci_native import parse_native_pci_inventory, parse_native_usb_inventory


@pytest.fixture
def sources(tmp_path):
    pci = tmp_path / "pci"
    usb = tmp_path / "usb"
    pci.mkdir()
    usb.mkdir()
    (tmp_path / "mapping").mkdir()
    return dict(pve_root=tmp_path, pci_root=pci, usb_root=usb, node="pve")


def _device(root, name, **fields):
    directory = root / name
    directory.mkdir(parents=True)
    for key, value in fields.items():
        (directory / key).write_text(value + "\n")
    return directory


def _pci(root, name, pci_class="0x030000"):
    return _device(root, name, vendor="0x8086", device="0x46d1", **{
        "class": pci_class, "irq": "23", "subsystem_vendor": "0x8086",
        "subsystem_device": "0x1234"})


def test_direct_pci_slot_and_usb_match_schema_and_ignore_snapshots(sources):
    _pci(sources["pci_root"], "0000:00:02.0")
    _pci(sources["pci_root"], "0000:00:02.1", "0x040300")
    raw = read_file_passthrough_inventory({
        "100": "name: ha\nhostpci0: 00:02,pcie=1\nusb0: host=0x1A86:0x7523,usb3=1\n"
               "usb1: 1-2.3\nusb2: spice\n[PENDING]\nhostpci0: 00:19\n"
               "[old]\nusb0: 3333:4444\n",
    }, **sources)
    pci, errors = parse_native_pci_inventory(raw, {"100"}, {})
    usb, usb_errors = parse_native_usb_inventory(raw, {"100"})
    assert not errors and not usb_errors
    assert set(pci) == {"0000:00:02.0", "0000:00:02.1"}
    assert pci["0000:00:02.1"][1].pci_class == "0403"
    assert [x.host for x in usb["100"]] == ["1a86:7523", "1-2.3"]


def test_simple_node_specific_mappings_validate_hardware(sources):
    device = _pci(sources["pci_root"], "0000:00:02.0")
    group = sources["pve_root"] / "groups" / "7"
    group.mkdir(parents=True)
    (device / "iommu_group").symlink_to(group, target_is_directory=True)
    _device(sources["usb_root"], "1-2.3", idVendor="1a86", idProduct="7523")
    pci = sources["pve_root"] / "mapping/pci.cfg"
    mapping = ("igpu\n\tmap node=other,id=1234:5678,path=0000:01:00.0\n"
               "\tmap node=pve,id=8086:46d1,path=0000:00:02.0,subsystem-id=8086:1234,iommugroup=7\n")
    pci.write_text(mapping)
    usb = sources["pve_root"] / "mapping/usb.cfg"
    usb.write_text("zigbee\n\tmap node=pve,id=1a86:7523,path=1-2.3\n")
    config = {"100": "hostpci0: mapping=igpu,pcie=1\nusb0: mapping=zigbee\n"}
    raw = json.loads(read_file_passthrough_inventory(config, **sources))
    assert raw["devices"][0]["pci_address"] == "0000:00:02.0"
    assert raw["usb_devices"][0]["physical_port"] == "1-2.3"
    for wrong in (mapping.replace("8086:46d1", "8086:9999"),
                  mapping.replace("8086:1234", "8086:9999"),
                  mapping.replace("iommugroup=7", "iommugroup=8"),
                  mapping + "\tmap node=pve,id=8086:46d1,path=0000:00:02.0\n"):
        pci.write_text(wrong)
        with pytest.raises(ValueError):
            read_file_passthrough_inventory(config, **sources)
    pci.write_text(mapping)
    usb.write_text("zigbee\n\tmap node=pve,id=1a86:9999,path=1-2.3\n")
    with pytest.raises(ValueError, match="USB mapping port/ID mismatch"):
        read_file_passthrough_inventory(config, **sources)


@pytest.mark.parametrize("raw", [
    "hostpci0: 00:02,mdev=nvidia-1",
    "hostpci0: host=00:02,mapping=igpu",
    "hostpci0: 00:02,pcie=garbage",
    "hostpci0: 00:02,future-option=1",
    "hostpci0: 00:02\nhostpci1: 00:02.0",
    "hostpci0: 00:02\nhostpci0: 00:02",
    "usb0: mapping=missing",
    "usb0: 1-2,usb3=1,usb3=0",
    "usb0: host=1-2,mapping=other",
    "usb0: unexpected",
    "hostpci0: 00:19",
])
def test_unknown_or_ambiguous_input_declines(sources, raw):
    _pci(sources["pci_root"], "0000:00:02.0")
    with pytest.raises((ValueError, OSError)):
        read_file_passthrough_inventory({"100": raw}, **sources)


def test_absent_direct_usb_is_still_configured(sources):
    raw = json.loads(read_file_passthrough_inventory({"100": "usb0: 1-5\n"}, **sources))
    assert raw["usb_devices"] == [{"guest_id": "100", "config_key": "usb0", "physical_port": "1-5"}]
