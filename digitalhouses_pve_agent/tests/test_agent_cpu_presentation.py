from app.agent_cpu_presentation import AgentCpuPresentation
from app.agent_process_cpu import AgentProcessCpu
from app.presentation import PublicationProfile
from app.presentation_policy import agent_cpu_profile_selector


def test_normal_average_and_15_minute_cadence():
    p = AgentCpuPresentation()
    rows = []
    def publish(payload):
        rows.append(payload)
        return True
    for now in range(10, 1811, 10):
        value = 1.0 if now % 20 == 0 else 2.0
        p.observe({"usage_percent": value, "overloaded": False},
                  now=now, connected=True, publish=publish)
    assert p.profile is PublicationProfile.NORMAL
    assert len(rows) == 2  # startup + first average; unchanged second average suppressed
    assert rows[0]["usage_percent"] == 2
    assert rows[1]["usage_percent"] == 1.5


def test_detail_five_minute_window_and_hysteresis():
    p = AgentCpuPresentation()
    rows = []
    def observe(now, usage):
        return p.observe({"usage_percent": usage, "overloaded": False},
                         now=now, connected=True,
                         publish=lambda payload: rows.append(payload) or True)
    observe(0, 1)
    for now in range(10, 81, 10):
        observe(now, 8)
    assert p.profile is PublicationProfile.DETAIL
    count = len(rows)
    for now in range(90, 381, 10):
        observe(now, 4)
    assert p.profile is PublicationProfile.DETAIL
    assert len(rows) == count + 1
    assert 4 <= rows[-1]["usage_percent"] < 8
    for now in range(390, 481, 10):
        observe(now, 2)
    assert p.profile is PublicationProfile.NORMAL


def test_threshold_edges_and_other_resource_defaults_unchanged():
    selector = agent_cpu_profile_selector()
    for now, value, expected in ((0, 5, "normal"), (70, 5.01, "detail"),
                                 (140, 3, "detail"), (210, 4, "detail"),
                                 (280, 2.99, "normal")):
        assert selector.observe(now=now, metrics={"usage": value}).profile.value == expected


def test_unavailable_does_not_publish_old_average_and_recovery_resets_bucket():
    p = AgentCpuPresentation()
    rows = []
    def observe(now, usage):
        p.observe({"usage_percent": usage, "overloaded": False if usage is not None else None,
                   "measurement_scope": "service_cgroup_v2"},
                  now=now, connected=True, publish=lambda payload: rows.append(payload) or True)
    observe(0, 1)
    observe(10, 2)
    observe(20, None)
    assert rows[-1]["usage_percent"] is None and rows[-1]["overloaded"] is None
    observe(30, None)
    assert len(rows) == 2
    observe(40, 4)
    assert rows[-1]["usage_percent"] == 4
    assert rows[-1]["measurement_scope"] == "service_cgroup_v2"


def test_offline_reconnect_and_failed_publish_coalesced_without_replay():
    p = AgentCpuPresentation()
    rows = []
    def publish(payload):
        rows.append(payload)
        return True
    def observe(now, usage, connected=True, fn=publish):
        return p.observe({"usage_percent": usage, "overloaded": False}, now=now,
                         connected=connected, publish=fn)
    observe(0, 1)
    for now in range(10, 101, 10):
        observe(now, 2, connected=False)
    assert len(rows) == 1
    assert observe(110, 2)
    assert len(rows) == 2
    p.request_refresh()
    assert not observe(120, 3, fn=lambda payload: False)
    assert observe(130, 3)
    assert rows[-1]["usage_percent"] == 3
    assert not observe(140, 3)
    assert len(rows) == 3


def test_overload_edges_use_raw_samples_and_publish_without_waiting():
    cpu = AgentProcessCpu()
    p = AgentCpuPresentation()
    rows = []
    cpu.observe(now=0, cpu_time=0)
    for now in range(10, 311, 10):
        cpu.observe(now=now, cpu_time=now * .81)
        p.observe(cpu.snapshot(), now=now, connected=True,
                  publish=lambda payload: rows.append((now, payload)) or True)
    assert rows[-1][0] == 310 and rows[-1][1]["overloaded"] is True
    accumulated = 310 * .81
    for now in range(320, 441, 10):
        accumulated += 3
        cpu.observe(now=now, cpu_time=accumulated)
        p.observe(cpu.snapshot(), now=now, connected=True,
                  publish=lambda payload: rows.append((now, payload)) or True)
    assert rows[-1][0] == 440 and rows[-1][1]["overloaded"] is False
    assert p.profile is PublicationProfile.DETAIL
