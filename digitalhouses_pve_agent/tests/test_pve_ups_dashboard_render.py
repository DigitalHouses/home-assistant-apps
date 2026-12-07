"""Regression tests for numeric VMID order and separate fact/plan totals."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import yaml
from jinja2 import Environment

APP = Path(__file__).resolve().parents[1]


def _view():
    return yaml.safe_load((APP / "dashboards/ru/11_pve_ups.yaml").read_text(encoding="utf-8"))


def _markdown(view, marker):
    for section in view["sections"]:
        for card in section["cards"]:
            if marker in card.get("content", ""):
                return card["content"]
    raise AssertionError(f"Missing {marker}")


def _history():
    def record(duration, timeout, name):
        return {"duration_seconds": duration, "timeout_seconds": timeout,
                "name": name, "assessment": "ok"}
    return [{
        "shutdown_at": "2026-11-24T21:26:30+05:00",
        "shutdown_status": "correct", "shutdown_class": "normal",
        "shutdown_reason": "shutdown", "actual_shutdown_seconds": 73,
        "planned_shutdown_seconds": 395,
        "guests": {
            "vm": {
                "2242": record(46,150,"ha-core"),
                "2243": record(10,150,"mediaserver-CORE"),
            },
            "lxc": {
                "1199": record(2,15,"ansible-legacy"),
                "1231": record(2,15,"ansible-serzhan-home"),
                "1241": record(2,15,"ansible-dh-core"),
                "1245": record(2,15,"dh-stats-CORE"),
                "1254": record(4,20,"dev"),
            }
        }
    }]


def test_history_tree_is_sorted_numerically_across_vm_and_lxc():
    env=Environment()
    env.filters["as_datetime"]=datetime.fromisoformat
    env.globals["as_datetime"]=datetime.fromisoformat
    env.filters["as_local"]=lambda dt:dt
    view = _view()
    template=env.from_string(_markdown(view,"PVE · факт / настроено"))
    tree=template.render(
        state_attr=lambda entity,key: _history() if key=="history" else None
    )
    ids=["1199","1231","1241","1245","1254","2242","2243"]
    offsets=[tree.index(gid+"·") for gid in ids]
    assert offsets==sorted(offsets)
    assert "🟢 24.11 · 21:26 · Штатная остановка · 1:13 / 6:35" in tree
    assert "VM 2232" not in tree and "VM 2250" not in tree


class States:
    def __init__(self, attrs):
        self._attrs=attrs
        self.sensor=[SimpleNamespace(entity_id=k) for k in attrs]
    def __call__(self, entity):
        return {"sensor.dh_pve_agent_ups_guest_shutdown_budget": "300",
                "sensor.dh_pve_agent_ups_shutdown_budget": "395"}.get(entity,"unknown")


def test_shutdown_table_is_numerically_sorted_and_separates_actual_from_budget():
    entities={}
    for kind,guest_id,name,duration,limit,onboot in [
        ("lxc",1199,"ansible-legacy",2,15,False),
        ("lxc",1231,"ansible-serzhan-home",2,15,True),
        ("lxc",1241,"ansible-dh-core",2,15,True),
        ("lxc",1245,"dh-stats-CORE",2,15,True),
        ("lxc",1254,"dev",4,20,True),
        ("vm",2242,"ha-core",46,150,True),
        ("vm",2243,"mediaserver-CORE",10,150,True)
    ]:
        entities[f"sensor.dh_pve_agent_{kind}_{guest_id}_shutdown"]={
            "onboot":onboot,"guest_kind":kind,"guest_id":str(guest_id),
            "proxmox_display_name":name,
            "last_shutdown_duration_seconds":duration,
            "last_shutdown_timeout_seconds":limit,
            "last_shutdown_assessment":"ok",
            "shutdown_timeout_seconds":limit,
            "next_shutdown_timeout_seconds":limit,
            "next_shutdown_timeout_ratio":duration/limit,
            "next_shutdown_assessment":"ok"
        }
    previous={
        "actual_guest_shutdown_seconds":58,
        "all_guests_stopped_to_shutdown_seconds":15,
        "actual_shutdown_seconds":73
    }
    def attr(entity,key):
        if entity=="sensor.dh_pve_agent_previous_shutdown":
            return previous.get(key)
        return entities.get(entity,{}).get(key)
    state=States(entities)
    view = _view()
    jinja=Environment()
    source=_markdown(view,"### ⚙️ Текущее состояние shutdown")
    table=jinja.from_string(source).render(states=state,state_attr=attr)
    ids=["1231","1241","1245","1254","2242","2243"]
    offsets=[table.index("| "+("LXC" if int(i)<2000 else "VM")+" "+i) for i in ids]
    assert offsets == sorted(offsets)
    assert "LXC 1199" not in table
    assert "**Факт · Гости: 0:58 · PVE: 0:15 · ВСЕГО: 1:13**" in table
    assert "**План · Гости: 5:00 · PVE: 1:35 · ВСЕГО: 6:35**" in table


def test_missing_actual_values_are_not_reported_as_zero_time():
    view = _view()
    table=Environment().from_string(_markdown(view,"### ⚙️ Текущее состояние shutdown")).render(
        states=States({}),
        state_attr=lambda entity,key: None
    )
    assert "Факт · Нет достоверных данных" in table


def test_canonical_shutdown_chain_uses_backend_sequence_not_history():
    view = _view()
    env = Environment()
    template = env.from_string(_markdown(view, "🔌 **Цепочка выключения**"))
    guest = "sensor.dh_pve_agent_ups_guest_shutdown_budget"
    shutdown = "sensor.dh_pve_agent_ups_shutdown_budget"
    readiness = "sensor.dh_pve_agent_ups_shutdown_readiness"
    sequence = [["110", "120"], ["130"], ["140"]]
    values = {guest: "120", shutdown: "220", readiness: "ok"}

    def attr(entity, key):
        assert entity in {guest, shutdown, readiness}
        if entity == guest:
            return {"shutdown_sequence": sequence, "running_guests": ["110", "120", "130", "140"]}.get(key)
        return {"hostsync_budget_seconds": 90, "host_tail_budget_seconds": 5,
                "finaldelay_seconds": 5}.get(key)

    output = template.render(states=lambda entity: values[entity], state_attr=attr)
    assert "[110, 120] → 130 → 140" in output
    assert "Гости (4): 2:00" in output
    assert "ИТОГО: 3:40" in output
    empty = template.render(states=lambda entity: "unknown", state_attr=lambda *args: None)
    assert "Нет данных" in empty
    assert "→" not in empty and "[110, 120]" not in empty


def test_canonical_shutdown_history_does_not_invent_planned_guest_records():
    view = _view()
    template = Environment().from_string(_markdown(view, "PVE · факт / настроено"))
    output = template.render(state_attr=lambda *args: [])
    assert "PVE · факт / настроено" in output
    assert not any(gid in output for gid in ("110", "120", "130", "140"))
    assert "Цепочка выключения" not in output
    assert "├─" not in output and "└─" not in output
