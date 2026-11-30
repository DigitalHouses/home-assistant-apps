"""Read-only common PVE 8/9 passthrough subset.

Emit the existing schema-1 helper contract. Unsupported or inconsistent
input raises, causing the caller to use the authoritative Perl helper.
This is not a general QemuServer configuration parser.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Mapping

_BDF = re.compile(r"(?:[0-9a-f]{4}:)?[0-9a-f]{2}:[0-9a-f]{2}(?:\.[0-7])?")
_FULL_BDF = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
_ID = re.compile(r"[0-9a-f]{4}:[0-9a-f]{4}")
_USB_ID = re.compile(r"(?:0x)?([0-9a-fA-F]{4}):(?:0x)?([0-9a-fA-F]{4})")
_USB_PORT = re.compile(r"[0-9]+-[0-9]+(?:\.[0-9]+)*")
_MAP_ID = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*")
_PCI_BOOL = {"rombar", "pcie", "x-vga", "legacy-igd"}
_BOOL = {"0", "1"}


def _require(condition, detail):
    if not condition:
        raise ValueError(detail)


def _properties(raw: str, default: str | None = None) -> dict[str, str]:
    # Deliberately decline escape/quote syntax and unknown options.
    _require(not any(c in raw for c in ('\\', '"', "'")), "escaped property syntax")
    result = {}
    for index, part in enumerate(raw.split(",")):
        key, sep, value = part.partition("=")
        if not sep and index == 0 and default:
            key, value = default, part
        else:
            _require(bool(sep), "invalid property syntax")
        _require(bool(key and value) and key == key.strip() and value == value.strip()
                 and key not in result, "invalid or duplicate property")
        result[key] = value
    return result


def _current_config(raw: str) -> dict[str, str]:
    result = {}
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.fullmatch(r"\[[^\[\]]+\]", line):
            break  # snapshots, PENDING and special sections are not active config
        match = re.fullmatch(r"([A-Za-z0-9_-]+):\s*(.*)", line)
        _require(match is not None, "unsupported VM configuration syntax")
        key, value = match.groups()
        if not re.fullmatch(r"(hostpci|usb)[0-9]+", key):
            continue
        _require(key not in result and bool(value), "duplicate or empty passthrough option")
        result[key] = value
    return result


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _optional(path: Path) -> str | None:
    try:
        return _read(path)
    except FileNotFoundError:
        return None


def _mapping(path: Path, name: str, node: str, kind: str):
    _require(_MAP_ID.fullmatch(name), "unsupported mapping ID")
    sections = {}
    current = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            ident = line.strip()
            _require(_MAP_ID.fullmatch(ident) and ident not in sections, "invalid mapping section")
            current = {"map": []}
            sections[ident] = current
            continue
        _require(current is not None, "mapping option outside section")
        key, _, value = line.strip().partition(" ")
        value = value.strip()
        if key == "map":
            entry = _properties(value)
            allowed = {"node", "id", "path", "description"}
            if kind == "pci":
                allowed |= {"subsystem-id", "iommugroup"}
            _require(set(entry) <= allowed and {"node", "id"} <= entry.keys()
                     and _ID.fullmatch(entry["id"]), "unsupported mapping entry")
            current["map"].append(entry)
        elif key == "description":
            continue
        elif kind == "pci" and key in {"mdev", "live-migration-capable"}:
            _require(value in _BOOL and key not in current, "invalid mapping flag")
            current[key] = value
        else:
            raise ValueError("unsupported mapping option")
    _require(name in sections, "mapping not found")
    section = sections[name]
    entries = [m for m in section["map"] if m["node"] == node]
    _require(len(entries) == 1, "no unique local mapping")
    return entries[0], section


def _pci_selector(value: str) -> str:
    _require(_BDF.fullmatch(value), "unsupported PCI address")
    return value if value.count(":") == 2 else "0000:" + value


def _pci_metadata(path: Path) -> dict[str, str]:
    values = {key: _read(path / filename) for key, filename in
              (("vendor_id", "vendor"), ("device_id", "device"), ("pci_class", "class"))}
    _require(all(re.fullmatch(r"0x[0-9a-f]{4}", values[k]) for k in ("vendor_id", "device_id"))
             and re.fullmatch(r"0x[0-9a-f]{6}", values["pci_class"]), "invalid PCI sysfs metadata")
    return values


def _pci_mapping_paths(entry, section, root: Path) -> str:
    paths = entry.get("path", "").split(";")
    # Mediated devices and exotic multi-device mappings remain authoritative
    # helper cases. Simple single-path mappings validate all hardware facts.
    _require(len(paths) == 1 and section.get("mdev", "0") == "0", "complex PCI mapping")
    selector = _pci_selector(paths[0])
    _require(selector == paths[0], "mapping requires full PCI domain")
    directory = root / (selector if "." in selector else selector + ".0")
    metadata = _pci_metadata(directory)
    _require(_read(directory / "irq").isdigit(), "invalid PCI IRQ")
    expected_id = metadata["vendor_id"][2:] + ":" + metadata["device_id"][2:]
    _require(expected_id == entry["id"], "PCI mapping ID mismatch")
    subvendor = _optional(directory / "subsystem_vendor")
    subdevice = _optional(directory / "subsystem_device")
    subsystem = subvendor[2:] + ":" + subdevice[2:] if subvendor and subdevice else None
    _require(subsystem == entry.get("subsystem-id"), "PCI subsystem mismatch")
    group = directory / "iommu_group"
    actual_group = group.resolve(strict=True).name if group.exists() else None
    _require(actual_group == entry.get("iommugroup"), "PCI IOMMU group mismatch")
    _require(not (directory / "mdev_supported_types").is_dir()
             and not (directory / "nvidia").is_dir(), "mediated PCI mapping")
    return paths[0]


def _pci_records(value, *, vmid, key, pve_root, pci_root, node):
    props = _properties(value, "host")
    # Known boolean options do not affect physical identity. All other
    # options (including mdev and overrides) use the native helper.
    _require(set(props) <= {"host", "mapping"} | _PCI_BOOL
             and all(props[k] in _BOOL for k in props.keys() & _PCI_BOOL)
             and ("host" in props) != ("mapping" in props), "unsupported PCI options")
    selector = props.get("host")
    if selector is None:
        entry, section = _mapping(pve_root / "mapping/pci.cfg", props["mapping"], node, "pci")
        selector = _pci_mapping_paths(entry, section, pci_root)
    records = []
    for raw in selector.split(";"):
        address = _pci_selector(raw)
        if "." in address:
            matches = [pci_root / address]
        else:
            matches = sorted(p for p in pci_root.iterdir()
                             if _FULL_BDF.fullmatch(p.name) and p.name.startswith(address + "."))
        _require(bool(matches), "PCI device not present")
        for path in matches:
            records.append({"guest_id": vmid, "config_key": key, "pci_address": path.name,
                            **_pci_metadata(path)})
    return records


def _usb_id(path: Path) -> str | None:
    vendor, product = _optional(path / "idVendor"), _optional(path / "idProduct")
    return vendor + ":" + product if vendor and product else None


def _usb_record(value, *, vmid, key, pve_root, usb_root, node):
    props = _properties(value, "host")
    _require(set(props) <= {"host", "mapping", "usb3"} and props.get("usb3", "0") in _BOOL
             and ("host" in props) != ("mapping" in props), "unsupported USB options")
    selector = props.get("host")
    if selector is None:
        entry, _ = _mapping(pve_root / "mapping/usb.cfg", props["mapping"], node, "usb")
        selector = entry.get("path") or entry["id"]
        if "path" in entry:
            _require(_USB_PORT.fullmatch(selector) and _usb_id(usb_root / selector) == entry["id"],
                     "USB mapping port/ID mismatch")
        else:
            _require(any(_usb_id(p) == entry["id"] for p in usb_root.iterdir()
                         if _USB_PORT.fullmatch(p.name)), "USB mapped device not present")
    if selector.casefold() == "spice":
        return None
    result = {"guest_id": vmid, "config_key": key}
    if _USB_PORT.fullmatch(selector):
        return {**result, "physical_port": selector}
    match = _USB_ID.fullmatch(selector)
    _require(match is not None, "unsupported USB selector")
    vendor, product = match.groups()
    return {**result, "vendor_id": vendor.lower(), "product_id": product.lower()}


def read_file_passthrough_inventory(configs: Mapping[str, str], *, pve_root: Path,
                                   pci_root: Path, usb_root: Path, node: str) -> str:
    """Produce a complete snapshot or explicitly decline to the native reader."""
    pci, usb = [], []
    for vmid, config in sorted(configs.items()):
        _require(vmid.isdecimal() and isinstance(config, str) and bool(config.strip()),
                 "missing VM config")
        for key, value in sorted(_current_config(config).items()):
            if key.startswith("hostpci"):
                pci.extend(_pci_records(value, vmid=vmid, key=key, pve_root=pve_root,
                                        pci_root=pci_root, node=node))
            else:
                record = _usb_record(value, vmid=vmid, key=key, pve_root=pve_root,
                                     usb_root=usb_root, node=node)
                if record is not None:
                    usb.append(record)
    _require(len({d["pci_address"] for d in pci}) == len(pci), "conflicting PCI assignments")
    return json.dumps({"schema": 1, "devices": pci, "errors": [],
                       "usb_devices": usb, "usb_errors": []})
