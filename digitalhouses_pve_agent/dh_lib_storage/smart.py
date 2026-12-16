"""Conservative SMART facts, not a disk replacement policy."""
from __future__ import annotations
import hashlib
import json
import re
import math
from dataclasses import dataclass
from typing import Any

def integer(value):
    return value if type(value) is int and value >= 0 else None

def identity(data):
    # Path is never a persistent identity. Include model with serial; namespaces
    # are intentionally aggregated at controller level for NVMe health logs.
    protocol = str(data.get("device", {}).get("protocol", "")).upper()
    serial = data.get("serial_number")
    model = data.get("model_name") or data.get("scsi_model_name")
    wwn = data.get("wwn")
    if protocol == "NVME" and serial and model:
        key = [protocol, model, serial]
    elif wwn:
        key = [protocol, wwn]
    elif serial and model:
        key = [protocol, model, serial]
    else:
        return None
    return "disk:" + hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:32]

def stable_disk_id(*, wwn, serial, path, model, size_bytes):
    """Legacy MQTT identity calculation shared by PVE and PBS."""
    def normalize(value):
        return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_"))
    if wwn and wwn.strip():
        return "wwn_" + normalize(wwn)
    if serial and serial.strip():
        return "serial_" + normalize(serial)
    seed = f"{model or ''}|{size_bytes or ''}|{path}"
    return "fallback_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


# Match known decoded attribute names; do not interpret arbitrary vendor IDs.
ATA = {
    "UDMA_CRC_Error_Count": ("interface", "crc_errors"),
    "CRC_Error_Count": ("interface", "crc_errors"),
    "Reallocated_Sector_Ct": ("media", "reallocated"),
    "Current_Pending_Sector": ("media", "pending"),
    "Offline_Uncorrectable": ("media", "offline_uncorrectable"),
    "Reported_Uncorrect": ("media", "reported_uncorrectable"),
    "Uncorrectable_Error_Cnt": ("media", "reported_uncorrectable"),
    "Program_Fail_Cnt_Total": ("media", "program_failures"),
    "Program_Fail_Count_Chip": ("media", "program_failures"),
    "Erase_Fail_Count_Total": ("media", "erase_failures"),
    "Erase_Fail_Count_Chip": ("media", "erase_failures"),
    "Runtime_Bad_Block": ("media", "runtime_bad_blocks"),
    "Power_Cycle_Count": ("power", "power_cycles"),
    "Unexpected_Power_Loss_Ct": ("power", "unsafe_shutdowns"),
}
NVME = {
    "media_errors": ("media", "media_errors"),
    "unsafe_shutdowns": ("power", "unsafe_shutdowns"),
    "power_cycles": ("power", "power_cycles"),
    "num_err_log_entries": ("diagnostic", "error_log_entries"),
}

