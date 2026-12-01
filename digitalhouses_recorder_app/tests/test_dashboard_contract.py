"""Product-owned Recorder dashboard presentation regression."""
import unittest
from pathlib import Path


class DashboardContractTests(unittest.TestCase):
    def test_dashboard_contract(self):
        app = Path(__file__).resolve().parents[1]
        dashboard = (
            app / "dashboards/ru/10_recorder.yaml"
        ).read_text(encoding="utf-8")
        for retired_entity_id in (
            "sensor.dh_recorder_app_db_records_per_hour",
            "sensor.dh_recorder_app_db_previous_hour_records",
            "sensor.dh_recorder_app_db_yesterday_records",
        ):
            if retired_entity_id in dashboard:
                self.fail(
                    "Recorder App dashboard must not reference retired entity "
                    f"{retired_entity_id}"
                )
        for live_entity_id in (
            "sensor.dh_recorder_app_db_current_hour_records",
            "sensor.dh_recorder_app_db_today_records",
        ):
            if live_entity_id not in dashboard:
                self.fail(
                    "Recorder App dashboard missing live period sensor "
                    f"{live_entity_id}"
                )
        if dashboard.count("aggregate_func: delta") < 2:
            self.fail(
                "Recorder App dashboard must use delta aggregation "
                "for hourly and daily activity"
            )

        for required_card_text in (
            "sensor.dh_recorder_app_card",
            "sensor.dh_recorder_app_latest_version",
            "binary_sensor.dh_recorder_app_update_available",
            "button.dh_recorder_app_db_refresh",
            "button.dh_recorder_app_check_updates",
            "update.digitalhouses_recorder_app_update",
            "perform_action: update.install",
            "backup: true",
            "perform_action: hassio.app_restart",
            "app: 8133339d_digitalhouses_recorder_app",
        ):
            if required_card_text not in dashboard:
                self.fail(
                    "Recorder App dashboard missing compact-card "
                    f"contract {required_card_text!r}"
                )
