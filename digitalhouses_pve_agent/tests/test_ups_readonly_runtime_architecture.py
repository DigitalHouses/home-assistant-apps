from pathlib import Path

from app.ups_shutdown_policy import parse_shutdown_policy


def test_legacy_nut_timer_is_observed_read_only_when_present():
    policy = parse_shutdown_policy(
        """MONITOR ups@127.0.0.1 1 user password primary
SHUTDOWNCMD \"/sbin/shutdown -h now\"
""",
        """CMDSCRIPT /opt/digitalhouses/digitalhouses_pve_agent/bin/digitalhouses-pve-agent-ups-policy-cmd
AT ONBATT * START-TIMER dh-pve-ups-shutdown 1800
AT ONLINE * CANCEL-TIMER dh-pve-ups-shutdown
""",
        ups_conf_text="""[ups]
driver = usbhid-ups
ondelay = 120
offdelay = 60
""",
        ups_name="ups",
        monitor_active=True,
        guest_shutdown_budget_seconds=280,
    )

    assert policy.on_battery_delay_minutes == 30
    assert policy.power_restore_delay_seconds == 120
    assert policy.guest_shutdown_budget_seconds == 280


def test_main_has_no_legacy_timer_commissioning_writer_surface():
    text = (Path(__file__).resolve().parents[1] / "app/main.py").read_text(encoding="utf-8")

    assert "ups_commission" not in text
    assert '"--ups-policy-commission"' not in text
    assert '"--on-battery-delay-minutes"' not in text
    assert '"--power-restore-delay-seconds"' not in text
    assert "policy_applier=build_ups_policy_applier" not in text