def parse_smart(data, *, device_path=None):
    protocol = str(data.get("device", {}).get("protocol", "")).upper()
    exit_status = integer(data.get("smartctl", {}).get("exit_status"))
    if exit_status is not None and exit_status & 7:
        return {"status": "unknown", "reason": "smart_read_incomplete", "exit_status": exit_status}
    table = data.get("ata_smart_attributes", {}).get("table") or []
    attrs = _ata_attributes(table)
    try:
        projection = _project_smart(data, device_path or data.get("device", {}).get("name") or "", attrs)
    except (TypeError, AttributeError, ValueError, KeyError, OverflowError):
        projection = None
    display = vars(projection) if projection is not None else None
    if protocol not in ("ATA", "NVME", "SCSI"):
        return {"status": "unknown", "reason": "unsupported_protocol", "projection": display}
    passed = data.get("smart_status", {}).get("passed")
    passed = passed if type(passed) is bool else None
    counters, sources = {}, {}
    wear = None
    wear_source = None
    nvme = data.get("nvme_smart_health_information_log") or {}
    def add(group, name, value, source):
        value = integer(value)
        if value is not None:
            key = group + "." + name
            # Ambiguous duplicate aliases cannot be treated as a reliable counter.
            if key not in sources:
                counters[key], sources[key] = value, source
            elif counters.get(key) != value:
                counters.pop(key, None)
    if protocol == "NVME":
        for source, (group, name) in NVME.items():
            add(group, name, nvme.get(source), "nvme:" + source)
        wear = integer(nvme.get("percentage_used"))
        wear_source = "nvme:percentage_used" if wear is not None else None
    elif protocol == "ATA":
        samsung_ssd = str(data.get("model_name", "")).strip().casefold().startswith("samsung ssd ")
        for attr in table:
            name = attr.get("name")
            raw = attr.get("raw", {}).get("value")
            if name == "POR_Recovery_Count" and attr.get("id") == 235 and samsung_ssd:
                add("power", "unsafe_shutdowns", raw, "ata:POR_Recovery_Count:235")
            elif name in ATA:
                add(*ATA[name], raw, "ata:" + name + ":" + str(attr.get("id")))
            if name in ("Percentage_Used", "Percent_Lifetime_Used") and integer(raw) is not None and raw <= 255:
                wear, wear_source = raw, "ata:" + name + ":raw"
            elif (name == "Wear_Leveling_Count" and attr.get("id") == 177
                  and str(data.get("model_name", "")).casefold() == "samsung ssd 850 evo 1tb"
                  and integer(attr.get("value")) is not None and attr["value"] <= 100):
                wear, wear_source = 100 - attr["value"], "ata:samsung_850_evo_1tb:177:normalized"
    if display is not None:
        display["unsafe_shutdowns"] = counters.get("power.unsafe_shutdowns")
    # Display fields retain legacy semantics; only verified wear provenance is diagnostic.
    if wear is None and projection is not None and projection.wear_event_source and projection.wear_event_source.startswith("ata_") and projection.wear_event_source not in ("ata_Percentage_Used", "ata_Percent_Lifetime_Used"):
        if projection.wear_used_percent is not None and 0 <= projection.wear_used_percent <= 100:
            wear, wear_source = projection.wear_used_percent, projection.wear_event_source
    return {"projection": display, "status": "ok" if passed is not None or counters or wear is not None or integer(nvme.get("critical_warning")) is not None else "unknown",
            "id": identity(data), "protocol": protocol, "passed": passed,
            "kind": "nvme" if protocol == "NVME" else
                    "hdd" if integer(data.get("rotation_rate")) and data["rotation_rate"] > 0 else
                    "ssd" if data.get("rotation_rate") == 0 else "unknown",
            "counters": counters, "counter_sources": sources, "wear_used_percent": wear,
            "wear_source": wear_source, "critical_warning": integer(nvme.get("critical_warning")),
            "exit_status": exit_status}


@dataclass(frozen=True)
class SmartSnapshot:
    device_path: str
    protocol: str | None
    disk_type: str
    model: str | None
    serial: str | None
    wwn: str | None
    firmware: str | None
    capacity_bytes: int | None
    smart_available: bool
    smart_passed: bool | None
    smartctl_exit_status: int | None
    temperature_c: float | None
    temperature_max_c: float | None
    power_on_hours: int | None
    power_cycles: int | None
    wear_used_percent: float | None
    life_remaining_percent: float | None
    available_spare_percent: float | None
    available_spare_threshold_percent: float | None
    data_written_tb: float | None
    critical_warning: int | None
    media_errors: int | None
    error_log_entries: int | None
    unsafe_shutdowns: int | None
    reallocated_sectors: int | None
    pending_sectors: int | None
    offline_uncorrectable: int | None
    uncorrectable_errors: int | None
    program_failures: int | None
    erase_failures: int | None
    runtime_bad_blocks: int | None
    crc_errors: int | None
    wear_event_source: str | None = None


def _num(value: Any) -> int | float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _ata_attributes(table) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for item in table:
        name = item.get("name")
        if isinstance(name, str):
            result[name] = item
    return result


def _raw(attrs: dict[str, dict], names: tuple[str, ...]) -> int | float | None:
    for name in names:
        item = attrs.get(name)
        if not item:
            continue
        value = item.get("raw", {}).get("value")
        if _num(value) is not None:
            return value
    return None


def _norm(attrs: dict[str, dict], names: tuple[str, ...]) -> int | float | None:
    for name in names:
        item = attrs.get(name)
        if not item:
            continue
        value = item.get("value")
        if _num(value) is not None:
            return value
    return None


def smart_wwn(data: dict) -> str | None:
    wwn = data.get("wwn")
    if isinstance(wwn, str) and wwn.strip():
        return wwn.strip()
    if isinstance(wwn, dict):
        naa = _num(wwn.get("naa")); oui = _num(wwn.get("oui")); ident = _num(wwn.get("id"))
        if all(isinstance(v, int) for v in (naa, oui, ident)):
            value = (naa << 60) | (oui << 36) | ident
            return f"naa.{value:016x}"
    for ns in data.get("nvme_namespaces", []) or []:
        eui = ns.get("eui64")
        if isinstance(eui, dict):
            oui = _num(eui.get("oui")); ext_id = _num(eui.get("ext_id"))
            if isinstance(oui, int) and isinstance(ext_id, int):
                value = (oui << 40) | ext_id
                return f"eui.{value:016x}"
    return None


