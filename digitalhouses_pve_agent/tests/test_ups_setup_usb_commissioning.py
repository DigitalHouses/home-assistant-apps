"""Guided NUT setup: real config writes in a scratch dir, simulated services only."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import ups_setup_apply as apply
from app.config import load_config
from app.state_store import StateStore
from app.ups_shutdown_policy import _directive_map


class Commissioning:
    def __init__(self, tmp_path, monkeypatch):
        self.state = tmp_path / "state"
        self.state.mkdir()
        self.nut = tmp_path / "nut"
        self.nut.mkdir()
        self.app = tmp_path / "agent.conf"
        self.app.write_text("[mqtt]\nhost=broker\n")
        self.usb = tmp_path / "usb"
        item = self.usb / "1-2"
        item.mkdir(parents=True)
        for key, value in {
            "idVendor": "0764", "idProduct": "0601",
            "manufacturer": "CyberPower", "product": "PR3000",
            "serial": "TEST.001", "busnum": "1", "devnum": "2",
        }.items():
            (item / key).write_text(value + "\n")
        # Active content from the Debian 13 package's fresh defaults.
        self.original = {
            "ups.conf": "# Package default\nmaxretry = 3\n",
            "nut.conf": "# Package default\nMODE=none\n",
            "upsd.conf": "# Package default\n",
            "upsmon.conf": '# Package default\nPOWERDOWNFLAG "/etc/killpower"\nSHUTDOWNCMD "/sbin/shutdown -h +0"\n',
            "upsd.users": "# Package default\n",
        }
        for key, value in self.original.items():
            (self.nut / key).write_text(value)
        self.flag = tmp_path / "killpower"
        self.units = {
            "nut-driver@ups.service": "inactive", "nut-server.service": "inactive",
            "nut-monitor.service": "inactive",
        }
        self.commands = []
        self.fail_restart = False
        self.report = {
            "driver.name": "usbhid-ups", "ups.status": "OL",
            "ups.vendorid": "0764", "ups.productid": "0601",
            "ups.serial": "TEST.001",
            "driver.parameter.vendorid": "0764", "driver.parameter.productid": "0601",
            "driver.parameter.serial": "TEST[.]001",
            "ups.delay.shutdown": "60", "ups.delay.start": "120",
        }
        StateStore(self.state / "ups_setup_driver.json").save({"driver": "usbhid-ups"})
        monkeypatch.setattr(apply.os, "geteuid", lambda: 0)
        monkeypatch.setattr(apply.os, "fchown", lambda *args: None)
        monkeypatch.setattr(apply, "guard_restart", lambda *args, **kwargs: None)
        monkeypatch.setattr(apply, "POWERDOWN_FLAG", self.flag)
        monkeypatch.setattr(apply, "_native_powerdown_hook", lambda: True)
        monkeypatch.setattr(apply, "driver_options", lambda: ["usbhid-ups", "nutdrv_qx", "blazer_usb"])
        monkeypatch.setattr(apply.shutil, "which", lambda cmd: "/usr/bin/" + cmd)
        monkeypatch.setattr("app.ups_policy_preflight.read_policy_preflight",
                            lambda cfg: SimpleNamespace(checks=[SimpleNamespace(key="shutdown_enabled", ok=False)]))

    def runner(self, command, **kwargs):
        self.commands.append(tuple(command))
        if command[0] == "upsc":
            if len(command) == 3:
                assert command[2] == "ups.status"
                return SimpleNamespace(returncode=0, stdout=self.report["ups.status"], stderr="")
            assert len(command) == 2
            return SimpleNamespace(returncode=0, stdout="".join(
                f"{key}: {value}\n" for key, value in self.report.items()), stderr="")
        assert command[0] == "systemctl", command
        action = command[1]
        if action == "is-active":
            status = self.units[command[2]]
            return SimpleNamespace(returncode=0 if status == "active" else 3, stdout=status, stderr="")
        if action == "daemon-reload":
            assert len(command) == 2
        elif action in {"start", "stop", "restart", "enable", "disable"}:
            unit = command[-1]
            assert unit in self.units
            if self.fail_restart and action == "restart" and unit == "nut-monitor.service":
                self.fail_restart = False
                return SimpleNamespace(returncode=1, stdout="", stderr="fixture failure")
            self.units[unit] = "inactive" if action in {"stop", "disable"} else "active"
        else:
            raise AssertionError(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def execute(self, stage):
        return apply.execute(stage, state_dir=self.state, nut_dir=self.nut,
                             app_conf=self.app, sysfs_root=self.usb, runner=self.runner)

    def prepare_monitor(self):
        self.execute("driver")
        self.execute("primary")
        self.execute("monitor")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    return Commissioning(tmp_path, monkeypatch)


def test_native_usb_commissioning_writes_and_verifies_all_parameters(setup):
    setup.execute("driver")
    data = (setup.nut / "ups.conf").read_text()
    assert data.startswith(setup.original["ups.conf"].rstrip())
    for line in ("driver = usbhid-ups", "port = auto", "vendorid = 0764",
                 "productid = 0601", 'serial = "TEST[.]001"', "offdelay = 60", "ondelay = 120"):
        assert line in data
    assert "MODE=standalone" in (setup.nut / "nut.conf").read_text()
    assert "LISTEN 127.0.0.1 3493" in (setup.nut / "upsd.conf").read_text()
    assert ("upsc", "ups@127.0.0.1:3493") in setup.commands
    assert StateStore(setup.state / "ups_selection.json").load()["selected_name"] == "ups"
    setup.execute("primary")
    mon = _directive_map((setup.nut / "upsmon.conf").read_text())
    assert mon["HOSTSYNC"] == [["120"]] and mon["FINALDELAY"] == [["5"]]
    assert mon["SHUTDOWNCMD"] == [["/bin/true"]] and "POWERDOWNFLAG" not in mon
    cfg = load_config(setup.app)
    assert cfg.ups.command_username == "dh_primary_user"
    setup.execute("monitor")
    setup.execute("activate")
    mon = _directive_map((setup.nut / "upsmon.conf").read_text())
    assert mon["SHUTDOWNCMD"] == [["/sbin/shutdown -h now"]]
    assert mon["POWERDOWNFLAG"] == [[str(setup.flag)]]
    assert not setup.flag.exists()
    assert setup.units["nut-monitor.service"] == "active"
    before = len(list((setup.state / "nut_setup_backups").iterdir()))
    setup.execute("activate")
    assert len(list((setup.state / "nut_setup_backups").iterdir())) == before


@pytest.mark.parametrize("key,value", [
    ("ups.vendorid", "051d"), ("ups.productid", "0501"), ("ups.serial", "OTHER"),
    ("ups.delay.shutdown", "20"), ("ups.delay.start", "30"),
    ("ups.delay.start", None), ("driver.name", "nutdrv_qx"),
])
def test_failed_readback_restores_package_files_and_service_state(setup, key, value):
    if value is None:
        del setup.report[key]
    else:
        setup.report[key] = value
    with pytest.raises(apply.UpsSetupError):
        setup.execute("driver")
    assert {key: (setup.nut / key).read_text() for key in setup.original} == setup.original
    assert setup.units["nut-driver@ups.service"] == setup.units["nut-server.service"] == "inactive"
    assert not StateStore(setup.state / "ups_selection.json").load()
    assert not setup.flag.exists()


@pytest.mark.parametrize("driver,vid", [("usbhid-ups", "051d"), ("nutdrv_qx", "0764"), ("blazer_usb", "0764")])
def test_other_supported_usb_drivers_bind_identity_without_guessed_delays(driver, vid):
    result = apply._new_usb_options(driver, {"vid": vid, "pid": "0601", "serial": ""})
    assert result == {"vendorid": vid, "productid": "0601"}


@pytest.mark.parametrize("serial", ['bad"serial', "bad\nMODE=netserver", "a.*", "x" * 100])
def test_ambiguous_serial_never_interpreted_as_config_or_regex(serial):
    with pytest.raises(apply.UpsSetupError, match="Серийный"):
        apply._new_usb_options("usbhid-ups", {"vid": "0764", "pid": "0601", "serial": serial})


@pytest.mark.parametrize("case", ["snmp", "quoted-snmp", "remote", "multiple", "active-monitor", "active-driver", "unknown-monitor", "other-mode", "stale-flag", "unknown-global"])
def test_existing_or_unsafe_nut_is_not_rewritten(setup, case):
    if case == "snmp":
        (setup.nut / "ups.conf").write_text("[ups]\n driver = snmp-ups\n port = 10.0.0.1\n")
    elif case == "quoted-snmp":
        (setup.nut / "ups.conf").write_text('[ups]\n driver = "snmp-ups"\n port = 10.0.0.1\n')
    elif case == "remote":
        setup.app.write_text("[mqtt]\nhost=broker\n[ups]\nhost=10.0.0.1\n")
    elif case == "multiple":
        (setup.nut / "ups.conf").write_text("[ups] # primary\n driver = usbhid-ups\n[other]\n driver = usbhid-ups\n")
    elif case == "active-monitor":
        setup.units["nut-monitor.service"] = "active"
    elif case == "unknown-monitor":
        setup.units["nut-monitor.service"] = "unknown"
    elif case == "active-driver":
        setup.units["nut-driver@ups.service"] = "active"
    elif case == "other-mode":
        (setup.nut / "nut.conf").write_text("MODE=netserver\n")
    elif case == "stale-flag":
        setup.flag.write_text("stale")
    elif case == "unknown-global":
        (setup.nut / "ups.conf").write_text("unrecognized = dangerous\n")
    before = {key: (setup.nut / key).read_bytes() for key in setup.original}
    with pytest.raises(apply.UpsSetupError):
        setup.execute("driver")
    assert {key: (setup.nut / key).read_bytes() for key in setup.original} == before
    assert all(c[1] == "is-active" for c in setup.commands)


def test_existing_matching_driver_preserves_user_options(setup):
    original = '[ups] # existing\n driver = "usbhid-ups"\n port = auto\n offdelay = 90\n ondelay = 180\n'
    (setup.nut / "ups.conf").write_text(original)
    (setup.nut / "nut.conf").write_text("MODE=standalone\n")
    (setup.nut / "upsd.conf").write_text("# comment\nLISTEN 127.0.0.1 3493\n")
    setup.execute("driver")
    assert (setup.nut / "ups.conf").read_text() == original


@pytest.mark.parametrize("case", ["missing-hook", "stale-flag", "custom-flag", "duplicate-flag",
                                 "old-delays", "missing-delay", "wrong-device", "extra-monitor",
                                 "unsafe", "restart-fails"])
def test_activation_is_transactional_and_fails_closed(setup, monkeypatch, case):
    setup.prepare_monitor()
    path = setup.nut / "upsmon.conf"
    if case == "missing-hook":
        monkeypatch.setattr(apply, "_native_powerdown_hook", lambda: False)
    elif case == "stale-flag":
        setup.flag.symlink_to(setup.flag.parent / "missing")
    elif case == "custom-flag":
        path.write_text(path.read_text() + "POWERDOWNFLAG /custom/killpower\n")
    elif case == "duplicate-flag":
        path.write_text(path.read_text() + f"POWERDOWNFLAG {setup.flag}\nPOWERDOWNFLAG {setup.flag}\n")
    elif case == "old-delays":
        setup.report["ups.delay.shutdown"] = "20"
    elif case == "missing-delay":
        del setup.report["ups.delay.start"]
    elif case == "wrong-device":
        setup.report["ups.serial"] = "OTHER"
    elif case == "extra-monitor":
        path.write_text(path.read_text() + "MONITOR other@127.0.0.1 1 fake fake primary\n")
    elif case == "unsafe":
        setup.report["ups.status"] = "OB"
    elif case == "restart-fails":
        setup.fail_restart = True
    original = path.read_bytes()
    with pytest.raises(apply.UpsSetupError):
        setup.execute("activate")
    assert path.read_bytes() == original
    assert _directive_map(path.read_text())["SHUTDOWNCMD"] == [["/bin/true"]]


def test_monitor_does_not_start_with_powerdownflag_in_commissioning(setup):
    setup.execute("driver")
    setup.execute("primary")
    path = setup.nut / "upsmon.conf"
    path.write_text(path.read_text() + f"POWERDOWNFLAG {setup.flag}\n")
    with pytest.raises(apply.UpsSetupError, match="POWERDOWNFLAG"):
        setup.execute("monitor")
    assert setup.units["nut-monitor.service"] == "inactive"


def test_active_legacy_monitor_missing_flag_requires_explicit_request(setup):
    setup.prepare_monitor()
    path = setup.nut / "upsmon.conf"
    original = path.read_text().replace('SHUTDOWNCMD "/bin/true"', 'SHUTDOWNCMD "/sbin/shutdown -h now"')
    path.write_text(original)
    with pytest.raises(apply.UpsSetupError, match="fresh"):
        setup.execute("activate")
    assert path.read_text() == original


@pytest.fixture
def tuning(setup, monkeypatch):
    from app.ups_nut_settings import driver_values
    import hashlib

    setup.prepare_monitor()
    setup.units.update({apply.ENUMERATOR_PATH: "active",
                        apply.ENUMERATOR_SERVICE: "inactive"})
    setup.systemd = setup.nut.parent / "systemd"
    setup.systemd.mkdir()
    monkeypatch.setattr(apply, "SYSTEMD_CONF", setup.systemd)
    monkeypatch.setattr(apply, "_enum_script", lambda: "/fixture/nut-driver-enumerator.sh")
    original_runner = setup.runner
    setup.reject_new_delays = False
    setup.stale_checksum = False
    setup.fail_watcher_start = 0
    setup.extra_instance = False
    setup.native_restarts = 0
    setup.fail_native_driver = False
    setup.fail_native_service = False
    setup.power_lost_during_apply = False
    setup.change_on_pause = None
    setup.recovery_restarts = 0
    setup.fail_recovery_start = False

    def normalized(name):
        # Independent narrow fixture of the documented NUT normalization
        # output, not a second general-purpose enumerator implementation.
        raw = (setup.nut / "ups.conf").read_text()
        global_part, device = raw.split("[ups]", 1)
        part = global_part if not name else "[ups]" + device
        return "\n".join(line.split("#", 1)[0].strip().replace(" = ", "=")
                         for line in part.splitlines()
                         if line.split("#", 1)[0].strip()) + "\n"

    def checksum(name):
        return hashlib.md5(normalized(name).encode(), usedforsecurity=False).hexdigest()

    def checksum_file(name):
        return setup.systemd / f"nut-driver@{name}.service.d" / "nut-driver-enumerator-generated-checksum.conf"

    def saved(name):
        prop = "SECTION_CHECKSUM" if name else "SECTION_CHECKSUM_GLOBAL"
        return f"[Service]\nEnvironment='{prop}={checksum(name)}'\n"

    def record_checksums():
        for name in ("", "ups"):
            path = checksum_file(name)
            path.parent.mkdir(exist_ok=True)
            path.write_text(saved(name))

    def reconcile():
        # Native owner performs one restart iff its generated checksums differ.
        # On successful application it reconciles both configuration sections.
        if any(checksum_file(name).read_text() != saved(name) for name in ("", "ups")):
            setup.native_restarts += 1
            if setup.fail_native_driver:
                setup.fail_native_driver = False
                setup.units["nut-driver@ups.service"] = "failed"
                record_checksums()
                return
            values = driver_values((setup.nut / "ups.conf").read_text(), "ups")
            if not setup.reject_new_delays:
                setup.report["ups.delay.shutdown"] = values.get("offdelay", "20")
                setup.report["ups.delay.start"] = values.get("ondelay", "30")
            if not setup.stale_checksum:
                record_checksums()

    setup.native_reconcile = reconcile
    setup.record_checksums = record_checksums
    record_checksums()

    def runner(command, **kwargs):
        if command[0] == "/fixture/nut-driver-enumerator.sh":
            setup.commands.append(tuple(command))
            action = command[1]
            outputs = {"--list-devices": "ups\n",
                       "--list-services": "nut-driver@ups.service\n" +
                           ("nut-driver@other.service\n" if setup.extra_instance else ""),
                       "--get-service-for-device": "nut-driver@ups.service\n"}
            output = normalized(command[2]) if action == "--show-config" else outputs[action]
            return SimpleNamespace(returncode=0, stdout=output, stderr="")
        if command[:2] == ["systemctl", "show"]:
            setup.commands.append(tuple(command))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command == ["systemctl", "stop", apply.ENUMERATOR_PATH] and setup.change_on_pause:
            result = original_runner(command, **kwargs)
            if setup.change_on_pause == "external":
                path = setup.nut / "ups.conf"
                path.write_text(path.read_text().replace("offdelay = 60", "offdelay = 90"))
            else:
                setup.report["ups.status"] = "OB LB FSD"
                setup.flag.write_text("fixture")
            setup.change_on_pause = None
            return result
        if command == ["systemctl", "start", apply.ENUMERATOR_SERVICE]:
            setup.commands.append(tuple(command))
            assert setup.units[apply.ENUMERATOR_PATH] == "inactive"
            reconcile()
            if setup.fail_native_service:
                setup.fail_native_service = False
                setup.units[apply.ENUMERATOR_SERVICE] = "failed"
                return SimpleNamespace(returncode=1, stdout="", stderr="fixture: enum failure")
            setup.units[apply.ENUMERATOR_SERVICE] = "inactive"
            if setup.power_lost_during_apply:
                setup.power_lost_during_apply = False
                setup.report["ups.status"] = "OB LB FSD"
                setup.flag.write_text("fixture")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command == ["systemctl", "start", apply.ENUMERATOR_PATH]:
            setup.commands.append(tuple(command))
            if setup.fail_watcher_start:
                setup.fail_watcher_start -= 1
                return SimpleNamespace(returncode=1, stdout="", stderr="fixture failure")
            setup.units[apply.ENUMERATOR_PATH] = "active"
            # Simulate the next path event: stale checksums would cause
            # the very duplicate restart reported by independent review.
            reconcile()
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command == ["systemctl", "reload", "nut-monitor.service"]:
            setup.commands.append(tuple(command))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if command[0] == "upsc" and setup.units["nut-driver@ups.service"] != "active":
            setup.commands.append(tuple(command))
            return SimpleNamespace(returncode=1, stdout="", stderr="fixture: no driver")
        if command in (["systemctl", "start", "nut-driver@ups.service"],
                       ["systemctl", "restart", "nut-driver@ups.service"]):
            assert setup.units[apply.ENUMERATOR_PATH] == "inactive"
            # Only rollback to the original known-good config may use the
            # direct start/restart recovery path. Never apply new delays here.
            values = driver_values((setup.nut / "ups.conf").read_text(), "ups")
            assert values["offdelay"] == "60" and values["ondelay"] == "120"
            if setup.fail_recovery_start:
                setup.commands.append(tuple(command))
                return SimpleNamespace(returncode=1, stdout="", stderr="fixture: start failed")
            if command[1] == "restart":
                setup.recovery_restarts += 1
            setup.report["ups.delay.shutdown"] = values["offdelay"]
            setup.report["ups.delay.start"] = values["ondelay"]
        return original_runner(command, **kwargs)

    setup.runner = runner
    monkeypatch.setattr(apply, "await_live_ol", lambda name, *, runner: apply.live_ol(name, runner=runner))
    setup.commands.clear()
    return setup


def _request(setup, changes):
    from app.ups_nut_settings import read_files, revision, save_request
    save_request(setup.state, revision(read_files(setup.nut)), changes)


def test_monitor_timing_tuning_preserves_all_other_directives(tuning):
    from app.ups_nut_settings import REQUEST_FILE
    original = _directive_map((tuning.nut / "upsmon.conf").read_text())
    _request(tuning, {"pollfreq": 6, "pollfreqalert": 4, "deadtime": 18, "hostsync": 90})
    tuning.execute("configure")
    applied = _directive_map((tuning.nut / "upsmon.conf").read_text())
    assert applied == {**original, "POLLFREQ": [["6"]], "POLLFREQALERT": [["4"]],
                       "DEADTIME": [["18"]], "HOSTSYNC": [["90"]]}
    assert ("systemctl", "reload", "nut-monitor.service") in tuning.commands
    assert not any(c[1] in ("restart", "stop") for c in tuning.commands if c[0] == "systemctl")
    assert not (tuning.state / REQUEST_FILE).exists()
    with pytest.raises(apply.UpsSetupError, match="fresh"):
        tuning.execute("configure")


def test_active_driver_tuning_explicit_maintenance_and_readback(tuning):
    tuning.execute("activate")
    tuning.commands.clear()
    before_monitor = (tuning.nut / "upsmon.conf").read_bytes()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError, match="явного"):
        tuning.execute("configure")
    assert not any(c[1] in ("stop", "restart") for c in tuning.commands if c[0] == "systemctl")
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    tuning.execute("configure_maintenance")
    assert "offdelay = 120" in (tuning.nut / "ups.conf").read_text()
    assert "ondelay = 180" in (tuning.nut / "ups.conf").read_text()
    assert tuning.report["ups.delay.shutdown"] == "120"
    assert tuning.report["ups.delay.start"] == "180"
    assert (tuning.nut / "upsmon.conf").read_bytes() == before_monitor
    assert tuning.units["nut-monitor.service"] == tuning.units["nut-driver-enumerator.path"] == "active"
    assert ("systemctl", "stop", "nut-monitor.service") not in tuning.commands
    assert ("systemctl", "start", apply.ENUMERATOR_SERVICE) in tuning.commands
    assert tuning.native_restarts == 1
    tuning.native_reconcile()
    assert tuning.native_restarts == 1
    assert ("systemctl", "restart", "nut-driver@ups.service") not in tuning.commands


def test_failed_delay_readback_restores_prior_file_and_watcher(tuning):
    tuning.execute("activate")
    tuning.reject_new_delays = True
    tuning.commands.clear()
    old = (tuning.nut / "ups.conf").read_bytes()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("configure_maintenance")
    assert (tuning.nut / "ups.conf").read_bytes() == old
    assert tuning.units["nut-monitor.service"] == tuning.units["nut-driver-enumerator.path"] == "active"
    assert ("systemctl", "stop", "nut-monitor.service") not in tuning.commands
    assert tuning.native_restarts == 2
    tuning.native_reconcile()
    assert tuning.native_restarts == 2


def test_watcher_restore_failure_rolls_back_before_reporting_failure(tuning):
    tuning.execute("activate")
    tuning.fail_watcher_start = 1
    old = (tuning.nut / "ups.conf").read_bytes()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("configure_maintenance")
    assert (tuning.nut / "ups.conf").read_bytes() == old
    assert tuning.report["ups.delay.shutdown"] == "60"
    assert tuning.units[apply.ENUMERATOR_PATH] == "active"
    assert tuning.units["nut-monitor.service"] == "active"
    assert tuning.native_restarts == 2


def test_native_stale_checksum_cannot_report_success_or_repeat_restart(tuning):
    tuning.execute("activate")
    tuning.stale_checksum = True
    old = (tuning.nut / "ups.conf").read_bytes()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("configure_maintenance")
    assert (tuning.nut / "ups.conf").read_bytes() == old
    assert tuning.native_restarts == 1
    assert tuning.recovery_restarts == 1
    assert tuning.report["ups.delay.shutdown"] == "60"
    assert tuning.report["ups.delay.start"] == "120"
    assert tuning.units[apply.ENUMERATOR_PATH] == "active"
    assert tuning.units["nut-monitor.service"] == "active"
    tuning.native_reconcile()
    assert tuning.native_restarts == 1


@pytest.mark.parametrize("recoverable", [True, False])
def test_failed_native_driver_recovers_telemetry_before_rearming_watcher(tuning, recoverable):
    tuning.execute("activate")
    tuning.fail_native_driver = True
    tuning.fail_recovery_start = not recoverable
    old = (tuning.nut / "ups.conf").read_bytes()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("configure_maintenance")
    assert (tuning.nut / "ups.conf").read_bytes() == old
    assert tuning.units["nut-monitor.service"] == "active"
    assert ("systemctl", "start", "nut-driver@ups.service") in tuning.commands
    if recoverable:
        assert tuning.units["nut-driver@ups.service"] == "active"
        assert tuning.report["ups.delay.shutdown"] == "60"
        assert tuning.units[apply.ENUMERATOR_PATH] == "active"
    else:
        assert tuning.units["nut-driver@ups.service"] == "failed"
        assert tuning.units[apply.ENUMERATOR_PATH] == "inactive"


@pytest.mark.parametrize("case", ["stale", "invalid-delay", "invalid-timing", "unknown-field", "unsafe", "enumerator-busy", "extra-instance", "stale-native-checksum", "custom-dropin"])
def test_tuning_rejects_unsafe_or_stale_request_without_config_writes(tuning, case):
    from app.ups_nut_settings import REQUEST_FILE
    changes = {"offdelay": 120, "ondelay": 180}
    if case == "invalid-delay":
        changes = {"offdelay": 61, "ondelay": 120}
    elif case == "invalid-timing":
        changes = {"pollfreq": 30, "deadtime": 15}
    elif case == "unknown-field":
        changes = {"powerdownflag": 1}
    _request(tuning, changes)
    if case == "stale":
        path = tuning.nut / "ups.conf"
        path.write_text(path.read_text() + "# external edit\n")
    elif case == "unsafe":
        tuning.report["ups.status"] = "OB"
    elif case == "enumerator-busy":
        tuning.units["nut-driver-enumerator.service"] = "active"
    elif case == "extra-instance":
        tuning.extra_instance = True
    elif case == "stale-native-checksum":
        path = tuning.systemd / "nut-driver@ups.service.d" / "nut-driver-enumerator-generated-checksum.conf"
        path.write_text("[Service]\nEnvironment='SECTION_CHECKSUM=" + "0" * 32 + "'\n")
    elif case == "custom-dropin":
        path = tuning.systemd / "nut-driver@ups.service.d" / "operator.conf"
        path.write_text("[Service]\nNice=5\n")
    before = {key: (tuning.nut / key).read_bytes() for key in tuning.original}
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("configure_maintenance")
    assert {key: (tuning.nut / key).read_bytes() for key in tuning.original} == before
    assert tuning.units["nut-monitor.service"] == "active"
    assert tuning.units["nut-driver-enumerator.path"] == "active"
    assert ("systemctl", "restart", "nut-driver@ups.service") not in tuning.commands
    # A request rejected before the root guard consumes it is not replayed
    # by the manager; the root side also checks boot/expiry/revision.
    if case != "unsafe":
        assert not (tuning.state / REQUEST_FILE).exists()


@pytest.mark.parametrize("directive", ["offdelay = 90", "vendorid = 051d", "ignorelb"])
def test_activation_refuses_changed_disk_config_even_if_old_driver_still_reports_ok(setup, directive):
    setup.prepare_monitor()
    path = setup.nut / "ups.conf"
    text = path.read_text()
    if directive.startswith("offdelay"):
        text = text.replace("offdelay = 60", directive)
    elif directive.startswith("vendorid"):
        text = text.replace("vendorid = 0764", directive)
    else:
        text += "    ignorelb\n"
    path.write_text(text)
    with pytest.raises(apply.UpsSetupError):
        setup.execute("activate")
    assert "POWERDOWNFLAG" not in (setup.nut / "upsmon.conf").read_text()


def test_package_hook_requires_matching_manifest_and_native_gate(tmp_path):
    import hashlib
    rel = "usr/lib/systemd/system-shutdown/nutshutdown"
    hook = tmp_path / rel
    hook.parent.mkdir(parents=True)
    data = b"#!/bin/sh\nif /usr/sbin/upsmon -K >/dev/null 2>&1; then\n    /usr/sbin/upsdrvctl shutdown\nfi\n"
    hook.write_bytes(data)
    hook.chmod(0o755)
    manifest = tmp_path / "var/lib/dpkg/info/nut-server.md5sums"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(hashlib.md5(data, usedforsecurity=False).hexdigest() + "  " + rel + "\n")
    assert apply._native_powerdown_hook(tmp_path, which=lambda cmd: cmd)
    hook.write_bytes(b"#!/bin/sh\n# upsmon -K\n/usr/sbin/upsdrvctl shutdown\n")
    assert not apply._native_powerdown_hook(tmp_path, which=lambda cmd: cmd)


def test_snapshot_reads_actual_local_files_not_stale_selection_or_draft(tuning):
    from app.ups_setup import setup_snapshot
    from app.ups_nut import parse_upsc_output
    from app.ups_policy_preflight import UpsPolicyPreflight, PreflightCheck
    # Retained commissioning driver selection must not override the config.
    StateStore(tuning.state / "ups_setup_driver.json").save({"driver": "blazer_usb"})
    path = tuning.nut / "ups.conf"
    path.write_text(path.read_text().replace("ondelay = 120\n", ""))
    snap = setup_snapshot(load_config(tuning.app), state_dir=tuning.state,
                          nut_dir=tuning.nut, sysfs_root=tuning.usb,
                          which=lambda cmd: cmd, runner=tuning.runner,
                          ups_reader=lambda cfg: parse_upsc_output("".join(
                              f"{k}: {v}\n" for k,v in tuning.report.items())),
                          preflight=lambda cfg: UpsPolicyPreflight("Blocked",False,(
                              PreflightCheck("primary_role",True,""),
                              PreflightCheck("nut_primary_role",True,""),
                              PreflightCheck("credentials_consistent",True,""),
                              PreflightCheck("monitor_active",True,""),
                              PreflightCheck("shutdown_enabled",False,""),
                          ),100))
    assert snap["configured"]["offdelay"] == 60
    assert snap["configured"]["ondelay"] is None
    assert snap["actual"]["ondelay"] == 120
    assert snap["driver"]["selected"] == "usbhid-ups"
    assert set(snap["editable"]) >= {"offdelay","ondelay","hostsync"}
    assert load_config(tuning.app).ups.command_password not in str(snap)


def test_permanent_watcher_restore_failure_is_not_success(tuning):
    tuning.execute("activate")
    tuning.fail_watcher_start = 2
    old = (tuning.nut / "ups.conf").read_bytes()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError, match="восстановление не подтверждено"):
        tuning.execute("configure_maintenance")
    assert (tuning.nut / "ups.conf").read_bytes() == old
    assert tuning.report["ups.delay.shutdown"] == "60"
    assert tuning.units[apply.ENUMERATOR_PATH] == "inactive"
    assert tuning.units["nut-monitor.service"] == "active"
    assert tuning.native_restarts == 2
    assert not any(c[:2] == ("systemctl", "disable") for c in tuning.commands)


def test_failed_enumerator_unit_can_recover_from_previous_configuration(tuning):
    tuning.execute("activate")
    tuning.fail_native_service = True
    tuning.fail_native_driver = True
    before = (tuning.nut / "ups.conf").read_bytes()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("configure_maintenance")
    assert (tuning.nut / "ups.conf").read_bytes() == before
    assert tuning.report["ups.delay.shutdown"] == "60"
    assert tuning.units[apply.ENUMERATOR_SERVICE] == "inactive"
    assert tuning.units[apply.ENUMERATOR_PATH] == "active"
    assert tuning.units["nut-monitor.service"] == "active"


def test_committed_shutdown_during_apply_blocks_further_config_changes(tuning):
    tuning.execute("activate")
    tuning.power_lost_during_apply = True
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError, match="восстановление не подтверждено"):
        tuning.execute("configure_maintenance")
    assert "offdelay = 120" in (tuning.nut / "ups.conf").read_text()
    assert tuning.flag.exists()
    assert tuning.native_restarts == 1
    assert tuning.recovery_restarts == 0
    assert tuning.units[apply.ENUMERATOR_PATH] == "inactive"
    assert tuning.units["nut-monitor.service"] == "active"


@pytest.mark.parametrize("event", ["external", "unsafe"])
def test_prewrite_abort_does_not_rearm_watcher_on_changed_config_or_power(tuning, event):
    tuning.execute("activate")
    tuning.change_on_pause = event
    original = (tuning.nut / "ups.conf").read_text()
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(apply.UpsSetupError, match="восстановление не подтверждено"):
        tuning.execute("configure_maintenance")
    expected = original.replace("offdelay = 60", "offdelay = 90") if event == "external" else original
    assert (tuning.nut / "ups.conf").read_text() == expected
    assert tuning.units[apply.ENUMERATOR_PATH] == "inactive"
    assert tuning.units["nut-monitor.service"] == "active"
    assert tuning.native_restarts == tuning.recovery_restarts == 0
    assert ("systemctl", "start", apply.ENUMERATOR_PATH) not in tuning.commands


def test_safe_prewrite_abort_restores_original_watcher_without_restart(tuning, monkeypatch):
    tuning.execute("activate")
    before = (tuning.nut / "ups.conf").read_bytes()
    def failed_backup(*args, **kwargs):
        raise OSError("fixture: backup failed before writing")
    monkeypatch.setattr(apply, "_backup_and_write", failed_backup)
    _request(tuning, {"offdelay": 120, "ondelay": 180})
    with pytest.raises(OSError, match="backup failed"):
        tuning.execute("configure_maintenance")
    assert (tuning.nut / "ups.conf").read_bytes() == before
    assert tuning.units[apply.ENUMERATOR_PATH] == "active"
    assert tuning.units["nut-monitor.service"] == "active"
    assert tuning.native_restarts == tuning.recovery_restarts == 0


def legacy_without_flag(setup):
    path = setup.nut / "upsmon.conf"
    path.write_text(path.read_text().replace('SHUTDOWNCMD "/bin/true"', 'SHUTDOWNCMD "/sbin/shutdown -h now"'))
    return path


def test_repair_missing_usb_settings_then_explicitly_restore_flag(tuning):
    mon = legacy_without_flag(tuning)
    original_mon = mon.read_bytes()
    path = tuning.nut / "ups.conf"
    original = "\n".join(line for line in path.read_text().splitlines()
                         if not any(line.strip().startswith(key + " ") for key in
                                    ("vendorid", "productid", "serial", "offdelay", "ondelay"))) + "\n"
    path.write_text(original)
    tuning.report["ups.delay.shutdown"] = "20"
    tuning.report["ups.delay.start"] = "30"
    tuning.record_checksums()
    from app.ups_setup import setup_snapshot
    from app.ups_nut import parse_upsc_output
    from app.ups_policy_preflight import UpsPolicyPreflight, PreflightCheck
    def snapshot():
        return setup_snapshot(load_config(tuning.app), state_dir=tuning.state,
                              nut_dir=tuning.nut, sysfs_root=tuning.usb,
                              which=lambda cmd: cmd, runner=tuning.runner,
                              ups_reader=lambda cfg: parse_upsc_output("".join(
                                  f"{key}: {value}\n" for key, value in tuning.report.items())),
                              preflight=lambda cfg: UpsPolicyPreflight("Ready", True, tuple(
                                  PreflightCheck(key, True, "") for key in (
                                      "primary_role", "nut_primary_role", "credentials_consistent",
                                      "monitor_active", "shutdown_enabled", "helper_secure")), 100))
    before = snapshot()
    assert before["actions"]["repair_driver"]
    assert before["repair_missing"]["offdelay"] == "60"
    assert not before["actions"]["activate"]
    # A flag cannot be activated with missing driver selectors or delays.
    _request(tuning, {})
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("activate")
    assert mon.read_bytes() == original_mon
    _request(tuning, {"vendorid": "0764", "productid": "0601", "serial": "TEST[.]001",
                      "offdelay": "60", "ondelay": "120"})
    tuning.execute("repair_driver")
    assert path.read_text().startswith(original)
    assert "vendorid = 0764" in path.read_text()
    assert "productid = 0601" in path.read_text()
    assert 'serial = "TEST[.]001"' in path.read_text()
    assert tuning.report["ups.delay.shutdown"] == "60"
    assert tuning.report["ups.delay.start"] == "120"
    assert mon.read_bytes() == original_mon
    assert tuning.native_restarts == 1
    assert ("systemctl", "restart", "nut-monitor.service") not in tuning.commands
    after = snapshot()
    assert not after["actions"]["repair_driver"]
    assert after["actions"]["activate"] and after["flag_repair"]
    _request(tuning, {})
    tuning.execute("activate")
    assert mon.read_bytes().startswith(original_mon)
    assert _directive_map(mon.read_text())["POWERDOWNFLAG"] == [[str(tuning.flag)]]
    assert not tuning.flag.exists()
    assert tuning.native_restarts == 1
    assert tuning.units["nut-monitor.service"] == "active"


@pytest.mark.parametrize("case", ["wrong-id", "stale-request", "unsafe", "arbitrary-setting", "no-hook"])
def test_legacy_repair_preserves_existing_configuration_when_blocked(tuning, monkeypatch, case):
    mon = legacy_without_flag(tuning)
    path = tuning.nut / "ups.conf"
    if case == "wrong-id":
        path.write_text(path.read_text().replace("vendorid = 0764", "vendorid = 051d"))
        tuning.record_checksums()
    _request(tuning, {"offdelay": 120} if case == "arbitrary-setting" else {})
    if case == "stale-request":
        path.write_text(path.read_text() + "# external edit\n")
    if case == "unsafe":
        tuning.report["ups.status"] = "OB"
    if case == "no-hook":
        monkeypatch.setattr(apply, "_native_powerdown_hook", lambda: False)
    before = (path.read_bytes(), mon.read_bytes())
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("activate" if case == "no-hook" else "repair_driver")
    assert (path.read_bytes(), mon.read_bytes()) == before
    assert tuning.native_restarts == 0


def test_active_flag_repair_rolls_back_on_monitor_restart_failure(tuning):
    mon = legacy_without_flag(tuning)
    before = mon.read_bytes()
    tuning.fail_restart = True
    _request(tuning, {})
    with pytest.raises(apply.UpsSetupError):
        tuning.execute("activate")
    assert mon.read_bytes() == before
    assert tuning.units["nut-monitor.service"] == "active"
    assert tuning.native_restarts == 0
    assert not tuning.flag.exists()
