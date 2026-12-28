"""Explicit sensor commissioning only. No automatic restore or MQTT reads."""
import math
import re
import json
from collections import Counter, defaultdict
from collections.abc import Mapping
from .catalog import CatalogError, _exposes, decode_bridge_devices
from .ha_registry import _matched_devices

IEEE = re.compile(r"0x[0-9a-f]{16}")
PROPERTY = re.compile(r"(?:(?:near_|far_)?(?:motion|presence|occupancy|detection|radar|moving|static|movement|move|pir)(?:_sensor|_detect|_detection)?_)?sensitivity(?:_level)?")

def scalar(value):
    return (type(value) in (int,float) and abs(value)<=1e12 and math.isfinite(value) or
            isinstance(value,str) and 0<len(value)<=128)

def validate_saved(row):
    if not isinstance(row,dict) or not 1<=len(row)<=8:
        raise CatalogError("Invalid sensitivity targets")
    for key,entry in row.items():
        if (not isinstance(key,str) or not PROPERTY.fullmatch(key)
                or not isinstance(entry,dict) or set(entry)!={"ieee","coordinator","value"}
                or not all(isinstance(entry[k],str) and IEEE.fullmatch(entry[k]) for k in ("ieee","coordinator"))
                or not scalar(entry["value"])):
            raise CatalogError("Invalid sensitivity target")
    return row

def valid(feature,value):
    if not scalar(value):return False
    if feature["type"]=="enum":
        return isinstance(value,str) and value in feature["values"]
    if type(value) not in (int,float) or not feature["min"]<=value<=feature["max"]:return False
    step=feature.get("step")
    return step is None or math.isclose((value-feature["min"])/step,round((value-feature["min"])/step),rel_tol=0,abs_tol=1e-7)

def features(device):
    result={}
    if device.get("disabled") is True or device.get("type")=="Coordinator":return result
    definition=device.get("definition")
    if not isinstance(definition,Mapping):return result
    try:
        fields=list(_exposes(definition.get("exposes",[])))
    except CatalogError:return {}
    counts=Counter(f.get("property") for f in fields if isinstance(f.get("property"),str))
    for f in fields:
        key=f.get("property")
        if (not isinstance(key,str) or not PROPERTY.fullmatch(key) or counts[key]!=1
                or f.get("endpoint") or type(f.get("access")) is not int or f["access"]&3!=3):continue
        t=f.get("type")
        if t=="numeric":
            lo,hi,step=f.get("value_min"),f.get("value_max"),f.get("value_step")
            if not all(type(v) in (int,float) and math.isfinite(v) for v in (lo,hi)) or not lo<hi:continue
            if step is not None and (type(step) not in (int,float) or not math.isfinite(step) or step<=0):continue
            result[key]={"type":t,"min":lo,"max":hi,"step":step,"unit":f.get("unit") if isinstance(f.get("unit"),str) else ""}
        elif t=="enum":
            values=f.get("values")
            if not isinstance(values,list) or not 1<=len(values)<=64 or not all(isinstance(v,str) and scalar(v) for v in values) or len(set(values))!=len(values):continue
            result[key]={"type":t,"values":values,"unit":""}
    return result

def routes(networks,registries,sources,fresh,availability):
    """Resolve only MQTT registry identity + unique live Z2M inventory."""
    if not registries or not sources:return {}
    candidates=defaultdict(list)
    for base,net in networks.items():
        try:
            coord=json.loads(net["info"])["coordinator"]["ieee_address"].lower()
            inventory=decode_bridge_devices(net["devices"])
            coordinators=[d.get("ieee_address","").lower() for d in inventory if d.get("type")=="Coordinator"]
            if not IEEE.fullmatch(coord) or coordinators!=[coord]:continue
        except (KeyError,ValueError,TypeError,AttributeError,CatalogError):continue
        names=Counter(d.get("friendly_name") for d in inventory if isinstance(d.get("friendly_name"),str))
        # A group must not share the device topic.
        try:
            groups=json.loads(net.get("groups") or b"[]")
            if isinstance(groups,list):names.update(g.get("friendly_name") for g in groups if isinstance(g,dict) and isinstance(g.get("friendly_name"),str))
        except (ValueError,TypeError):continue
        for d in inventory:
            ieee=d.get("ieee_address")
            if not isinstance(ieee,str) or not IEEE.fullmatch(ieee.lower()):continue
            candidates[ieee.lower()].append((base,coord,d,names))
    owners=_matched_devices(registries[0],{ieee for ieee,peers in candidates.items() if len(peers)==1 and features(peers[0][2])})
    by_device=defaultdict(list)
    for eid,s in sources.items():
        if s.get("integration")=="mqtt" and s.get("device_id"):by_device[s["device_id"]].append((eid,s))
    result={}
    for ieee,peers in candidates.items():
        if len(peers)!=1 or len(owners.get(ieee,[]))!=1:continue
        base,coord,d,names=peers[0]
        name=d.get("friendly_name")
        if (not isinstance(name,str) or names[name]!=1 or any(not p or p in (".","..","bridge","set","get","availability") or "+" in p or "#" in p for p in name.split("/"))):continue
        capabilities=features(d)
        if not capabilities:continue
        net=networks[base]
        for eid,s in by_device.get(owners[ieee][0].get("id"),[]):
            online=(net.get("bridge_state")=="online" and s.get("state") in ("on","off") and availability.get((base,name))!="offline")
            actual=net.get("states",{}).get(name,{})
            if not isinstance(actual,dict):actual={}
            result.setdefault(eid,[]).append({"ieee":ieee,"coordinator":coord,"base":base,"name":name,
                "online":online,"fields":{k:{**f,"actual":actual.get(k) if online and (base,name,k) in fresh and valid(f,actual.get(k)) else None} for k,f in capabilities.items()}})
    return {eid:rs[0] for eid,rs in result.items() if len(rs)==1}

def presentation(route,saved):
    fields=[]
    if route:
        for key,f in route["fields"].items():
            entry=saved.get(key,{})
            target=entry.get("value") if entry.get("ieee")==route["ieee"] and entry.get("coordinator")==route["coordinator"] else None
            fields.append({"property":key,**f,"target":target,"online":route["online"]})
    present={f["property"] for f in fields}
    for key,entry in saved.items():
        if key not in present:
            fields.append({"property":key,"type":"unavailable","actual":None,"target":entry["value"],"online":False,"unit":""})
    return fields