def _disk_type(data: dict) -> str:
    protocol = str(data.get("device", {}).get("protocol") or "").upper()
    rotation = _num(data.get("rotation_rate"))
    if rotation and rotation > 0:
        return "HDD"
    if protocol == "NVME":
        return "NVMe"
    return "SSD" if rotation == 0 else "UNKNOWN"


def _project_smart(data: dict, device_path: str, attrs: dict) -> SmartSnapshot:
    nvme = data.get("nvme_smart_health_information_log", {}) or {}
    protocol = data.get("device", {}).get("protocol")
    smart_available = bool(data.get("smart_support", {}).get("available", data.get("smart_status", {}).get("passed") is not None))
    smart_passed = data.get("smart_status", {}).get("passed")
    if not isinstance(smart_passed, bool):
        smart_passed = None

    temp_candidates: list[float] = []
    for value in [data.get("temperature", {}).get("current"), nvme.get("temperature"), *(nvme.get("temperature_sensors") or [])]:
        if _num(value) is not None:
            temp_candidates.append(float(value))
    current_temp = None
    if _num(data.get("temperature", {}).get("current")) is not None:
        current_temp = float(data["temperature"]["current"])
    elif _num(nvme.get("temperature")) is not None:
        current_temp = float(nvme["temperature"])
    elif temp_candidates:
        current_temp = temp_candidates[0]

    life_remaining = _norm(attrs, (
        "Wear_Leveling_Count", "Percent_Lifetime_Remain", "Remaining_Lifetime_Perc",
        "SSD_Life_Left", "Media_Wearout_Indicator"
    ))
    ata_used = _raw(attrs, ("Percentage_Used", "Percent_Lifetime_Used"))
    wear = _num(nvme.get("percentage_used"))
    if wear is None:
        wear = ata_used
    if wear is None and life_remaining is not None:
        wear = 100 - float(life_remaining)

    # Keep existing telemetry untouched; only explicitly interpretable percentage
    # sources are eligible for change notifications. Normalized vendor wear
    # attributes (e.g. Wear_Leveling_Count) are not universally percentages.
    wear_event_source = None
    if _num(nvme.get("percentage_used")) is not None:
        wear_event_source = "nvme_percentage_used"
    elif ata_used is not None:
        for name in ("Percentage_Used", "Percent_Lifetime_Used"):
            if _raw(attrs, (name,)) is not None:
                wear_event_source = "ata_" + name
                break
    elif life_remaining is not None:
        for name in ("Wear_Leveling_Count", "Percent_Lifetime_Remain", "Remaining_Lifetime_Perc",
                     "SSD_Life_Left", "Media_Wearout_Indicator"):
            if _norm(attrs, (name,)) is not None:
                if name in ("Percent_Lifetime_Remain", "Remaining_Lifetime_Perc", "SSD_Life_Left"):
                    wear_event_source = "ata_" + name
                elif (
                    name == "Wear_Leveling_Count"
                    and str(protocol).upper() == "ATA"
                    and _disk_type(data) == "SSD"
                    and str(data.get("model_name", "")).strip().casefold() == "samsung ssd 850 evo 1tb"
                    and attrs[name].get("id") == 177
                    and 0 <= life_remaining <= 100
                ):
                    # Verified model: attribute 177 normalized value is remaining
                    # endurance; its raw value is NOT the percentage.
                    wear_event_source = "ata_samsung_850_evo_1tb_177"
                break

    if wear_event_source is not None and (wear is None or not 0 <= wear <= (255 if wear_event_source in ("nvme_percentage_used", "ata_Percentage_Used", "ata_Percent_Lifetime_Used") else 100)):
        wear_event_source = None

    nvme_units = _num(nvme.get("data_units_written"))
    ata_lbas = _raw(attrs, ("Total_LBAs_Written",))
    data_written_tb = None
    if nvme_units is not None:
        data_written_tb = round(float(nvme_units) * 512000 / 1_000_000_000_000, 2)
    elif ata_lbas is not None:
        block = _num(data.get("logical_block_size")) or 512
        data_written_tb = round(float(ata_lbas) * float(block) / 1_000_000_000_000, 2)

    power_on_hours = _num(data.get("power_on_time", {}).get("hours"))
    if power_on_hours is None:
        power_on_hours = _num(nvme.get("power_on_hours"))
    if power_on_hours is None:
        power_on_hours = _raw(attrs, ("Power_On_Hours",))

    power_cycles = _num(data.get("power_cycle_count"))
    if power_cycles is None:
        power_cycles = _num(nvme.get("power_cycles"))
    if power_cycles is None:
        power_cycles = _raw(attrs, ("Power_Cycle_Count",))

    def raw_int(names: tuple[str, ...]) -> int | None:
        value = _raw(attrs, names)
        return int(value) if value is not None else None

    ata_error_count = data.get("ata_smart_error_log", {}).get("summary", {}).get("count")

    return SmartSnapshot(
        device_path=device_path,
        protocol=str(protocol) if protocol is not None else None,
        disk_type=_disk_type(data),
        model=data.get("model_name") or data.get("scsi_model_name"),
        serial=data.get("serial_number"),
        wwn=smart_wwn(data),
        firmware=data.get("firmware_version"),
        capacity_bytes=int(data["user_capacity"]["bytes"]) if _num(data.get("user_capacity", {}).get("bytes")) is not None else None,
        smart_available=smart_available,
        smart_passed=smart_passed,
        smartctl_exit_status=int(data["smartctl"]["exit_status"]) if _num(data.get("smartctl", {}).get("exit_status")) is not None else None,
        temperature_c=current_temp,
        temperature_max_c=max(temp_candidates) if temp_candidates else None,
        power_on_hours=int(power_on_hours) if power_on_hours is not None else None,
        power_cycles=int(power_cycles) if power_cycles is not None else None,
        wear_used_percent=float(wear) if wear is not None else None,
        wear_event_source=wear_event_source,
        life_remaining_percent=float(life_remaining) if life_remaining is not None else None,
        available_spare_percent=float(nvme["available_spare"]) if _num(nvme.get("available_spare")) is not None else None,
        available_spare_threshold_percent=float(nvme["available_spare_threshold"]) if _num(nvme.get("available_spare_threshold")) is not None else None,
        data_written_tb=data_written_tb,
        critical_warning=int(nvme["critical_warning"]) if _num(nvme.get("critical_warning")) is not None else None,
        media_errors=int(nvme["media_errors"]) if _num(nvme.get("media_errors")) is not None else None,
        error_log_entries=int(nvme["num_err_log_entries"]) if _num(nvme.get("num_err_log_entries")) is not None else int(ata_error_count) if _num(ata_error_count) is not None else None,
        unsafe_shutdowns=None,
        reallocated_sectors=raw_int(("Reallocated_Sector_Ct",)),
        pending_sectors=raw_int(("Current_Pending_Sector",)),
        offline_uncorrectable=raw_int(("Offline_Uncorrectable",)),
        uncorrectable_errors=raw_int(("Uncorrectable_Error_Cnt", "Reported_Uncorrect")),
        program_failures=raw_int(("Program_Fail_Cnt_Total", "Program_Fail_Count_Chip")),
        erase_failures=raw_int(("Erase_Fail_Count_Total", "Erase_Fail_Count_Chip")),
        runtime_bad_blocks=raw_int(("Runtime_Bad_Block",)),
        crc_errors=raw_int(("CRC_Error_Count", "UDMA_CRC_Error_Count")),
    )

