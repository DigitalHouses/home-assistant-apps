from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FanSnapshot:
    fan_id: str
    chip: str
    chip_display_name: str
    source_device: str
    fan_name: str
    fan_index: int
    label: str
    display_name: str
    rpm: int | None
    available: bool
    input_path: str


def _sanitize(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return re.sub(r"_+", "_", value)


def _chip_display(chip: str) -> str:
    if re.fullmatch(r"nct[0-9]+", chip):
        return chip.upper()
    if chip == "nouveau":
        return "Nouveau GPU"
    return chip



def parse_ipmi_fan_sdr(output: str) -> tuple[FanSnapshot, ...]:
    """Read only live BMC tachometers, never absent or non-reading headers."""
    fans: list[FanSnapshot] = []
    seen: set[str] = set()
    for line in output.splitlines():
        fields = [part.strip() for part in line.split("|")]
        # Alarm states still carry valid tachometer readings. A stalled fan
        # must remain visible instead of disappearing when BMC reports CR/NR.
        if len(fields) != 5 or fields[2].lower() not in {"ok", "nc", "cr", "nr"}:
            continue
        label = fields[0]
        reading = re.fullmatch(r"([0-9]+)\s+RPM", fields[4], re.IGNORECASE)
        if not label or reading is None:
            continue
        fan_name = _sanitize(label)
        if not fan_name or fan_name in seen:
            continue
        seen.add(fan_name)
        index = re.search(r"[0-9]+", label)
        rpm = int(reading.group(1))
        fans.append(
            FanSnapshot(
                fan_id=_sanitize(f"ipmi_ipmi0_{fan_name}"),
                chip="ipmi",
                chip_display_name="BMC IPMI",
                source_device="ipmi0",
                fan_name=fan_name,
                fan_index=int(index.group(0)) if index else len(fans) + 1,
                label=label,
                display_name=f"{label} RPM - BMC IPMI",
                rpm=rpm,
                available=True,
                input_path=f"ipmi:sdr:{label}",
            )
        )
    return tuple(fans)


def collect_ipmi_fans(ipmi_device: Path = Path("/dev/ipmi0")) -> tuple[FanSnapshot, ...]:
    """Local, read-only IPMI fallback for boards without hwmon fan inputs.

    Explicitly use the local OpenIPMI interface: no BMC network credentials
    and no OEM fan-control (raw IPMI) commands.
    """
    if not ipmi_device.exists():
        return ()
    try:
        result = subprocess.run(
            ["ipmitool", "-I", "open", "sdr", "type", "Fan"],
            check=True,
            capture_output=True,
            text=True,
            timeout=6,
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    return parse_ipmi_fan_sdr(result.stdout)


GPU_HWMON_CHIPS = {"i915", "xe", "amdgpu", "radeon", "nouveau", "nvidia"}


def select_fan_sources(
    hwmon: tuple[FanSnapshot, ...],
    ipmi: tuple[FanSnapshot, ...],
) -> tuple[FanSnapshot, ...]:
    """Prefer working board hwmon, then BMC, while retaining separate GPU fans.

    Never concatenate board hwmon and BMC tachometers: they may describe
    the same physical headers and no generic reliable mapping exists.
    """
    if any(f.chip not in GPU_HWMON_CHIPS and (f.rpm or 0) > 0 for f in hwmon):
        return hwmon
    if any((f.rpm or 0) > 0 for f in ipmi):
        return tuple(f for f in hwmon if f.chip in GPU_HWMON_CHIPS) + ipmi
    return hwmon


def _with_k15_fallback(
    hwmon_root: Path, fans: tuple[FanSnapshot, ...]
) -> tuple[FanSnapshot, ...]:
    """Use K15 EC only if neither hwmon nor IPMI has a board fan channel."""
    if hwmon_root != Path("/sys/class/hwmon"):
        return fans
    if any(fan.chip not in GPU_HWMON_CHIPS for fan in fans):
        return fans
    # Lazy import avoids a circular dependency on FanSnapshot.
    from ..fan_hardware_gmktec_k15 import collect_k15_ec_fans

    ec_fans = collect_k15_ec_fans()
    return fans + ec_fans if ec_fans else fans


def collect_fans(
    hwmon_root: Path = Path("/sys/class/hwmon"),
    *,
    ipmi_reader: Callable[[], tuple[FanSnapshot, ...]] = collect_ipmi_fans,
) -> tuple[FanSnapshot, ...]:
    if not hwmon_root.exists():
        baseline = ipmi_reader() if hwmon_root == Path("/sys/class/hwmon") else ()
        return _with_k15_fallback(hwmon_root, baseline)
    result: list[FanSnapshot] = []
    for hwmon in sorted(hwmon_root.glob("hwmon*")):
        if not hwmon.is_dir():
            continue
        try:
            chip = (hwmon / "name").read_text(encoding="utf-8").strip() or "hwmon"
        except OSError:
            chip = "hwmon"
        chip_display = _chip_display(chip)
        try:
            real = hwmon.resolve()
        except OSError:
            real = hwmon
        source_device = real.name or chip
        device_link = hwmon / "device"
        if device_link.exists():
            try:
                source_device = device_link.resolve().name or source_device
            except OSError:
                pass

        for input_path in sorted(hwmon.glob("fan*_input")):
            match = re.fullmatch(r"fan(?P<index>[0-9]+)_input", input_path.name)
            if not match:
                continue
            index = int(match.group("index"))
            fan_name = f"fan{index}"
            try:
                raw_label = (hwmon / f"{fan_name}_label").read_text(encoding="utf-8").strip()
            except OSError:
                raw_label = ""
            label = raw_label if raw_label and raw_label != fan_name else f"Fan {index}"
            if chip in GPU_HWMON_CHIPS and not raw_label:
                label = f"GPU Fan {index}"
            display_name = f"{label} RPM - {chip_display}"
            try:
                raw = input_path.read_text(encoding="utf-8").strip()
                rpm = int(raw) if re.fullmatch(r"[0-9]+", raw) else None
            except (OSError, ValueError):
                rpm = None
            fan_id = _sanitize(f"{chip}_{source_device}_{fan_name}")
            result.append(
                FanSnapshot(
                    fan_id=fan_id,
                    chip=chip,
                    chip_display_name=chip_display,
                    source_device=source_device,
                    fan_name=fan_name,
                    fan_index=index,
                    label=label,
                    display_name=display_name,
                    rpm=rpm,
                    available=rpm is not None,
                    input_path=str(input_path),
                )
            )
    # Valid motherboard hwmon tachometers take precedence. A GPU fan or
    # zero-only unused hwmon headers must not hide BMC chassis fans. Do not
    # merge motherboard hwmon and IPMI channels without proven correlation.
    if hwmon_root == Path("/sys/class/hwmon") and not any(
        fan.chip not in GPU_HWMON_CHIPS and (fan.rpm or 0) > 0
        for fan in result
    ):
        selected = select_fan_sources(tuple(result), ipmi_reader())
        return _with_k15_fallback(hwmon_root, selected)
    return _with_k15_fallback(hwmon_root, tuple(result))
