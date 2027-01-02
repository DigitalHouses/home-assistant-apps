"""Single-process HAOS Ingress for editing persistent Aqara bindings."""
from copy import deepcopy
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from datetime import datetime, timezone
import time
from types import SimpleNamespace
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from .catalog import CatalogError
from dh_lib_journal import StorageUnavailable
from dh_lib_journal.http import get as journal_get
from . import climate_rules, media_rules, profiles, sensor_rules, schedule_rules, lights, sensitivity
from .binding_store import binding_document, validate_document, decode_json
from .entity_options import parse_rows, render_rows, project
from .ingress_catalog import normalize, supported_actions, required_keep
from .light_rules import parse_rule
from .lab_lights import is_profile_picker
from .mode_keeper import action_channels, validate_keep_mode, PHYSICAL

WEB = Path(__file__).with_name("web")

def revision(rows):
    return sha256(json.dumps(rows,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def lighting_readings(settings, targets, engine, profile, factor, step=lights.DEFAULT_CCT_STEP_K):
    """Read-only presentation from existing HA subscription and policy resolver."""
    result = {}
    states = engine.states if engine and engine.ready else {}
    for eid, row in settings.items():
        target = targets.get(eid, {})
        observed = states.get(eid, {})
        actual = {}
        if target and observed.get("state") == "on":
            attrs = observed.get("attributes", {})
            if isinstance(attrs, dict):
                brightness = attrs.get("brightness")
                if target.get("brightness") and type(brightness) is int and 0 <= brightness <= 255:
                    actual["brightness"] = round(brightness * 100 / 255)
                kelvin = attrs.get("color_temp_kelvin")
                mode = attrs.get("color_mode")
                if target.get("cct") and mode == "color_temp" and type(kelvin) is int and kelvin > 0:
                    actual["cct"] = kelvin
                rgb = attrs.get("rgb_color")
                if (target.get("rgb") and mode in ("rgb", "rgbw", "rgbww", "hs", "xy")
                        and isinstance(rgb, (list, tuple)) and len(rgb) == 3
                        and all(type(v) is int and 0 <= v <= 255 for v in rgb)):
                    actual["rgb"] = list(rgb)
        desired = {}
        if target:
            try:
                lights.validate_target(eid, row, target)
                # Display each policy's own goal, independently of the other
                # parameters. This is not a claim of dispatch or confirmation.
                for field, item in lights.policy(row, target).items():
                    value = lights.parameters({field: item}, target, profile, factor, step=step)
                    if lights.PARAMETERS[field] in value:
                        desired[field] = value[lights.PARAMETERS[field]]
            except CatalogError:
                pass
        result[eid] = {"actual": actual, "desired": desired}
    return result


def solar_elevation(engine):
    """Current HA sun elevation, never a synthetic or stale value."""
    sun = engine.states.get("sun.sun", {}) if engine and engine.ready else {}
    if sun.get("state") not in ("above_horizon", "below_horizon"):
        return None
    attrs = sun.get("attributes", {})
    value = attrs.get("elevation") if isinstance(attrs, dict) else None
    return value if type(value) in (int, float) and -90 <= value <= 90 else None


LIGHTING_SNAPSHOT_TTL = 30


def lighting_source(app, engine, *, now=None, clock_time=None):
    """Prefer the live subscription. During reconnect use last verified event snapshot.

    The fallback is presentation-only, age-bounded, and explicitly identified.
    Never restore the runtime SolarClock or SensorEngine from display data.
    """
    now = time.monotonic() if now is None else now
    stamp = getattr(app, "_lighting_snapshot_at", None)
    cached = getattr(app, "_lighting_snapshot", {})
    fresh = stamp is not None and 0 <= now - stamp <= LIGHTING_SNAPSHOT_TTL
    fallback = SimpleNamespace(ready=True, states=cached) if fresh else None
    live = bool(engine and engine.ready)
    source = engine if live else fallback
    using_fallback = not live and fallback is not None
    clock = getattr(app, "solar_clock", None)
    factor = clock.factor(clock_time) if clock else None
    elevation = solar_elevation(source)
    if factor is None and clock and fresh:
        # Do not override an explicit unavailable live sun report. Only use
        # the snapshot while the subscription is reconnecting, or when
        # its solar clock was invalidated but the cached live sun is valid.
        sun = (source.states.get("sun.sun", {}) if source else {})
        if sun.get("state") in ("above_horizon", "below_horizon"):
            display_clock = deepcopy(clock)
            display_clock.observe(sun,clock_time)
            factor = display_clock.factor(clock_time)
            using_fallback = using_fallback or factor is not None
    return source, factor, elevation, using_fallback


def snapshot(app):
    with app._mutex:
        config = deepcopy(app.config)
        targets = deepcopy(app.target_catalog)
        for eid,state in (app._last_details_payload or {}).get("target_states",{}).items():
            if eid in targets:
                targets[eid]["state"] = state
        details = deepcopy(app.device_details)
        key_observations=deepcopy(getattr(app,"_key_observations",{})) if getattr(app,"_diagnostic_mqtt",None)=="connected" else {}
        scan = dict(app._scan)
        report = deepcopy(app._previous)
        maintenance = getattr(app,"globals",{}).get("maintenance_mode",False)
        sensor_catalog=deepcopy(getattr(app,"sensor_catalog",{}))
        sensitivity_routes=app.sensitivity_routes() if hasattr(app,"sensitivity_routes") else {}
        engine=getattr(app,"sensor_engine",None)
        if engine:
            for eid,target in targets.items():
                if target.get("group") or target.get("integration")=="group":
                    target["sensor_group_supported"]=bool(engine.group_members(eid))
        sensor_runtime_ready=bool(engine and engine.ready)
        relay_runtime=getattr(app,"relay_timers",None)
        import time
        relay_deadlines={}
        if relay_runtime:
            for (eid,key),rec in relay_runtime.records.items():
                if not rec["sent"]:relay_deadlines.setdefault(eid,{})[key]=max(0,round(rec["deadline"]-time.monotonic()))
        sensor_deadlines={}
        sensor_deadline_sources={}
        key_deadlines={}
        for eid,r in (engine.owners.items() if engine else []):
            if r.get("deadline") is None:continue
            source=r["source"]
            if source.startswith("key:"):
                parts=source.split(":",2)
                if len(parts)==3:key_deadlines.setdefault(parts[1],{}).setdefault(parts[2],{})[eid]=r["deadline"]
            else:
                sensor_deadlines[eid]=r["deadline"]
                sensor_deadline_sources[eid]=source
        scheduler=getattr(app,"schedule_engine",None)
        schedule_timezone=getattr(scheduler.zone,"key",None) if scheduler and scheduler.ready else None
        schedule_next={eid:scheduler.next_occurrence(row) for eid,row in scheduler.rows().items()} if scheduler and scheduler.ready else {}
        global_mode = getattr(app,"_home_profile",None)
        global_schedule = deepcopy(getattr(app,"_global_schedule",None))
        clock_time=datetime.now(timezone.utc)
        lighting_engine, solar_factor, sun_elevation, lighting_fallback = lighting_source(app,engine,clock_time=clock_time)
        auto_day_night = getattr(app,"globals",{}).get("auto_day_night",False)
        adaptive_interval_minutes = getattr(app,"globals",{}).get("adaptive_interval_minutes",lights.DEFAULT_INTERVAL_MINUTES)
        adaptive_cct_step_k = getattr(app,"globals",{}).get("adaptive_cct_step_k",lights.DEFAULT_CCT_STEP_K)
        saved_lights=deepcopy(getattr(app,"light_settings",{}))
        light_revision=revision(saved_lights)
        registries=getattr(app,"_target_registries",None)
        entries={e["entity_id"]:e for e in registries[2]} if registries else {}
        light_settings={eid:row for eid,row in saved_lights.items()
                        if not is_profile_picker(eid,entries.get(eid))}
        lights_error=getattr(app,"light_settings_error",None)
        light_readings=lighting_readings(light_settings,targets,lighting_engine,global_mode,solar_factor,adaptive_cct_step_k)
        clock=getattr(app,"solar_clock",None)
        if lighting_fallback and clock is not None and lighting_engine is not None:
            clock=deepcopy(clock)
            clock.observe(lighting_engine.states.get("sun.sun"),clock_time)
        solar=lights.solar_presentation(clock,global_mode,solar_factor,adaptive_cct_step_k,clock_time)
    rows = parse_rows(app.options.read())
    indexed = {r["entity_id"]:r for r in rows if not sensor_rules.is_source(r["entity_id"]) and not schedule_rules.is_schedule(r["entity_id"])}
    sensor_rows={r["entity_id"]:r for r in rows if sensor_rules.is_source(r["entity_id"])}
    sensors=[]
    for eid in sorted(set(sensor_catalog)|set(sensor_rows)):
        entry=sensor_catalog.get(eid,{"entity_id":eid,"name":eid,"state":"unavailable","area":"—","lux_sources":[],"missing":True})
        row=sensor_rows.get(eid,{"entity_id":eid,"enabled":False,"assignments":[]})
        sensors.append({**entry,"config":row,"sensitivity":sensitivity.presentation(sensitivity_routes.get(eid),row.get("sensitivity",{}))})
    devices = []
    for room in details or config["rooms"]:
        for sw in room["switches"]:
            key = sw["entity_id"]
            row = indexed.pop(key, {"entity_id":key,"enabled":False,"actions":{}})
            channels = sw.get("mode_channels", [])
            if not supported_actions(sw) and not row["actions"] and not channels:
                continue
            keep = row.get("keep_mode", {})
            key_actions = {action: list(action_channels(action, channels))
                           for action in sw["fingerprint"].get("actions", [])} if channels else {}
            key_modes = {channel: keep.get(channel, "") for channel in channels}

            devices.append({"id":key,"name":sw["logical_name"],"ha_name":sw.get("ha_name"),"model":sw["fingerprint"]["model"],
                            "room":room["name"],"area_id":room.get("area_id"),"network":sw["base_topic"],
                            "status":sw.get("runtime",{}).get("status","unknown"),
                            "reason":sw.get("runtime",{}).get("reason"),
                            "enabled":row["enabled"],"disabled_actions":row.get("disabled_actions",[]),
                            "actions":supported_actions(sw, keep) if channels else supported_actions(sw),
                            "key_modes":key_modes,"key_actions":key_actions,"key_observations":key_observations.get(key,{}),
                            "keep_mode":keep,"relay_timers":row.get("relay_timers",{}),"relay_remaining":relay_deadlines.get(key,{}),"key_deadlines":key_deadlines.get(key,{}),
                            "power_meter":sw.get("power_meter",False),
                            "power_w":sw.get("power_w"),
                            "bindings":{k:normalize(v) for k,v in row["actions"].items()}})
    for key,row in indexed.items():
        devices.append({"id":key,"name":key,"model":"—","room":"—","network":"—",
                        "status":"missing","reason":"Не найден в каталоге","relay_timers":row.get("relay_timers",{}),
                        "enabled":row["enabled"],"disabled_actions":row.get("disabled_actions",[]),"actions":[],
                        "bindings":{k:normalize(v) for k,v in row["actions"].items()}})
    zone, fallback = app.ha_timezone.snapshot() if getattr(app,"ha_timezone",None) else (None,True)
    return {"ha_timezone":None if fallback else zone,"mqtt_status":getattr(app,"_diagnostic_mqtt",None),"telemetry_status":getattr(getattr(app,"telemetry",None),"delivery_status","disabled"),"refresh_state":getattr(app,"_refresh_state",{}).get("state"),"lights":light_settings,"light_readings":light_readings,"lighting_fallback":lighting_fallback,"lights_revision":light_revision,"lights_error":lights_error,"devices":devices,"sensors":sensors,"schedules":[r for r in rows if schedule_rules.is_schedule(r["entity_id"])],"schedule_timezone":schedule_timezone,"schedule_next":schedule_next,"sensor_deadline_sources":sensor_deadline_sources,"sensor_runtime_ready":sensor_runtime_ready,"sensor_deadlines":sensor_deadlines,"targets":list(targets.values()),"scan":scan,
            "report":report,"revision":revision(rows),"version":app.version,"app_management":app.lifecycle.snapshot() if getattr(app,"lifecycle",None) else {"installed_version":app.version,"operation":"idle","restart_error":None},"maintenance_mode":maintenance,"home_mode":global_mode["mode"] if global_mode else None,"home_schedule":global_schedule,"auto_day_night":auto_day_night,"adaptive_interval_minutes":adaptive_interval_minutes,"adaptive_cct_step_k":adaptive_cct_step_k,"home_profiles":{k:global_mode[k] for k in ("day","night") if global_mode and k in global_mode},"solar_factor":solar_factor,"solar_elevation":sun_elevation,"solar":solar,"home_profiles_ready":bool(global_mode and "day" in global_mode and "night" in global_mode)}

def validate_assignment(assignment, targets):
    rule = parse_rule({"assignments":[assignment]})
    eid = rule["targets"][0]
    target = targets.get(eid)
    if not target:
        raise CatalogError("Целевая сущность отсутствует: " + eid)
    data = rule["target_data"][eid]
    if "profile" in data:
        if eid.startswith("light."):
            if not profiles.supported_light(target):
                raise CatalogError("Светильник не поддерживает параметры профиля: "+eid)
            profiles.light_color_source(data,target)
        if eid.startswith("media_player.") and "volume" not in target.get("operations",[]):
            raise CatalogError("Громкость не поддерживается: "+eid)
        return
    if eid.startswith("media_player."):
        media_rules.validate_capability(rule["target_operations"][eid],data,target)
        return
    if eid.startswith("climate."):
        climate_rules.validate_capability(rule["target_operations"][eid],data,target)
        return
    if eid.startswith("cover."):
        if rule["target_operations"][eid] not in target.get("operations",[]):
            raise CatalogError("Операция шторы не поддерживается: "+eid)
        for sensor in data.get("window_sensors",[]):
            if targets.get(sensor,{}).get("device_class") not in ("window","door","opening"):
                raise CatalogError("Датчик окна не подтверждён: "+sensor)
        return
    for field, cap in (("brightness_pct","brightness"),("brightness_step_pct","brightness"),
                       ("rgb_color","rgb"),("color_temp_kelvin","cct"),("transition","transition")):
        if field in data and not target[cap]:
            raise CatalogError("Параметр не поддерживается: " + eid + " / " + field)
    if "color_temp_kelvin" in data:
        kelvin = data["color_temp_kelvin"]
        lo,hi = target["min_kelvin"],target["max_kelvin"]
        if type(lo) is not int or type(hi) is not int or not lo <= kelvin <= hi:
            raise CatalogError("Цветовая температура вне диапазона: " + eid)

def save_device(app, payload):
    if not isinstance(payload,dict) or type(payload.get("enabled")) is not bool:
        raise CatalogError("Некорректные настройки устройства")
    if not app._scan_lock.acquire(blocking=False):
        raise CatalogError("Идёт сканирование — повторите сохранение")
    try:
        options = app.options.read()
        rows = parse_rows(options)
        if payload.get("revision") != revision(rows):
            raise CatalogError("Настройки изменились — обновите страницу")
        key = payload.get("id")
        row = next((r for r in rows if r["entity_id"] == key),None)
        if row is None:
            raise CatalogError("Устройство не найдено")
        bindings = payload.get("bindings")
        if not isinstance(bindings,dict):
            raise CatalogError("Некорректные назначения")
        with app._mutex:
            sw = next((s for room in app.config["rooms"] for s in room["switches"]
                       if s["entity_id"] == key),None)
            explicit = "keep_mode" in payload
            keep = dict(row.get("keep_mode",{}))
            if explicit:
                requested = payload["keep_mode"]
                if not isinstance(requested,dict):
                    raise CatalogError("Некорректные режимы клавиш")
                if requested != keep:
                    if not sw:
                        raise CatalogError("Устройство не обнаружено")
                    if set(requested) - set(sw.get("mode_channels",[])):
                        raise CatalogError("Режим клавиши не подтверждён Scan")
                    keep = validate_keep_mode(requested, sw["fingerprint"])
            allowed = set(supported_actions(sw, keep if explicit else None)) if sw else set()
            targets = deepcopy(app.target_catalog)
            current = {k:normalize(v) for k,v in row["actions"].items()}
            updated = {}
            disabled = payload.get("disabled_actions",[])
            if not isinstance(disabled,list) or any(not isinstance(a,str) or a not in bindings for a in disabled):
                raise CatalogError("Некорректный список отключённых нажатий")
            for action, assignments in bindings.items():
                # An explicitly physical key cannot retain an action, even
                # a disabled one. Require the operator to remove it first.
                channels = sw.get("mode_channels",[]) if sw else []
                if any(keep.get(k) == PHYSICAL for k in action_channels(action, channels)):
                    raise CatalogError("Удалите назначения физической клавиши: " + action)
                if explicit and action not in allowed and any(
                        keep.get(k) != row.get("keep_mode",{}).get(k)
                        for k in action_channels(action, channels)):
                    raise CatalogError("Удалите назначения клавиши перед сменой режима: " + action)
                # Preserve existing unavailable/obsolete bindings unchanged.
                if current.get(action) == assignments:
                    updated[action] = row["actions"][action]
                    if not explicit and sw and action in allowed and action not in disabled:
                        keep = required_keep(sw,action,keep)
                    continue
                if action not in allowed:
                    raise CatalogError("Недоступное нажатие: " + action)
                rule = {"assignments":assignments}
                parse_rule(rule)
                for assignment in assignments:
                    if assignment not in current.get(action,[]):
                        validate_assignment(assignment,targets)
                if not explicit and action not in disabled:
                    keep = required_keep(sw,action,keep)
                updated[action] = rule
            row["actions"] = updated
            row["disabled_actions"] = disabled
            if keep or "keep_mode" in row:
                row["keep_mode"] = keep
            if "relay_timers" in payload:
                timers=payload["relay_timers"]
                if not isinstance(timers,dict) or any(keep.get(k)!=PHYSICAL or type(v) is not int or not 1<=v<=86400 for k,v in timers.items()):
                    raise CatalogError("Таймер физической клавиши: 1..86400 секунд")
                if timers or "relay_timers" in row:row["relay_timers"]=timers
            row["enabled"] = payload["enabled"]
            options["switches"] = render_rows(rows)
            projected = project(app.config,options)
            app.options.write(options)
            app.config = projected
        app._publish_details()
    finally:
        app._scan_lock.release()

def validate_sensor_assignment(row,sources,targets,previous=None):
    source=sources.get(row["entity_id"])
    if not source:
        if row.get("enabled"):raise CatalogError("Датчик не подтверждён каталогом")
        return
    lux_ids={x["entity_id"] for x in source.get("lux_sources",[])}
    if sensor_rules.lux_enabled(row) and row.get("lux_entity_id") not in lux_ids:
        raise CatalogError("Lux не подтверждён для этого датчика")
    previous=previous or {}
    for a in row["assignments"]:
        if a not in previous.get("assignments",[]):
            for check in sensor_rules.variants(a):validate_assignment(check,targets)

def save_sensor(app,payload):
    if not isinstance(payload,dict) or set(payload)!={"revision","config"}:
        raise CatalogError("Некорректные настройки датчика")
    row=sensor_rules.validate_row(payload["config"])
    if not app._scan_lock.acquire(blocking=False):
        raise CatalogError("Идёт сканирование — повторите сохранение")
    try:
        options=app.options.read()
        rows=parse_rows(options)
        if payload["revision"]!=revision(rows):
            raise CatalogError("Настройки изменились — обновите страницу")
        old=next((r for r in rows if r["entity_id"]==row["entity_id"]),None)
        with app._mutex:
            # A normal automation Save must not edit or discard hardware targets.
            row.pop("sensitivity",None)
            if old and "sensitivity" in old:row["sensitivity"]=deepcopy(old["sensitivity"])
            validate_sensor_assignment(row,app.sensor_catalog,app.target_catalog,old)
            rows=[r for r in rows if r["entity_id"]!=row["entity_id"]]+[row]
            options["switches"]=render_rows(rows)
            projected=project(app.config,options)
            app.options.write(options)
            app.config=projected
    finally:app._scan_lock.release()

def delete_sensor(app,payload):
    if not isinstance(payload,dict) or set(payload)!={"revision","entity_id"} or not sensor_rules.is_source(payload["entity_id"]):
        raise CatalogError("Некорректный датчик")
    if not app._scan_lock.acquire(blocking=False):raise CatalogError("Идёт сканирование")
    try:
        options=app.options.read()
        rows=parse_rows(options)
        if payload["revision"]!=revision(rows):raise CatalogError("Настройки изменились — обновите страницу")
        eid=payload["entity_id"]
        rows=[r for r in rows if r["entity_id"]!=eid]
        with app._mutex:
            options["switches"]=render_rows(rows)
            projected=project(app.config,options)
            app.options.write(options)
            app.config=projected
            app.sensor_engine.delete_source(eid)
    finally:app._scan_lock.release()

def apply_sensitivity(app,payload):
    if not isinstance(payload,dict) or set(payload)!={"revision","entity_id","property","value"}:
        raise CatalogError("Invalid sensitivity request")
    eid,key,value=payload["entity_id"],payload["property"],payload["value"]
    if not sensor_rules.is_source(eid) or not isinstance(key,str):
        raise CatalogError("Invalid sensor or sensitivity property")
    if not app._scan_lock.acquire(blocking=False):
        raise CatalogError("Scan in progress")
    try:
        options=app.options.read()
        rows=parse_rows(options)
        if payload["revision"]!=revision(rows):raise CatalogError("Settings changed; refresh")
        with app._mutex:
            route=app.sensitivity_routes().get(eid)
            feature=route["fields"].get(key) if route else None
            if not feature or not sensitivity.valid(feature,value):
                raise CatalogError("Sensitivity not verified or value invalid")
            row=deepcopy(next((r for r in rows if r["entity_id"]==eid),{"entity_id":eid,"enabled":False,"assignments":[]}))
            row.setdefault("sensitivity",{})[key]={"ieee":route["ieee"],"coordinator":route["coordinator"],"value":value}
            rows=[r for r in rows if r["entity_id"]!=eid]+[sensor_rules.validate_row(row)]
            options["switches"]=render_rows(rows)
            projected=project(app.config,options)
            app.options.write(options)
            app.config=projected
            if feature["actual"]==value:return {"saved":True,"sent":False,"result":"same"}
            if not route["online"]:return {"saved":True,"sent":False,"result":"offline"}
            # Manual single non-retained QoS 1 command only; no optimistic state.
            sent=app._publish(route["base"]+"/"+route["name"]+"/set",{key:value},retain=False)
            return {"saved":True,"sent":bool(sent),"result":"sent" if sent else "failed"}
    finally:app._scan_lock.release()

def save_lights(app,payload):
    if not isinstance(payload,dict) or set(payload)!={"revision","lights"}:
        raise CatalogError("Некорректные настройки Lights")
    rows=lights.validate(payload["lights"])
    if not app._scan_lock.acquire(blocking=False):raise CatalogError("Идёт сканирование")
    try:
        with app._mutex:
            if payload["revision"]!=revision(app.light_settings):
                raise CatalogError("Настройки изменились — обновите страницу")
            for eid,row in rows.items():
                if row!=app.light_settings.get(eid):
                    target=app.target_catalog.get(eid,{})
                    lights.validate_target(eid,row,target)
                    if target.get("integration")=="group" and not target.get("group"):
                        raise CatalogError("Состав HA-группы не подтверждён: "+eid)
            conflicts=lights.overlaps(rows,app.config.get("light_routes",{}))
            if conflicts:
                raise CatalogError("Пересечение групп/светильников: "+", ".join(sorted(conflicts)))
            app.light_settings=lights.write(app._lights_path,rows)
            app.light_settings_error=None
    finally:app._scan_lock.release()


def save_schedule(app,payload):
    if not isinstance(payload,dict) or set(payload)!={"revision","config"}:
        raise CatalogError("Некорректное расписание")
    row=schedule_rules.validate_row(payload["config"])
    if not app._scan_lock.acquire(blocking=False):raise CatalogError("Идёт сканирование")
    try:
        options=app.options.read()
        rows=parse_rows(options)
        if payload["revision"]!=revision(rows):raise CatalogError("Настройки изменились — обновите страницу")
        old=next((r for r in rows if r["entity_id"]==row["entity_id"]),{})
        with app._mutex:
            for a in row["assignments"]:
                if a not in old.get("assignments",[]):validate_assignment(a,app.target_catalog)
            rows=[r for r in rows if r["entity_id"]!=row["entity_id"]]+[row]
            options["switches"]=render_rows(rows)
            cfg=project(app.config,options)
            app.options.write(options)
            app.config=cfg
    finally:app._scan_lock.release()

def delete_schedule(app,payload):
    if not isinstance(payload,dict) or set(payload)!={"revision","entity_id"} or not schedule_rules.is_schedule(payload["entity_id"]):
        raise CatalogError("Некорректное расписание")
    if not app._scan_lock.acquire(blocking=False):raise CatalogError("Идёт сканирование")
    try:
        options=app.options.read()
        rows=parse_rows(options)
        if payload["revision"]!=revision(rows):raise CatalogError("Настройки изменились — обновите страницу")
        rows=[r for r in rows if r["entity_id"]!=payload["entity_id"]]
        with app._mutex:
            options["switches"]=render_rows(rows)
            cfg=project(app.config,options)
            app.options.write(options)
            app.config=cfg
    finally:app._scan_lock.release()

def export_bindings(app):
    rows = parse_rows(app.options.read())
    return binding_document(rows)[0]

def import_bindings(app, payload):
    if not isinstance(payload,dict) or set(payload)!={"revision","document"}:
        raise CatalogError("Некорректный импорт")
    doc=validate_document(payload["document"])
    if not app._scan_lock.acquire(blocking=False):
        raise CatalogError("Идёт сканирование — повторите импорт")
    try:
        options=app.options.read()
        if payload["revision"]!=revision(parse_rows(options)):
            raise CatalogError("Настройки изменились — обновите страницу")
        rows=doc["rows"]
        with app._mutex:
            # Reset omitted adopted devices to disabled; retain orphan imports.
            known={r["entity_id"] for r in rows}
            for room in app.config["rooms"]:
                for sw in room["switches"]:
                    if sw["entity_id"] not in known:
                        rows.append({"entity_id":sw["entity_id"],"enabled":False,"actions":{}})
            options["switches"]=render_rows(rows)
            projected=project(app.config,options)
            # Preserve missing/orphan assignments for recovery, but refuse
            # invalid active policies on currently adopted devices.
            for issue in projected.get("binding_problems",[]):
                if issue.get("category") in ("invalid_binding","invalid_keep_mode"):
                    raise CatalogError(issue["object_name"]+": "+issue["reason"])
            for row in rows:
                if schedule_rules.is_schedule(row["entity_id"]):
                    for a in row["assignments"]:
                        if a["entity_id"] in app.target_catalog:
                            check=deepcopy(a)
                            if a["entity_id"].startswith("cover."):
                                if "window_sensors" in check.get("data",{}):
                                    check["data"]["window_sensors"]=[eid for eid in check["data"]["window_sensors"] if eid in app.target_catalog]
                            validate_assignment(check,app.target_catalog)
                    continue
                if sensor_rules.is_source(row["entity_id"]):
                    # Preserve missing sources/targets on import, but validate
                    # all discovered capabilities; missing never authorizes ON.
                    if row["entity_id"] in getattr(app,"sensor_catalog",{}):
                        for a in row["assignments"]:
                            if a["entity_id"] in app.target_catalog:
                                for check in sensor_rules.variants(a):validate_assignment(check,app.target_catalog)
                        if sensor_rules.lux_enabled(row) and row.get("lux_entity_id") not in {x["entity_id"] for x in app.sensor_catalog[row["entity_id"]]["lux_sources"]}:
                            raise CatalogError("Lux source does not belong to sensor")
                    continue
                for rule in row["actions"].values():
                    for assignment in normalize(rule):
                        if assignment["entity_id"] in app.target_catalog:
                            if assignment["entity_id"].startswith("cover."):
                                # Keep missing window IDs on import; never drop their protection.
                                check=deepcopy(assignment)
                                check["data"]["window_sensors"]=[eid for eid in check["data"].get("window_sensors",[]) if eid in app.target_catalog]
                                validate_assignment(check,app.target_catalog)
                            else:
                                validate_assignment(assignment,app.target_catalog)
            app.options.write(options)
            app.config=projected
        app._publish_details()
    finally:
        app._scan_lock.release()

def live_log(app, cursor, generation):
    # Snapshot observed states only; no MQTT/HA requests per UI poll.
    with app._mutex:
        # Include unassigned lights so engineering tests in the picker receive
        # the same observed feedback as previously configured targets.
        ids = set(app.target_catalog)
        for room in app.config["rooms"]:
            for sw in room["switches"]:
                for rule in sw.get("configured_bindings",sw.get("bindings",{})).values():
                    ids.update(rule.get("targets",[]))
        states = {eid:app.observed_target_state(eid) for eid in ids}
    return {**app.event_log.snapshot(cursor,generation),"states":states}

def export_log(app):
    # Use the same locked, pruned projection as Ingress. No external reads.
    snapshot=app.event_log.snapshot()
    return {"schema":1,"timezone":snapshot["timezone"] or "UTC",
            "storage":snapshot["storage"],"storage_error":snapshot["storage_error"],
            "limit":snapshot["limit"],"rows":list(reversed(snapshot["rows"]))}

def browse_media(app,payload):
    if not isinstance(payload,dict) or set(payload) not in ({"entity_id"},{"entity_id","ref"}):
        raise CatalogError("Invalid media browser request")
    eid=payload["entity_id"]
    if not isinstance(eid,str) or not eid.startswith("media_player."):
        raise CatalogError("Expected media player")
    with app._mutex:
        target=app.target_catalog.get(eid,{})
        if "play_media" not in target.get("operations",[]):
            raise CatalogError("Media browsing not supported")
    return app.registry.browse_media(eid,payload.get("ref"))

def start_ingress(app, port=8099):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def reply(self, code, data, mime="application/json; charset=utf-8", filename=None):
            if not isinstance(data,bytes):
                data=json.dumps(data,ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type",mime)
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'self'")
            if filename:
                self.send_header("Content-Disposition", 'attachment; filename="'+filename+'"')
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def allowed(self):
            if self.client_address[0] != "172.30.32.2":
                self.reply(403,{"error":"Ingress only"})
                return False
            return True
        def do_GET(self):
            if not self.allowed(): return
            path=urlsplit(self.path).path
            files={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                   "/style.css":("style.css","text/css"),
                   "/assignment_editor.js":("assignment_editor.js","text/javascript"),
                   "/dh-lib-ui.js":("dh-lib-ui.js","text/javascript"),
                   "/dh-lib-ui.css":("dh-lib-ui.css","text/css")}
            try:
                if path == "/api/state":
                    self.reply(200,snapshot(app))
                elif path == "/api/bindings":
                    self.reply(200,export_bindings(app))
                elif path == "/api/action-log/export":
                    self.reply(200,export_log(app))
                elif path == "/api/action-log":
                    query=parse_qs(urlsplit(self.path).query)
                    cursor=max(0,int(query.get("cursor",["0"])[0]))
                    self.reply(200,live_log(app,cursor,query.get("generation",[None])[0]))
                elif path in files:
                    name,mime=files[path]
                    self.reply(200,(WEB/name).read_bytes(),mime+"; charset=utf-8")
                elif getattr(app, "journal", None) is not None:
                    zone, fallback = app.ha_timezone.snapshot()
                    result = journal_get(app.journal, self.path, None if fallback else zone)
                    if result is None:
                        self.reply(404, {"error":"Not found"})
                    else:
                        data, mime, filename = result
                        self.reply(200, data, mime + "; charset=utf-8", filename)
                else:
                    self.reply(404,{"error":"Not found"})
            except StorageUnavailable:
                self.reply(503, {"error":"Journal storage unavailable"})
            except ValueError:
                self.reply(400, {"error":"Invalid journal request"})
            except Exception:
                self.reply(503,{"error":"Данные приложения недоступны"})
        def do_POST(self):
            if not self.allowed(): return
            try:
                if self.headers.get_content_type() != "application/json":
                    raise CatalogError("Expected JSON")
                size=int(self.headers.get("Content-Length","0"))
                path=urlsplit(self.path).path
                if not 0 < size <= (1_060_000 if path == "/api/import" else 262144):
                    raise CatalogError("Invalid body size")
                payload=decode_json(self.rfile.read(size))
                path=urlsplit(self.path).path
                if path == "/api/log/clear" and getattr(app, "journal", None) is not None:
                    if payload != {"confirm": True} or payload.get("confirm") is not True:
                        raise CatalogError("Explicit journal clear confirmation required")
                    cleared = app.journal.clear()
                    self.reply(200 if cleared else 409, {"ok":True} if cleared else {"error":"Journal storage unavailable"})
                    return
                elif path == "/api/scan":
                    if not app.request_scan(foreground=False):
                        raise CatalogError("Сканирование уже выполняется")
                elif path == "/api/restart":
                    if not isinstance(payload,dict) or set(payload)!={"confirmed"} or payload["confirmed"] is not True:
                        raise CatalogError("Explicit restart confirmation required")
                    self.reply(200,app.restart_app(confirmed=True))
                    return
                elif path == "/api/refresh":
                    if payload != {} or not app.request_operation("refresh"):
                        raise CatalogError("Refresh not accepted")
                elif path == "/api/parameters":
                    if isinstance(payload,dict) and set(payload)=={"adaptive_cct_step_k"}:
                        self.reply(200,app.set_adaptive_cct_step(payload["adaptive_cct_step_k"]))
                        return
                    if isinstance(payload,dict) and set(payload)=={"adaptive_interval_minutes"}:
                        self.reply(200,app.set_adaptive_interval(payload["adaptive_interval_minutes"]))
                        return
                    if not isinstance(payload,dict) or set(payload)!={"auto_day_night"} or type(payload["auto_day_night"]) is not bool:
                        raise CatalogError("Ожидается логический параметр auto_day_night")
                    self.reply(200,app.set_auto_day_night(payload["auto_day_night"]))
                    return
                elif path == "/api/test-light":
                    if not isinstance(payload,dict) or set(payload) != {"entity_id"}:
                        raise CatalogError("Тест требует один entity_id")
                    rid = app.request_light_test(payload["entity_id"])
                    self.reply(200,{"ok":True,"id":rid})
                    return
                elif path == "/api/browse-media":
                    self.reply(200,browse_media(app,payload))
                    return
                elif path == "/api/save-lights":
                    save_lights(app,payload)
                elif path == "/api/save-schedule":
                    save_schedule(app,payload)
                elif path == "/api/delete-schedule":
                    delete_schedule(app,payload)
                elif path == "/api/apply-sensitivity":
                    self.reply(200,apply_sensitivity(app,payload))
                    return
                elif path == "/api/save-sensor":
                    save_sensor(app,payload)
                elif path == "/api/delete-sensor":
                    delete_sensor(app,payload)
                elif path == "/api/save":
                    save_device(app,payload)
                elif path == "/api/import":
                    import_bindings(app,payload)
                else:
                    self.reply(404,{"error":"Not found"})
                    return
                self.reply(200,{"ok":True})
            except (CatalogError,ValueError,TypeError,KeyError) as exc:
                self.reply(400,{"error":str(exc)})
            except Exception:
                self.reply(503,{"error":"Операция не выполнена"})
    return ThreadingHTTPServer(("0.0.0.0",port),Handler)