TEMPERATURE_LIMITS = {"hdd": (50, 60), "ssd": (70, 80), "nvme": (75, 85)}

# Common reason names retain the existing consumer display contract.
MEDIA_FIELDS = {
    "media_errors": "media_errors", "reallocated": "reallocated_sectors",
    "pending": "pending_sectors", "offline_uncorrectable": "offline_uncorrectable",
    "reported_uncorrectable": "uncorrectable_errors", "program_failures": "program_failures",
    "erase_failures": "erase_failures", "runtime_bad_blocks": "runtime_bad_blocks",
}

# Current sector defects are gauges, not lifetime error counters.
CURRENT_MEDIA = {"media.pending", "media.offline_uncorrectable"}
SESSION_ERRORS = {"interface.crc_errors"} | {
    "media."+key for key in MEDIA_FIELDS
} - CURRENT_MEDIA

def legacy_baseline(facts, checkpoints):
    """Migrate only the existing stable local identity and equivalent sources."""
    projection = facts.get("projection") or {}
    if not projection or not facts.get("id"):
        return {}
    ident = facts.get("disk_id") or stable_disk_id(wwn=projection.get("wwn"), serial=projection.get("serial"),
                           path=projection.get("device_path"), model=projection.get("model"), size_bytes=projection.get("capacity_bytes"))
    if not ident.startswith(("wwn_", "serial_")):
        return {}
    previous = checkpoints.get(ident) or {}
    out = {}
    # NVMe counter names are fixed by the specification; ATA aliases may
    # have changed, so do not infer their provenance from a legacy number.
    for key, field in (("media.media_errors", "media_errors"), ("power.unsafe_shutdowns", "unsafe_shutdowns")):
        source = (facts.get("counter_sources") or {}).get(key)
        value = previous.get(field)
        if source == "nvme:"+field and type(value) in (int, float) and math.isfinite(value) and value >= 0:
            out[key] = {"value": value, "source": source}
    value = previous.get("wear_used_percent")
    source = facts.get("wear_source")
    old_source = previous.get("wear_event_source")
    equivalents = {"nvme:percentage_used": "nvme_percentage_used",
                   "ata:Percentage_Used:raw": "ata_Percentage_Used",
                   "ata:Percent_Lifetime_Used:raw": "ata_Percent_Lifetime_Used",
                   "ata:samsung_850_evo_1tb:177:normalized": "ata_samsung_850_evo_1tb_177"}
    if source and old_source and old_source == equivalents.get(source, source) and old_source == projection.get("wear_event_source") and type(value) in (int, float) and math.isfinite(value) and 0 <= value <= (255 if source == "nvme:percentage_used" else 100):
        out["wear.used_percent"] = {"value": value, "source": source}
    return out


