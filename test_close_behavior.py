import tempfile, unittest
from pathlib import Path
from unittest.mock import Mock
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from config_store import normalize_config

class CloseBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.bridge=Bridge(data_dir=self.path,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        self.bridge._tray=Mock(); self.bridge._tray.hide.return_value={"ok":True,"background":True}; self.bridge._tray.exit.return_value={"ok":True}

    def test_default_asks_without_hiding_or_exiting(self):
        b=self.bridge; self.assertEqual(b.close_window(),{"ok":True,"choose":True,"busy":False})
        b._tray.hide.assert_not_called();b._tray.exit.assert_not_called()

    def test_minimize_remember_persists_when_busy(self):
        b=self.bridge;b._running=True
        self.assertTrue(b.close_window("tray",True)["background"])
        b._tray.hide.assert_called_once();self.assertTrue(b._running)
        other=Bridge(data_dir=self.path,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        self.assertEqual(other._config["general"]["close_behavior"],"tray")
        b._running=False;self.assertTrue(b.close_window()["background"])

    def test_busy_exit_never_persists_or_stops_task(self):
        b=self.bridge;b._running=True
        self.assertFalse(b.close_window("exit",True)["ok"])
        self.assertEqual(b._config["general"]["close_behavior"],"ask")
        b._tray.exit.assert_not_called();self.assertTrue(b._running)
        b._running=False;self.assertTrue(b.save_preferences({"general":{"close_behavior":"exit"}})["ok"])
        b._running=True;self.assertEqual(b.close_window(),{"ok":True,"choose":True,"busy":True})

    def test_exit_and_explicit_updater_bypass(self):
        b=self.bridge;self.assertTrue(b.close_window("exit",True)["ok"]);b._tray.exit.assert_called_once()
        self.assertEqual(b._config["general"]["close_behavior"],"exit")
        self.assertTrue(b.save_preferences({"general":{"close_behavior":"ask"}})["ok"])
        self.assertTrue(b.exit_window()["ok"]);self.assertEqual(b._tray.exit.call_count,2)

    def test_native_and_tray_exit_only_request_renderer_barrier(self):
        b=self.bridge
        self.assertTrue(b.save_preferences({"general":{"close_behavior":"exit"}})["ok"])
        b.native_close_requested()
        self.assertIn({"kind":"close_request","value":{"action":None}},b.poll())
        b._tray.exit.assert_not_called()
        b.native_close_requested("exit")
        self.assertIn({"kind":"close_request","value":{"action":"exit"}},b.poll())
        b._tray.exit.assert_not_called()
        b.native_close_requested("tray")
        self.assertIn({"kind":"close_request","value":{"action":"tray"}},b.poll())
        b._tray.hide.assert_not_called()

    def test_invalid_and_native_event(self):
        b=self.bridge;self.assertFalse(b.close_window("bad")["ok"])
        b.native_close_requested();self.assertTrue(any(e["kind"]=="close_choice" for e in b.poll()))
        self.assertEqual(normalize_config({"general":{"close_behavior":"bad"}})["general"]["close_behavior"],"ask")
