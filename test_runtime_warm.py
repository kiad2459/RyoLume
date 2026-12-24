import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config_store import default_config,normalize_config
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from runtime_warm import RuntimeWarmup,MODULES

class WarmupTests(unittest.TestCase):
    def test_default_disabled_and_strict_boolean(self):
        self.assertIs(default_config()["general"]["warm_tool_runtime"],False)
        self.assertIs(normalize_config({"general":{"warm_tool_runtime":"yes"}})["general"]["warm_tool_runtime"],False)
        self.assertIs(normalize_config({"general":{"warm_tool_runtime":True}})["general"]["warm_tool_runtime"],True)
    def test_start_is_single_and_nonblocking(self):
        hold=threading.Event();calls=[]
        def load(name):calls.append(name);hold.wait(3)
        w=RuntimeWarmup(load=load)
        self.assertTrue(w.start())
        self.assertEqual(w.snapshot()["state"],"preparing")
        self.assertFalse(w.start())
        hold.set();w.thread.join(4)
        self.assertEqual(w.snapshot()["state"],"ready")
        self.assertEqual(calls,list(MODULES));self.assertFalse(w.start())
        self.assertTrue(w.snapshot()["local_only"])
    def test_failure_is_local_and_explicitly_retryable(self):
        fail=[True]
        def load(name):
            if fail[0]:raise RuntimeError("synthetic secret not shown")
        w=RuntimeWarmup(load=load)
        self.assertTrue(w.start());w.thread.join(4)
        self.assertEqual(w.snapshot()["state"],"failed")
        self.assertNotIn("secret",str(w.snapshot()))
        fail[0]=False;self.assertTrue(w.start());w.thread.join(4)
        self.assertEqual(w.snapshot()["state"],"ready")
    def test_bridge_requires_opt_in_and_keeps_task_budget_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            b=Bridge(data_dir=p/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
            with patch("runtime_warm.RuntimeWarmup",side_effect=lambda:RuntimeWarmup(load=lambda n:None)) as warm,patch("desktop_shell.agent_run") as agent:
                self.assertFalse(b.prepare_tool_runtime()["enabled"])
                warm.assert_not_called()
                saved=b.save_preferences({"general":{"warm_tool_runtime":True}})
                self.assertTrue(saved["config"]["general"]["warm_tool_runtime"])
                b.prepare_tool_runtime();b._warm_runtime.thread.join(4)
                self.assertEqual(b.warm_runtime_info()["state"],"ready")
                warm.assert_called_once()
                b.save_preferences({"general":{"warm_tool_runtime":False}})
                self.assertFalse(b.warm_runtime_info()["enabled"])
                self.assertEqual(b.warm_runtime_info()["state"],"ready")
                self.assertFalse(b.prepare_tool_runtime()["enabled"])
                agent.assert_not_called()
                self.assertFalse(b._running)
                self.assertEqual(b.list_task_metrics(20).get("tasks",[]),[])
                reopened=Bridge(data_dir=p/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
                self.assertFalse(reopened.warm_runtime_info()["enabled"])
                self.assertEqual(reopened.warm_runtime_info()["state"],"idle")

if __name__=="__main__":unittest.main()
