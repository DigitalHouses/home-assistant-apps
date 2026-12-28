"""Explicit lighting adaptation, independent of Action assignments."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math
import os
import re
from zoneinfo import ZoneInfo
from .catalog import CatalogError
from .binding_store import decode_json
from . import profiles

DEFAULT_INTERVAL_MINUTES = 30
DEFAULT_CCT_STEP_K = 50
MAX_BYTES = 1048576
FIELDS = ("next_rising", "next_noon", "next_setting")


def interval_minutes(value):
    if type(value) is not int or not 1 <= value <= 1440:
        raise CatalogError("Adaptive CCT interval must be an integer from 1 to 1440 minutes")
    return value


def cct_step(value):
    if type(value) is not int or not 10 <= value <= 500:
        raise CatalogError("Minimum adaptive CCT step must be an integer from 10 to 500 K")
    return value


def cct_within_step(report, desired, step, *, zigbee=False):
    """Compare measured temperature to the quantized target with half-step tolerance."""
    if str(report.get("state", "")).lower() != "on":
        return False
    attrs = report if zigbee else report.get("attributes", {})
    if not isinstance(attrs, dict):
        return False
    mode = attrs.get("color_mode")
    if zigbee:
        if mode not in (None, "color_temp") or (mode is None and "color" in attrs):
            return False
        value = attrs.get("color_temp")
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            return False
        # An identical wire value cannot be improved by another command.
        if value == round(1_000_000 / desired):
            return True
        value = round(1_000_000 / value)
    else:
        if mode != "color_temp":
            return False
        value = attrs.get("color_temp_kelvin")
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            return False
    return abs(value - desired) < step / 2


LEGACY_FIELDS = {"day_night", "adaptive", "color_source"}
POLICY_FIELDS = {"brightness", "cct", "rgb"}
PARAMETERS = {"brightness": "brightness_pct", "cct": "color_temp_kelvin", "rgb": "rgb_color"}
GLOBAL_FIELDS = {"brightness": "brightness", "cct": "color_temp_kelvin", "rgb": "rgb_color"}


def legacy(row):
    return set(row) == LEGACY_FIELDS


def policy(row, target=None):
    """Lossless semantic projection of schema 1; brightness was capability-dependent."""
    if not legacy(row):
        return deepcopy(row)
    result = {}
    if row["day_night"] and (target is None or target.get("brightness")):
        result["brightness"] = {"mode": "day_night"}
    color = row["color_source"]
    if row["adaptive"]:
        result["cct"] = {"mode": "adaptive"}
    elif row["day_night"] and color:
        result[color] = {"mode": "day_night"}
    return result


def has_mode(row, mode):
    return any(item["mode"] == mode for item in policy(row).values())


def validate(rows):
    if not isinstance(rows, dict):
        raise CatalogError("Lights must be a mapping")
    result = {}
    for eid, row in rows.items():
        if not isinstance(eid, str) or not re.fullmatch(r"light\.[a-z0-9_]+", eid):
            raise CatalogError("Invalid light entity ID")
        if not isinstance(row, dict):
            raise CatalogError("Invalid Lights settings: " + eid)
        if legacy(row):
            if (type(row["day_night"]) is not bool or type(row["adaptive"]) is not bool
                    or row["color_source"] not in (None, "cct", "rgb")
                    or (row["adaptive"] and row["color_source"] != "cct")):
                raise CatalogError("Invalid legacy Lights settings: " + eid)
            if row["day_night"] or row["adaptive"]:
                result[eid] = deepcopy(row)
            continue
        if set(row) - POLICY_FIELDS or {"cct", "rgb"} <= row.keys():
            raise CatalogError("Conflicting or unknown lighting policies: " + eid)
        for field, item in row.items():
            if not isinstance(item, dict):
                raise CatalogError("Invalid lighting policy: " + eid)
            mode = item.get("mode")
            if mode == "day_night" or (mode == "adaptive" and field == "cct"):
                if set(item) != {"mode"}:
                    raise CatalogError("Unexpected lighting policy data: " + eid)
            elif mode == "fixed" and set(item) == {"mode", "value"}:
                value = item["value"]
                valid = (profiles.integer(value, 0, 100) if field == "brightness" else
                         profiles.integer(value, 1000, 20000) if field == "cct" else
                         isinstance(value, list) and len(value) == 3 and
                         all(profiles.integer(v, 0, 255) for v in value))
                if not valid:
                    raise CatalogError("Invalid fixed light value: " + eid)
            else:
                raise CatalogError("Invalid lighting policy mode: " + eid)
        if row:
            result[eid] = deepcopy(row)
    return result

def read(path):
    if not path.exists():
        return {}
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise CatalogError("Lights settings exceed 1 MiB")
    doc = decode_json(raw)
    if not isinstance(doc, dict) or set(doc) != {"schema", "lights"} or type(doc["schema"]) is not int or doc["schema"] not in (1, 2):
        raise CatalogError("Invalid Lights settings schema")
    return validate(doc["lights"])


def write(path, rows):
    # Validate existing store first; never replace a damaged file silently.
    read(path)
    rows = validate(rows)
    encoded = json.dumps({"schema": 2 if any(not legacy(r) for r in rows.values()) else 1, "lights": rows}, ensure_ascii=False,
                         allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_BYTES:
        raise CatalogError("Lights settings exceed 1 MiB")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(encoded)
            out.flush()
            os.fsync(out.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return rows


def validate_target(eid, row, target):
    if not target or not profiles.supported_light(target):
        raise CatalogError("Light capability unavailable: " + eid)
    if legacy(row):
        ref = {"profile": "current"}
        if row["color_source"] is not None:
            ref["color_source"] = row["color_source"]
        color = profiles.light_color_source(ref, target)
        if color != row["color_source"] or (row["adaptive"] and color != "cct"):
            raise CatalogError("Select supported color source: " + eid)
        return
    for field, item in row.items():
        if not target.get(field):
            raise CatalogError("Light parameter not supported: " + eid + " / " + field)
        if field == "cct":
            lo, hi = target.get("min_kelvin"), target.get("max_kelvin")
            if type(lo) is not int or type(hi) is not int or not 0 < lo <= hi:
                raise CatalogError("Light CCT range unavailable: " + eid)
            if item["mode"] == "fixed" and not lo <= item["value"] <= hi:
                raise CatalogError("Fixed color temperature out of range: " + eid)


def parameters(row, target, snapshot, factor, *, phase=None, step=DEFAULT_CCT_STEP_K):
    """Resolve each independent parameter; never infer solar factor from home mode."""
    values = policy(row, target)
    result = {}
    current = (snapshot or {}).get((snapshot or {}).get("mode"), {})
    for field, item in values.items():
        mode = item["mode"]
        if (phase is not None and mode != phase) or not target.get(field):
            continue
        if mode == "adaptive":
            result.update(adaptive_parameters(target, snapshot, factor, step=step) or {})
            continue
        value = item["value"] if mode == "fixed" else current.get(GLOBAL_FIELDS[field])
        if value is None:
            continue
        if field == "cct":
            lo, hi = target.get("min_kelvin"), target.get("max_kelvin")
            if type(lo) is not int or type(hi) is not int or not 0 < lo <= hi:
                continue
            if mode == "fixed" and not lo <= value <= hi:
                continue
            value = max(lo, min(hi, value))
        result[PARAMETERS[field]] = deepcopy(value)
    if result and any(item["mode"] == "day_night" and (phase is None or phase == "day_night")
                      and PARAMETERS[field] in result for field, item in values.items()):
        transition = current.get("transition_seconds")
        if target.get("transition") and transition is not None:
            result["transition"] = min(60, transition)
    if result.get("brightness_pct") == 0:
        result = {k: v for k, v in result.items() if k in ("brightness_pct", "transition")}
    return result


def without_managed(data, row, target):
    """Generic current profiles must not override selected lighting policies."""
    selected = policy(row, target)
    result = dict(data)
    if "brightness" in selected:
        result.pop("brightness_pct", None)
        result.pop("brightness_step_pct", None)
    if "cct" in selected or "rgb" in selected:
        for key in ("color_temp_kelvin", "rgb_color", "xy_color", "hs_color"):
            result.pop(key, None)
    return result


def with_defaults(data, defaults):
    """Explicit per-action values retain priority. No competing color modes."""
    result = dict(defaults)
    if "brightness_step_pct" in data or "brightness_pct" in data:
        result.pop("brightness_pct", None)
    if any(k in data for k in ("color_temp_kelvin", "rgb_color", "xy_color", "hs_color")):
        result.pop("color_temp_kelvin", None)
        result.pop("rgb_color", None)
    result.update(data)
    return result


def overlaps(rows, routes):
    """Reject group/member or alias overlaps, independent of selected functions."""
    def ids(eid):
        route = routes.get(eid)
        if not route:
            return {("ha", eid)}
        base = route["base_topic"]
        if route.get("kind") == "group":
            return {(base, m["ieee"]) for m in route["members"]}
        return {(base, route.get("ieee", route["friendly_name"]))}
    seen = {}
    conflicts = set()
    for eid in sorted(rows):
        for identity in ids(eid):
            if identity in seen:
                conflicts.update((eid, seen[identity]))
            else:
                seen[identity] = eid
    return conflicts


def curve(now, rise, noon, setting):
    if not rise < noon < setting:
        return None
    if now <= rise or now >= setting:
        return 0.
    if now <= noon:
        phase = (now-rise)/(noon-rise)
    else:
        phase = (setting-now)/(setting-noon)
    return (1-math.cos(math.pi*phase))/2


class SolarClock:
    """HA sun events, cached before their next-event attributes roll over.

    HA exposes future events only. On a midday cold start, reconstruct a
    missing elapsed anchor from tomorrow's local wall time until today's
    next-event observations have populated the cache. No geographic settings.
    """
    def __init__(self):
        self.events = {}
        self.zone = None
        self.state = None

    def invalidate(self):
        self.state = None

    def reset(self, zone=None):
        self.invalidate()
        try:
            new_zone = ZoneInfo(zone)
        except (TypeError, ValueError, KeyError):
            new_zone = None
        if new_zone != self.zone:
            self.events.clear()
        self.zone = new_zone

    def observe(self, state, now=None):
        now = now or datetime.now(timezone.utc)
        self.state = None
        if not self.zone or not isinstance(state, dict) or state.get("entity_id") != "sun.sun":
            return
        if state.get("state") not in ("above_horizon", "below_horizon"):
            return
        attrs = state.get("attributes", {})
        parsed = {}
        for field in FIELDS:
            try:
                dt = datetime.fromisoformat(attrs[field].replace("Z", "+00:00"))
                if dt.tzinfo is None or not now-timedelta(minutes=2) <= dt <= now+timedelta(days=2):
                    return
                parsed[field] = dt.astimezone(self.zone)
            except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
                return
        today = now.astimezone(self.zone).date()
        self.events = {k:v for k,v in self.events.items() if k[0] >= today-timedelta(days=1)}
        for field, dt in parsed.items():
            self.events[dt.date(), field] = dt
        self.state = state["state"]

    def anchors(self, now=None):
        now = now or datetime.now(timezone.utc)
        if self.state is None or self.zone is None:
            return None
        today = now.astimezone(self.zone).date()
        anchors = []
        estimated = []
        for field in FIELDS:
            dt = self.events.get((today, field))
            if dt is None:
                future = self.events.get((today+timedelta(days=1), field))
                if future is None:
                    return None
                dt = future-timedelta(days=1)
                estimated.append(field)
            anchors.append(dt.astimezone(timezone.utc))
        if not anchors[0] < anchors[1] < anchors[2]:
            return None
        return anchors, estimated

    def factor(self, now=None):
        now = now or datetime.now(timezone.utc)
        if self.state is None or self.zone is None:
            return None
        if self.state == "below_horizon":
            return 0.
        result = self.anchors(now)
        return curve(now, *result[0]) if result else None


def nominal_cct(snapshot, factor, step=DEFAULT_CCT_STEP_K):
    if factor is None or not snapshot:
        return None
    day = snapshot.get("day", {}).get("color_temp_kelvin")
    night = snapshot.get("night", {}).get("color_temp_kelvin")
    if type(day) is not int or type(night) is not int:
        return None
    # Keep exact configured endpoints; intermediate targets lie on the
    # selected Kelvin grid. Clamp to the profile range (also inverted ranges).
    factor = min(1., max(0., factor))
    if factor == 0: return night
    if factor == 1: return day
    value = math.floor((night + factor*(day-night))/step + .5)*step
    return max(min(day,night), min(max(day,night),value))


def adaptive_parameters(target, snapshot, factor, *, step=DEFAULT_CCT_STEP_K):
    if not target.get("cct"):
        return None
    value = nominal_cct(snapshot,factor,step)
    lo, hi = target.get("min_kelvin"), target.get("max_kelvin")
    if value is None or type(lo) is not int or type(hi) is not int or not 0 < lo <= hi:
        return None
    return {"color_temp_kelvin": max(lo, min(hi, value))}


def solar_presentation(clock, snapshot, factor, step, now=None):
    """Read-only, sampled daily target curve; same calculation as dispatch."""
    now = now or datetime.now(timezone.utc)
    result={"target":nominal_cct(snapshot,factor,step), "phase":factor,
            "timezone":None,"events":{},"points":[],"now":None,"estimated":[]}
    if clock is None or clock.zone is None or factor is None:
        return result
    result["timezone"]=clock.zone.key
    local=now.astimezone(clock.zone)
    result["time"]=local.strftime("%H:%M")
    anchors=clock.anchors(now)
    if anchors is None:return result
    times,estimated=anchors
    result["estimated"]=estimated
    result["events"]={key:value.astimezone(clock.zone).strftime("%H:%M") for key,value in zip(FIELDS,times)}
    if result["target"] is None:return result
    start=local.replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
    end=(local.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)).astimezone(timezone.utc)
    duration=(end-start).total_seconds()
    def position(t):return (t-start).total_seconds()/duration
    result["now"]=position(now)
    result["anchors"]={key:position(value) for key,value in zip(FIELDS,times)}
    result["ticks"]=[{"x":position((local.replace(hour=h,minute=0,second=0,microsecond=0)).astimezone(timezone.utc)),"label":f"{h:02d}:00"} for h in (0,6,12,18)]+[{"x":1,"label":"24:00"}]
    samples={start,end,now,*[t for t in times if start<=t<=end]}
    for n in range(0,int(duration),300):samples.add(start+timedelta(seconds=n))
    result["points"]=[[position(t),nominal_cct(snapshot,factor if t==now else curve(t,*times),step)] for t in sorted(samples)]
    return result
