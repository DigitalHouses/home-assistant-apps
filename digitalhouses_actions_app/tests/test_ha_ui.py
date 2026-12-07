"""Static safety and structure contract for pilot UI."""
from pathlib import Path
import unittest
import yaml

ROOT=Path(__file__).resolve().parents[1]
VIEW=ROOT/"dashboards/ru/actions.yaml"


class UIContract(unittest.TestCase):
    def test_all_cards_valid_yaml_and_do_not_use_tojson(self):
        text = VIEW.read_text(encoding="utf-8")
        self.assertNotIn("tojson", text)
        view = yaml.safe_load(text)
        for section in view["sections"]:
            for card in section["cards"]:
                self.assertIsInstance(card, dict)
                self.assertIn("type", card)

    def test_unified_card_uses_real_runtime_and_supervisor_operations(self):
        card=yaml.safe_load(VIEW.read_text())["sections"][0]["cards"][0]
        self.assertEqual(card["type"],"vertical-stack")
        status, chips = card["cards"]
        self.assertEqual(status["type"],"custom:button-card")
        self.assertEqual(status["tap_action"]["action"],"none")
        self.assertEqual(status["entity"],"sensor.dh_actions_app_card")
        self.assertIn("performance.now()",status["label"])
        self.assertIn("1000",status["update_timer"])
        self.assertIn("sensor.dh_actions_app_problems",status["triggers_update"])
        self.assertIn("Нет связи",status["label"])
        self.assertIn("in_progress",status["label"])
        self.assertEqual(chips["type"],"custom:mushroom-chips-card")
        refresh,install,restart=chips["chips"]
        self.assertEqual(refresh["tap_action"]["target"]["entity_id"],
                         "button.dh_actions_app_refresh")
        self.assertEqual(install["type"],"conditional")
        self.assertEqual(install["conditions"][0],{
            "entity":"update.digitalhouses_actions_app_update","state":"on"})
        self.assertEqual(install["chip"]["tap_action"]["perform_action"],"update.install")
        self.assertEqual(install["chip"]["tap_action"]["data"]["backup"],True)
        self.assertEqual(restart["tap_action"]["perform_action"],"hassio.app_restart")
        self.assertEqual(restart["tap_action"]["data"]["app"],
                         "8133339d_digitalhouses_actions_app")
        for chip in (install["chip"],restart):
            self.assertIn("confirmation",chip["tap_action"])
        self.assertNotIn("button.dh_actions_app_check_updates",str(card))
        self.assertNotIn("button.dh_actions_app_scan",str(card))

    def test_diagnostics_use_real_action_states_and_tree_options(self):
        view = yaml.safe_load(VIEW.read_text())
        action = view["sections"][0]["cards"][4]["content"]
        for status in ("sent","partial","skipped","queued","error"):
            self.assertIn("status == '"+status+"'",action)
        self.assertIn("не физическое переключение",action)
        self.assertNotIn("Команда принята Home Assistant.",action)
        tree = view["sections"][1]["cards"][1]["content"]
        for keyword in ("bind.target_data.get(target", "settings.rgb_color",
                        "settings.brightness_pct", "settings.transition"):
            self.assertIn(keyword,tree)
        self.assertIn("<pre>",tree)
        self.assertNotIn("tojson",tree)

    def test_control_card_uses_real_refresh_and_supervisor_restart(self):
        ui=yaml.safe_load(VIEW.read_text(encoding="utf-8"))["sections"][0]["cards"][0]
        body=str(ui)
        self.assertNotIn("button.dh_actions_app_scan",body)
        self.assertIn("hassio.app_restart",body)
        self.assertIn("confirmation",body)
        self.assertIn("button.dh_actions_app_refresh",body)


if __name__=="__main__":
    unittest.main()
