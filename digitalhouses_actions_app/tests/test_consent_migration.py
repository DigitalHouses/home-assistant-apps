from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from actions.consent import authorize
from actions.event_log import EventLog

class ConsentMigrationTests(TestCase):
    def test_fresh_install_single_native_option(self):
        with TemporaryDirectory() as td:
            data=Path(td)
            supervisor=Mock()
            self.assertEqual(authorize({"telemetry_enabled":False},supervisor,data),(False,False))
            self.assertEqual(list(data.iterdir()),[])
            self.assertEqual(authorize({"telemetry_enabled":True},supervisor,data),(True,True))
            self.assertEqual(authorize({"telemetry_enabled":True},supervisor,data),(True,True))
            self.assertEqual(authorize({"telemetry_enabled":False},supervisor,data),(False,False))
            supervisor.assert_not_called()

    def test_upgrade_clears_old_consent_once_preserving_history_and_other_settings(self):
        with TemporaryDirectory() as td:
            data=Path(td)
            identity=data/"telemetry.json"
            identity.write_text("old identity")
            ledger=EventLog(data/"actions_log.sqlite3")
            ledger.press("z2m","button","single",["light.room"])
            ledger.close()
            supervisor=Mock()
            supervisor.read.side_effect=[{"telemetry_enabled":True,"auto_day_night":True},{"telemetry_enabled":False,"auto_day_night":True}]
            self.assertEqual(authorize({"telemetry_enabled":True},lambda:supervisor,data),(False,False))
            supervisor.write.assert_called_once_with({"telemetry_enabled":False,"auto_day_night":True})
            self.assertEqual(authorize({"telemetry_enabled":False},lambda:supervisor,data),(False,False))
            self.assertEqual(authorize({"telemetry_enabled":True},lambda:supervisor,data),(True,True))
            self.assertEqual(identity.read_text(),"old identity")
            ledger=EventLog(data/"actions_log.sqlite3")
            try:self.assertEqual(len(ledger.snapshot()["rows"]),1)
            finally:ledger.close()

    def test_legacy_false_and_storage_failure(self):
        with TemporaryDirectory() as td:
            data=Path(td); (data/"bindings.json").write_text("{}")
            supervisor=Mock(); supervisor.read.return_value={"telemetry_enabled":False}
            self.assertEqual(authorize({"telemetry_enabled":False},lambda:supervisor,data),(False,False))
            supervisor.write.assert_not_called()
            self.assertEqual(authorize({"telemetry_enabled":True},lambda:supervisor,data),(True,True))
        with TemporaryDirectory() as td:
            data=Path(td); (data/"actions_log.sqlite3").write_text("corrupt")
            self.assertEqual(authorize({"telemetry_enabled":True},Mock(),data),(True,False))
            self.assertEqual(authorize({"telemetry_enabled":False},Mock(),data),(False,False))
            self.assertEqual((data/"actions_log.sqlite3").read_text(),"corrupt")

    def test_failed_reset_never_authorizes(self):
        with TemporaryDirectory() as td:
            data=Path(td); (data/"bindings.json").write_text("{}")
            supervisor=Mock(); supervisor.read.return_value={"telemetry_enabled":True}
            supervisor.write.side_effect=OSError("offline")
            self.assertEqual(authorize({"telemetry_enabled":True},lambda:supervisor,data),(True,False))
            self.assertEqual(authorize({"telemetry_enabled":True},lambda:supervisor,data),(True,False))
