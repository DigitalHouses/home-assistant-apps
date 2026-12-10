from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Mapping

LSPCI_RE = re.compile(
    r"^(?P<pci>[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7])\s+"
    r"(?P<label>.+?)\s+\[(?P<class>[0-9a-fA-F]{4})\]:\s+"
    r"(?P<model>.+?)\s+\[(?P<vendor>[0-9a-fA-F]{4}):(?P<device>[0-9a-fA-F]{4})\]"
)
VALID_STATUSES = {"running", "paused", "stopped"}


@dataclass(frozen=True)
class GuestRecord:
    kind: str
    guest_id: str
    name: str
    status: str


@dataclass(frozen=True)
class PassthroughDevice:
    config_key: str
    pci_address: str
    pci_class: str
    class_name: str
    model: str
    vendor_id: str | None = None
    device_id: str | None = None


@dataclass(frozen=True)
class UsbDevice:
    sysfs_name: str
    usb_id: str
    vendor_id: str
    product_id: str
    manufacturer: str | None
    product: str | None
    serial: str | None
    busnum: int | None
    devnum: int | None
    physical_port: str
    database_vendor: str | None = None
    database_model: str | None = None
    display_name: str | None = None


@dataclass(frozen=True)
class UsbPassthroughConfig:
    config_key: str
    host: str
    usb_id: str | None
    physical_port: str | None


def normalize_pci(value: str) -> str:
    value = value.strip().lower()
    # Proxmox hostpci accepts a whole slot without a function suffix.
    # Resolve it through function 0 to match the function-qualified lspci catalog.
    if re.fullmatch(r"(?:[0-9a-f]{4}:)?[0-9a-f]{2}:[0-9a-f]{2}", value):
        value += ".0"
    if re.fullmatch(r"[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", value):
        return "0000:" + value
    if re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", value):
        return value
    raise ValueError(f"invalid PCI address: {value}")


def _normalize_status(value: str) -> str:
    value = value.strip().lower()
    return value if value in VALID_STATUSES else "unknown"


def parse_qm_list(text: str) -> dict[str, GuestRecord]:
    result: dict[str, GuestRecord] = {}
    for raw in text.splitlines():
        parts = raw.split()
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        guest_id = parts[0]
        name = parts[1] if len(parts) > 1 else f"VM {guest_id}"
        status = _normalize_status(parts[2] if len(parts) > 2 else "unknown")
        result[guest_id] = GuestRecord("vm", guest_id, name, status)
    return result


def parse_pct_list(text: str) -> dict[str, GuestRecord]:
    result: dict[str, GuestRecord] = {}
    for raw in text.splitlines():
        parts = raw.split()
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        guest_id = parts[0]
        status = _normalize_status(parts[1])
        # `pct list` columns are VMID Status Lock Name. Lock can be empty,
        # therefore the guest name is most reliably the final field.
        name = parts[-1] if len(parts) > 2 else f"LXC {guest_id}"
        result[guest_id] = GuestRecord("lxc", guest_id, name, status)
    return result


def parse_cluster_resources(
    text: str,
    *,
    node_name: str | None = None,
) -> tuple[dict[str, GuestRecord], dict[str, GuestRecord]]:
    """Parse one `/cluster/resources --type vm` response into VM and LXC maps."""
    payload = json.loads(text)
    if not isinstance(payload, list):
        raise ValueError("cluster resources JSON must be an array")

    vms: dict[str, GuestRecord] = {}
    lxcs: dict[str, GuestRecord] = {}
    for raw in payload:
        if not isinstance(raw, Mapping):
            continue
        raw_node = raw.get("node")
        if (
            node_name
            and isinstance(raw_node, str)
            and raw_node
            and raw_node.casefold() != node_name.casefold()
        ):
            continue
        raw_type = str(raw.get("type") or "").strip().lower()
        if raw_type not in {"qemu", "lxc"}:
            continue
        vmid = raw.get("vmid")
        if isinstance(vmid, bool) or not isinstance(vmid, (int, str)):
            continue
        guest_id = str(vmid).strip()
        if not guest_id.isdigit():
            continue
        kind = "vm" if raw_type == "qemu" else "lxc"
        default_name = f"VM {guest_id}" if kind == "vm" else f"LXC {guest_id}"
        name = str(raw.get("name") or default_name).strip() or default_name
        # Some Proxmox endpoints expose the QEMU run state separately. Prefer
        # it when present so a paused VM does not collapse into `running`.
        qmpstatus = raw.get("qmpstatus")
        status_value = qmpstatus if isinstance(qmpstatus, str) and qmpstatus else raw.get("status")
        status = _normalize_status(str(status_value or "unknown"))
        record = GuestRecord(kind, guest_id, name, status)
        if kind == "vm":
            vms[guest_id] = record
        else:
            lxcs[guest_id] = record
    return vms, lxcs


def parse_lspci_catalog(text: str) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for raw in text.splitlines():
        match = LSPCI_RE.match(raw.strip())
        if not match:
            continue
        pci = normalize_pci(match.group("pci"))
        result[pci] = {
            "pci_address": pci,
            "pci_class": match.group("class").lower(),
            "class_name": match.group("label").strip(),
            "model": match.group("model").strip(),
            "vendor_id": "0x" + match.group("vendor").lower(),
            "device_id": "0x" + match.group("device").lower(),
        }
    return result


def parse_udev_properties(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw in text.splitlines():
        if "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        key = key.strip()
        if key:
            result[key] = value.strip()
    return result


def usb_display_name(
    *,
    manufacturer: str | None,
    product: str | None,
    database_vendor: str | None,
    database_model: str | None,
    usb_id: str,
) -> str:
    generic_products = {
        "",
        "usb",
        "usb device",
        "usb serial",
        "unknown",
        usb_id.lower(),
        usb_id.split(":", 1)[1].lower(),
    }
    product_text = (product or "").strip()
    database_model_text = (database_model or "").strip()
    if product_text.casefold() in generic_products and database_model_text:
        model = database_model_text
    else:
        model = product_text or database_model_text

    vendor = (database_vendor or manufacturer or "").strip()
    if vendor and model:
        if model.casefold().startswith(vendor.casefold()):
            return model
        return f"{vendor} {model}"
    if model:
        return model
    if vendor:
        return vendor
    return usb_id
