from concurrent.futures import Future
from queue import Queue
from threading import Event
from types import SimpleNamespace

import pytest

from app.ups_setup_runtime import UpsSetupManager, REFRESH_SECONDS


class ManualWorker:
    def __init__(self):
        self.calls = []

    def submit(self, fn, *args):
        future = Future()
        self.calls.append((fn, args, future))
        return future


@pytest.fixture
def setup(tmp_path):
    clock = SimpleNamespace(now=0.0)
    bridge = SimpleNamespace(
        ups_setup_driver_updates=Queue(), ups_setup_requests=Queue(),
        ups_scan_requested=Event(), publish_ups_setup_state=lambda _: None,
    )
    manager = UpsSetupManager(bridge, config_path=tmp_path / "config",
                              state_dir=tmp_path, now=lambda: clock.now)
    manager.worker.shutdown()
    manager.worker = ManualWorker()
    return manager, bridge, clock


@pytest.mark.parametrize("failure", [False, True])
def test_periodic_inspection_does_not_reschedule_itself(setup, failure):
    manager, bridge, clock = setup
    manager.tick()
    assert len(manager.worker.calls) == 1
    future = manager.future
    manager.latest = {"ready": True, "actions": {"activate": True}}
    if failure:
        future.set_exception(RuntimeError("read failed"))
    else:
        future.set_result({"ready": True})
    clock.now = 1.0
    manager.tick()
    if failure:
        assert not manager.latest["ready"]
        assert not manager.latest["actions"]
    for elapsed in range(1, int(REFRESH_SECONDS)):
        clock.now = 1.0 + elapsed
        manager.tick()
        assert len(manager.worker.calls) == 1
    clock.now = 1.0 + REFRESH_SECONDS
    manager.tick()
    assert len(manager.worker.calls) == 2


def test_explicit_apply_refreshes_immediately_without_loop(setup):
    manager, bridge, clock = setup
    manager.tick()
    manager.future.set_result({"actions": {"server": True}})
    manager.tick()
    bridge.ups_setup_requests.put("server")
    manager.tick()
    assert manager.kind == "apply"
    manager.future.set_result(None)
    manager.tick()
    assert manager.kind == "inspect"
    manager.future.set_result({"ready": True})
    manager.tick()
    assert manager.future is None
    assert len(manager.worker.calls) == 3


def test_driver_selection_during_inspection_is_not_lost(setup):
    manager, bridge, clock = setup
    manager.tick()
    bridge.ups_setup_driver_updates.put("usbhid-ups")
    manager.tick()
    assert len(manager.worker.calls) == 1
    manager.future.set_result({"ready": False})
    manager.tick()
    assert len(manager.worker.calls) == 2
    manager.future.set_result({"ready": False})
    manager.tick()
    assert manager.future is None


def test_apply_permissions_hidden_until_fresh_post_apply_snapshot(setup):
    manager, bridge, clock = setup
    publications = []
    bridge.publish_ups_setup_state = publications.append
    manager.tick()
    manager.future.set_result({"state": "blocked", "actions": {"server": True}})
    manager.tick()
    assert publications[-1]["actions"] == {"server": True}
    bridge.ups_setup_requests.put("server")
    manager.tick()
    assert publications[-1]["operation"]["state"] == "running"
    assert publications[-1]["actions"] == {}
    manager.future.set_result(None)
    bridge.ups_setup_requests.put("server")
    manager.tick()
    assert manager.kind == "inspect"
    assert publications[-1]["actions"] == {}
    manager.future.set_result({"state": "blocked", "actions": {"primary": True}})
    manager.tick()
    assert publications[-1]["actions"] == {"primary": True}
    assert len(manager.worker.calls) == 3


def _settings_snapshot(rev="a" * 64, off=60):
    return {"configured": {"offdelay": off, "ondelay": 120},
            "actual": {"offdelay": off, "ondelay": 120},
            "editable": ["offdelay", "ondelay"],
            "_config_revision": rev,
            "actions": {"configure": True, "configure_maintenance": True}}


def test_mqtt_draft_is_separate_from_config_and_private_revision(setup):
    from app.ups_nut_settings import REQUEST_FILE, consume_request
    manager, bridge, clock = setup
    bridge.ups_nut_setting_updates = Queue()
    publications = []
    bridge.publish_ups_setup_state = publications.append
    manager.tick()
    manager.future.set_result(_settings_snapshot())
    manager.tick()
    bridge.ups_nut_setting_updates.put(("offdelay", 90))
    manager.tick()
    assert publications[-1]["configured"]["offdelay"] == 60
    assert publications[-1]["pending"]["offdelay"] == 90
    assert "_config_revision" not in publications[-1]
    assert not (manager.state_dir / REQUEST_FILE).exists()
    assert not publications[-1]["actions"]["configure"]
    assert publications[-1]["actions"]["configure_maintenance"]
    bridge.ups_nut_setting_updates.put(("configure_maintenance", None))
    bridge.ups_nut_setting_updates.put(("offdelay", 120))
    manager.tick()
    assert manager.kind == "apply"
    assert consume_request(manager.state_dir) == ("a" * 64, {"offdelay": 90})
    manager.tick()
    assert manager.pending == {"offdelay": 90}
    manager.future.set_result(None)
    manager.tick()
    assert manager.kind == "inspect" and manager.pending == {}
    manager.future.set_result(_settings_snapshot(rev="b"*64, off=90))
    manager.tick()
    assert publications[-1]["configured"]["offdelay"] == 90
    assert not publications[-1]["pending"]


def test_external_config_change_discards_pending_edits(setup):
    manager, bridge, clock = setup
    bridge.ups_nut_setting_updates = Queue()
    manager.tick()
    manager.future.set_result(_settings_snapshot())
    manager.tick()
    bridge.ups_nut_setting_updates.put(("offdelay", 90))
    manager.tick()
    assert manager.pending == {"offdelay": 90}
    clock.now = REFRESH_SECONDS
    manager.tick()
    manager.future.set_result(_settings_snapshot(rev="b"*64, off=120))
    manager.tick()
    assert manager.pending == {}
    assert manager.latest["configured"]["offdelay"] == 120
    assert manager.operation["state"] == "error"


@pytest.mark.parametrize("stage", ["repair_driver", "activate"])
def test_legacy_repair_uses_explicit_revision_bound_request(setup, stage):
    from app.ups_nut_settings import consume_request
    manager, bridge, clock = setup
    snapshot = {**_settings_snapshot(), "flag_repair": stage == "activate",
                "repair_missing": {"vendorid": "0764"} if stage == "repair_driver" else {}}
    snapshot["actions"][stage] = True
    manager.tick()
    manager.future.set_result(snapshot)
    manager.tick()
    bridge.ups_setup_requests.put(stage)
    manager.tick()
    assert manager.kind == "apply" and manager.stage == stage
    assert consume_request(manager.state_dir) == ("a" * 64, snapshot["repair_missing"])