def smart_conditions(facts, deltas):
    """One classification of fresh normalized counters for events and Health."""
    if facts.get("status") != "ok":
        return {}
    conditions = {}
    if facts.get("passed") is False:
        conditions["smart_failed"] = "critical"
    if facts.get("critical_warning"):
        conditions["nvme_critical_warning"] = "critical"
    wear = facts.get("wear_used_percent")
    if wear is not None and wear >= 70:
        conditions["wearout"] = "critical" if wear >= 90 else "warning"
    for code, field in MEDIA_FIELDS.items():
        key = "media."+code
        value = (facts.get("counters") or {}).get(key)
        if key in CURRENT_MEDIA and value is not None and value > 0:
            growing = deltas.get(key, {}).get("status") == "increase"
            conditions[field + ("_growth" if growing else "")] = "critical" if growing else "warning"
    warnings = facts.get("counter_warnings")
    growing_keys = ({row["counter"] for row in warnings} if warnings is not None
                    else {key for key, row in deltas.items()
                          if key in SESSION_ERRORS and row.get("status") == "increase"})
    for key in growing_keys:
        if key == "interface.crc_errors":
            conditions["crc_errors_growth"] = "warning"
        elif key.startswith("media.") and key[6:] in MEDIA_FIELDS:
            conditions[MEDIA_FIELDS[key[6:]]+"_growth"] = "warning"
    if deltas.get("power.unsafe_shutdowns", {}).get("status") == "increase":
        conditions["unsafe_shutdown_growth"] = "warning"
    return conditions


def health_from_conditions(facts, conditions, temperature=None, temperature_limits=None):
    """Combine cached non-thermal assessment with a new temperature sample."""
    critical = [code for code, level in conditions.items() if level == "critical"]
    warning = [code for code, level in conditions.items() if level == "warning"]
    if temperature_limits is not None and temperature is not None:
        warn, crit = temperature_limits
        if temperature >= warn:
            (critical if temperature >= crit else warning).append("temperature")
    return {"state": "CRITICAL" if critical else "WARNING" if warning else "HEALTHY" if facts.get("passed") is True and facts.get("status") == "ok" else "UNKNOWN",
            "reasons": tuple(critical or warning)}


def classify_disk_health(facts, previous=None, *, temperature_limits=None):
    """Compatibility projection; fresh monitor results already carry conditions."""
    conditions = facts.get("conditions")
    if conditions is None:
        # Legacy consumers supply their own previous checkpoint until migrated.
        deltas = facts.get("deltas")
        if deltas is None:
            deltas = {}
            for key, value in (facts.get("counters") or {}).items():
                field = MEDIA_FIELDS.get(key.removeprefix("media.")) if key.startswith("media.") else "unsafe_shutdowns" if key == "power.unsafe_shutdowns" else None
                old = (previous or {}).get(field) if field else None
                if type(old) in (int, float) and value > old:
                    deltas[key] = {"status": "increase"}
        conditions = smart_conditions(facts, deltas)
    return health_from_conditions(facts, conditions, (facts.get("projection") or {}).get("temperature_c"), temperature_limits)
