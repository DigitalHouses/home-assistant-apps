from pathlib import Path

from app.collectors.cpu_power import CpuPackagePower


def domain(root, index=0, *, name=None, energy=1000000, maximum=1000000000, driver="intel"):
    path = root / "class/powercap" / f"{driver}-rapl:{index}"
    path.mkdir(parents=True, exist_ok=True)
    for key, value in (("name", name or f"package-{index}"), ("energy_uj", energy),
                       ("max_energy_range_uj", maximum)):
        (path / key).write_text(str(value))
    return path


def test_package_power_baseline_sum_and_exclude_subdomains(tmp_path):
    now = [0.0]
    a = domain(tmp_path)
    b = domain(tmp_path, 1)
    domain(tmp_path, "0:0", name="core")
    domain(tmp_path, 2, name="psys")
    reader = CpuPackagePower(tmp_path, monotonic=lambda: now[0])
    assert reader.sample() is None
    now[0] = 10
    (a / "energy_uj").write_text("41000000")
    (b / "energy_uj").write_text("21000000")
    assert reader.sample() == 6.0


def test_wrap_and_reset_rebaseline(tmp_path):
    now = [0]
    a = domain(tmp_path, energy=990000000)
    reader = CpuPackagePower(tmp_path, monotonic=lambda: now[0])
    assert reader.sample() is None
    now[0] = 10
    (a / "energy_uj").write_text("30000000")
    assert reader.sample() == 4
    now[0] = 20
    (a / "energy_uj").write_text("1000000")
    assert reader.sample() is None
    now[0] = 30
    (a / "energy_uj").write_text("21000000")
    assert reader.sample() == 2


def test_missing_invalid_long_gap_and_topology_change(tmp_path):
    now = [0]
    reader = CpuPackagePower(tmp_path, monotonic=lambda: now[0])
    assert reader.sample() is None
    a = domain(tmp_path)
    assert reader.sample() is None
    now[0] = 10
    (a / "energy_uj").write_text("bad")
    assert reader.sample() is None
    now[0] = 20
    (a / "energy_uj").write_text("21000000")
    assert reader.sample() is None
    now[0] = 100
    assert reader.sample() is None
    now[0] = 110
    b = domain(tmp_path, 1)
    assert reader.sample() is None
    now[0] = 120
    (b / "energy_uj").unlink()
    assert reader.sample() is None


def test_duplicate_package_domain_unavailable(tmp_path):
    domain(tmp_path)
    domain(tmp_path, driver="amd")
    reader = CpuPackagePower(tmp_path)
    assert reader.sample() is None
    assert reader.previous is None


def test_power_discovery_recorder_and_dashboard():
    from test_canonical_pve_discovery import _payload
    c = _payload()["components"]["cpu_package_power"]
    assert c["default_entity_id"] == "sensor.dh_pve_agent_cpu_package_power"
    assert c["unit_of_measurement"] == "W"
    assert c["device_class"] == "power" and c["state_class"] == "measurement"
    assert c["state_topic"].endswith("/state/cpu")
    assert any("package_power_w" in a.get("value_template", "") for a in c["availability"])
    root = Path(__file__).parents[1]
    for file in (root/"packages/common/dh_pve_agent_package.yaml",
                 root/"dashboards/ru/10_pve_proxmox.yaml",
                 root/"dashboards/en/10_pve_proxmox.yaml"):
        assert "sensor.dh_pve_agent_cpu_package_power" in file.read_text()


def test_grouped_power_availability_and_average():
    from app.presentation_pve import PvePresentationRouter
    from app.presentation import ProfileWindows
    from test_pve_presentation import subsystem
    router = PvePresentationRouter(windows=ProfileWindows(normal_seconds=20, detail_seconds=20))
    def sample(now, power):
        rows = router.route({"cpu": subsystem({"usage_percent": 12, "temperature_c": 60,
                             "package_power_w": power})}, selected=("cpu",), now=now,
                            collected_at="2026-11-30T12:00:00+05:00", last_refresh=None)
        return [r.payload["subsystems"]["cpu"]["data"] for r in rows if r.group == "cpu"]
    assert sample(0, None)[0]["package_power_w"] is None
    assert sample(10, 4)[0]["package_power_w"] == 4
    assert sample(20, 6)[0]["package_power_w"] == 5
    assert sample(30, None)[0]["package_power_w"] is None
