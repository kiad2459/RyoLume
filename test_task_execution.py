"""Tests for 0.4.3.04 Native Task Execution Engine (TDD acceptance suite)."""
from __future__ import annotations

import errno
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core import Tools
from credential_store import InMemoryCredentialStore
from permission_policy import STRICT
from task_files import load_receipt, record_receipt
from task_intent import track_move
from tool_plugins import ToolRegistry

from task_execution import (
    DEFAULT_TASK_ENGINE_CONFIG,
    NonRetryableStepError,
    RetryableReadError,
    ScopeMismatchError,
    TaskExecutionEngine,
    is_complex_task,
    normalize_task_engine_config,
)


class TaskExecutionConfigTests(unittest.TestCase):
    def test_conservative_defaults_and_side_effect_replay_locked_false(self):
        cfg = normalize_task_engine_config()
        self.assertEqual(cfg, DEFAULT_TASK_ENGINE_CONFIG)
        self.assertFalse(cfg["enabled"])
        self.assertFalse(cfg["allowSideEffectReplay"])
        self.assertTrue(cfg["requireVerifiableEvidence"])
        # Even if caller attempts to enable side-effect replay, it must stay False.
        forced = normalize_task_engine_config(
            {"enabled": True, "allowSideEffectReplay": True, "maxReadRetries": 99, "maxSteps": 999}
        )
        self.assertTrue(forced["enabled"])
        self.assertFalse(forced["allowSideEffectReplay"])
        self.assertLessEqual(forced["maxReadRetries"], 3)
        self.assertLessEqual(forced["maxSteps"], 64)

    def test_simple_vs_complex_task_detection(self):
        self.assertFalse(is_complex_task("你好"))
        self.assertFalse(is_complex_task("Explain what Python decorators do."))
        self.assertFalse(is_complex_task("Read README.md"))
        self.assertTrue(is_complex_task("1. Read app.py\n2. Update config\n3. Run unit tests"))
        self.assertTrue(is_complex_task("先读取日志并分析错误，然后修复代码并生成报告.md"))


class TaskExecutionEngineUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.state_dir = self.root / "states"
        self.ws = self.root / "ws"
        self.ws.mkdir()
        self.scope = {
            "workspace": str(self.ws),
            "provider_id": "fixture",
            "base_url": "http://127.0.0.1:12345/v1",
            "model": "fixture-model",
            "mode": STRICT,
            "profile": "profile-a",
        }

    def _engine(self, task_id="t-1-aa0001", goal="Create report.md after reading notes.txt", **cfg_overrides):
        cfg = {"enabled": True, "maxReadRetries": 2, **cfg_overrides}
        return TaskExecutionEngine(
            task_id=task_id,
            conversation_id="conv-1",
            scope=self.scope,
            goal_text=goal,
            config=cfg,
            state_dir=self.state_dir,
        )

    def test_verified_step_executes_only_once(self):
        eng = self._engine()
        calls = {"n": 0}

        def do_read():
            calls["n"] += 1
            return "file content"

        r1 = eng.execute_step(
            {"action": "read_file", "path": "notes.txt"},
            do_read,
            step_id="step-read-1",
            verifier=lambda out: (bool(out), {"digest": "abc"}),
        )
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["state"], "verified")
        self.assertEqual(calls["n"], 1)

        # Calling the same verified step again must NOT re-execute.
        r2 = eng.execute_step(
            {"action": "read_file", "path": "notes.txt"},
            do_read,
            step_id="step-read-1",
            verifier=lambda out: (bool(out), {"digest": "abc"}),
        )
        self.assertTrue(r2["ok"])
        self.assertTrue(r2["skipped"])
        self.assertEqual(r2["state"], "verified")
        self.assertEqual(calls["n"], 1)

    def test_failed_read_only_step_has_bounded_retries(self):
        eng = self._engine(maxReadRetries=2)
        attempts = {"n": 0}

        def flaky_read():
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise RetryableReadError("temporary lock")
            return "recovered data"

        res = eng.execute_step(
            {"action": "read_file", "path": "notes.txt"},
            flaky_read,
            step_id="step-flaky",
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["state"], "verified")
        self.assertEqual(attempts["n"], 3)  # 1 initial + 2 retries

        # Now exhaust retries on another read step
        exhaust_attempts = {"n": 0}

        def always_timeout():
            exhaust_attempts["n"] += 1
            raise TimeoutError("timed out")

        res2 = eng.execute_step(
            {"action": "read_file", "path": "slow.txt"},
            always_timeout,
            step_id="step-exhaust",
        )
        self.assertFalse(res2["ok"])
        self.assertEqual(res2["state"], "failed")
        self.assertEqual(res2["stop_reason"], "retry_exhausted")
        self.assertEqual(exhaust_attempts["n"], 3)  # bounded to 1 + maxReadRetries(2)

    def test_non_retryable_error_terminates_immediately(self):
        eng = self._engine(maxReadRetries=3)
        attempts = {"n": 0}

        def bad_read():
            attempts["n"] += 1
            raise FileNotFoundError("missing.txt")

        res = eng.execute_step(
            {"action": "read_file", "path": "missing.txt"},
            bad_read,
            step_id="step-missing",
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["state"], "failed")
        self.assertEqual(res["stop_reason"], "non_retryable_error")
        self.assertEqual(attempts["n"], 1)

    def test_unknown_side_effect_pauses_and_cannot_replay(self):
        eng = self._engine(maxReadRetries=3)
        writes = {"n": 0}

        def failing_write():
            writes["n"] += 1
            raise OSError(errno.EIO, "disk flush interrupted")

        res = eng.execute_step(
            {"action": "write_file", "path": "report.md", "content": "hello"},
            failing_write,
            step_id="step-write",
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["state"], "paused")
        self.assertEqual(res["stop_reason"], "uncertain_side_effect")
        self.assertEqual(res["evidence_status"], "unverified")
        self.assertTrue(res["verification_guidance"])
        self.assertEqual(writes["n"], 1)  # NEVER retried

        # Re-attempting the same side effect must NOT replay
        res_again = eng.execute_step(
            {"action": "write_file", "path": "report.md", "content": "hello"},
            failing_write,
            step_id="step-write",
        )
        self.assertFalse(res_again["ok"])
        self.assertEqual(res_again["state"], "paused")
        self.assertEqual(writes["n"], 1)

    def test_budget_cancel_approval_and_persistence_failure_stop_execution(self):
        # 1) Cancel stops subsequent actions while preserving verified steps
        eng = self._engine(task_id="t-1-aa0010")
        eng.execute_step({"action": "read_file", "path": "a.txt"}, lambda: "ok", step_id="s1")
        cancelled_calls = {"n": 0}
        res = eng.execute_step(
            {"action": "read_file", "path": "b.txt"},
            lambda: (cancelled_calls.__setitem__("n", cancelled_calls["n"] + 1), "ok")[1],
            step_id="s2",
            stopped=lambda: True,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["stop_reason"], "cancelled")
        self.assertEqual(cancelled_calls["n"], 0)
        self.assertEqual(eng.steps["s1"]["state"], "verified")

        # 2) Budget failure stops subsequent actions
        eng2 = self._engine(task_id="t-1-aa0011")
        eng2.execute_step({"action": "read_file", "path": "a.txt"}, lambda: "ok", step_id="s1")
        res_b = eng2.execute_step(
            {"action": "read_file", "path": "b.txt"},
            lambda: "should-not-run",
            step_id="s2",
            budget_check=lambda: "budget_exceeded",
        )
        self.assertFalse(res_b["ok"])
        self.assertEqual(res_b["stop_reason"], "budget_exceeded")
        self.assertEqual(eng2.steps["s1"]["state"], "verified")

        # 3) Approval denial stops subsequent actions
        eng3 = self._engine(task_id="t-1-aa0012")
        res_a = eng3.execute_step(
            {"action": "write_file", "path": "out.txt", "content": "x"},
            lambda: "should-not-run",
            step_id="s1",
            approval_check=lambda action: False,
        )
        self.assertFalse(res_a["ok"])
        self.assertEqual(res_a["stop_reason"], "approval_denied")

        # 4) Persistence failure halts before side effect executes
        eng4 = self._engine(task_id="t-1-aa0013")
        eng4.execute_step({"action": "read_file", "path": "a.txt"}, lambda: "ok", step_id="s1")
        side_effect_ran = {"n": 0}
        with patch.object(eng4, "_save", side_effect=OSError("disk full")):
            res_p = eng4.execute_step(
                {"action": "write_file", "path": "out.txt", "content": "x"},
                lambda: (side_effect_ran.__setitem__("n", 1), "wrote")[1],
                step_id="s2",
            )
        self.assertFalse(res_p["ok"])
        self.assertEqual(res_p["stop_reason"], "persistence_failed")
        self.assertEqual(side_effect_ran["n"], 0)
        self.assertEqual(eng4.steps["s1"]["state"], "verified")

    def test_valid_evidence_required_for_completion(self):
        eng = self._engine(task_id="t-1-aa0020")
        # Side-effect step returns model/tool text without verifiable evidence
        res = eng.execute_step(
            {"action": "write_file", "path": "report.md", "content": "draft"},
            lambda: "I wrote report.md successfully.",
            step_id="s-write",
            verifier=lambda out: (False, None),
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["state"], "paused")
        self.assertEqual(res["evidence_status"], "unverified")
        self.assertFalse(eng.can_mark_complete())

        # Now a step with real verified evidence succeeds
        eng2 = self._engine(task_id="t-1-aa0021")
        out_path = self.ws / "report.md"
        out_path.write_text("verified content", encoding="utf-8")
        res2 = eng2.execute_step(
            {"action": "write_file", "path": "report.md", "content": "verified content"},
            lambda: "wrote report.md",
            step_id="s-write",
            verifier=lambda out: (out_path.is_file() and out_path.read_text(encoding="utf-8") == "verified content", {"path": "report.md", "size": out_path.stat().st_size}),
        )
        self.assertTrue(res2["ok"])
        self.assertEqual(res2["state"], "verified")
        self.assertEqual(res2["evidence_status"], "verified")
        self.assertTrue(eng2.can_mark_complete())

    def test_same_scope_resume_succeeds_and_different_scope_rejected(self):
        eng1 = self._engine(task_id="t-1-aa0030", goal="Read and summarize")
        calls = {"read": 0}

        def read_once():
            calls["read"] += 1
            return "data"

        eng1.execute_step({"action": "read_file", "path": "a.txt"}, read_once, step_id="s1")
        eng1.finish("paused")

        # Same scope + same conversation + same goal -> resumes and skips verified s1
        resumed = TaskExecutionEngine.resume_from(
            state_dir=self.state_dir,
            previous_task_id="t-1-aa0030",
            task_id="t-2-aa0031",
            conversation_id="conv-1",
            scope=self.scope,
            goal_text="Read and summarize",
            config={"enabled": True},
        )
        r = resumed.execute_step({"action": "read_file", "path": "a.txt"}, read_once, step_id="s1")
        self.assertTrue(r["skipped"])
        self.assertEqual(r["state"], "verified")
        self.assertEqual(calls["read"], 1)  # never re-executed on resume

        # Different workspace -> rejected
        bad_ws_scope = {**self.scope, "workspace": str(self.root / "other_ws")}
        with self.assertRaises(ScopeMismatchError):
            TaskExecutionEngine.resume_from(
                state_dir=self.state_dir,
                previous_task_id="t-1-aa0030",
                task_id="t-3-aa0032",
                conversation_id="conv-1",
                scope=bad_ws_scope,
                goal_text="Read and summarize",
                config={"enabled": True},
            )

        # Different profile -> rejected
        bad_profile_scope = {**self.scope, "profile": "profile-b"}
        with self.assertRaises(ScopeMismatchError):
            TaskExecutionEngine.resume_from(
                state_dir=self.state_dir,
                previous_task_id="t-1-aa0030",
                task_id="t-4-aa0033",
                conversation_id="conv-1",
                scope=bad_profile_scope,
                goal_text="Read and summarize",
                config={"enabled": True},
            )

        # Different goal -> rejected
        with self.assertRaises(ScopeMismatchError):
            TaskExecutionEngine.resume_from(
                state_dir=self.state_dir,
                previous_task_id="t-1-aa0030",
                task_id="t-5-aa0034",
                conversation_id="conv-1",
                scope=self.scope,
                goal_text="Completely different goal",
                config={"enabled": True},
            )

        # Persisted JSON must not leak plaintext prompts or file content
        raw = (self.state_dir / "t-1-aa0030.steps.json").read_text(encoding="utf-8")
        self.assertNotIn("Read and summarize", raw)
        self.assertNotIn("a.txt", raw)


class ToolRegistryAndBridgeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.ws = self.root / "ws"
        self.ws.mkdir()

    def test_tool_registry_backwards_compatible_and_bounded_read_retry(self):
        (self.ws / "note.txt").write_text("hello world", encoding="utf-8")
        tools = Tools(self.ws, lambda *a: True, lambda x: None)

        # Existing caller without task_engine continues to work unchanged
        legacy_reg = ToolRegistry(tools, lambda m: None, lambda: False, limit=6)
        out_legacy = legacy_reg.execute({"action": "read_file", "path": "note.txt"})
        self.assertIn("hello world", out_legacy)

        # With task_engine enabled: transient read error retries within bound and succeeds
        eng = TaskExecutionEngine(
            task_id="t-1-bb0001",
            conversation_id="c1",
            scope={"workspace": str(self.ws), "mode": STRICT},
            goal_text="Read note.txt",
            config={"enabled": True, "maxReadRetries": 2},
            state_dir=self.root / "states",
        )
        reg = ToolRegistry(tools, lambda m: None, lambda: False, limit=6, task_engine=eng)
        real_act = tools.act
        calls = {"n": 0}

        def flaky_act(action, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RetryableReadError("transient read glitch")
            return real_act(action, **kw)

        with patch.object(tools, "act", side_effect=flaky_act):
            out = reg.execute({"action": "read_file", "path": "note.txt"})
        self.assertIn("hello world", out)
        self.assertEqual(calls["n"], 2)

        # Verified step does not re-execute on duplicate call
        out_dup = reg.execute({"action": "read_file", "path": "note.txt"})
        self.assertEqual(calls["n"], 2)
        self.assertTrue(bool(out_dup))

    def test_simple_task_does_not_increase_model_requests(self):
        from agent_engine import agent_run
        from types import SimpleNamespace

        tools = Tools(self.ws, lambda *a: True, lambda x: None)
        tools.chat_only = True
        endpoint = SimpleNamespace(
            kind="custom",
            model="fixture",
            model_metadata={},
            base="http://127.0.0.1:12345/v1",
            local=True,
            key="",
            request_timeout=30,
        )
        fake_msg = SimpleNamespace(type="ai", content="你好！有什么我可以帮你的？", usage_metadata={"input_tokens": 10, "output_tokens": 8, "total_tokens": 18})

        calls_off = {"n": 0}
        def mock_chat_off(*args, **kwargs):
            calls_off["n"] += 1
            return fake_msg

        with patch("model_provider.request_chat", side_effect=mock_chat_off):
            r_off = agent_run("你好", endpoint, tools, lambda m: None, governance_config={"enabled": False}, task_engine_config={"enabled": False})
        self.assertIn("你好", r_off)

        calls_on = {"n": 0}
        def mock_chat_on(*args, **kwargs):
            calls_on["n"] += 1
            return fake_msg

        with patch("model_provider.request_chat", side_effect=mock_chat_on):
            r_on = agent_run("你好", endpoint, tools, lambda m: None, governance_config={"enabled": False}, task_engine_config={"enabled": True})
        self.assertIn("你好", r_on)
        self.assertEqual(calls_on["n"], calls_off["n"])
        self.assertEqual(calls_on["n"], 1)

    def test_bridge_end_to_end_fixture_with_evidence_and_resume_scope(self):
        from desktop_shell import Bridge

        (self.ws / "source.txt").write_text("alpha", encoding="utf-8")
        bridge = Bridge(data_dir=self.root / "data", credential_backend=InMemoryCredentialStore())
        bridge.add_workspace(str(self.ws))
        bridge.save_provider(
            {
                "id": "fixture",
                "kind": "custom",
                "name": "Fixture",
                "base_url": "http://127.0.0.1:12345/v1",
                "credential_mode": "none",
                "selected_model": "fixture",
            }
        )
        # Enable the independent taskEngine switch via save_preferences
        pref_res = bridge.save_preferences({"taskEngine": {"enabled": True, "maxReadRetries": 2}})
        self.assertTrue(pref_res.get("ok"), pref_res)
        cid = bridge.create_conversation(str(self.ws))["conversation"]["id"]

        def run_and_wait(prompt, settings):
            r = bridge.start_task(prompt, settings, cid)
            if not r.get("ok"):
                return r, []
            events = []
            end = time.monotonic() + 10
            while time.monotonic() < end:
                for ev in bridge.poll():
                    events.append(ev)
                    if ev.get("kind") == "done":
                        return r, events
                time.sleep(0.02)
            self.fail("Task timed out")

        settings = {"workspace": str(self.ws), "mode": STRICT, "provider_id": "fixture", "model": "fixture", "use_mcp": False}
        model_calls = {"n": 0}

        # Fake agent_run that actually runs through ToolRegistry with the Bridge-wired task_engine
        def fake_agent_run(task, endpoint, tools, log, stopped, max_steps=12, **kwargs):
            model_calls["n"] += 1
            engine = kwargs.get("task_engine")
            self.assertIsNotNone(engine)
            self.assertTrue(engine.enabled)
            reg = ToolRegistry(tools, log, stopped, limit=max_steps, task_engine=engine)
            reg.execute({"action": "read_file", "path": "source.txt"})
            # First run simulates an uncertain write failure -> pauses conservatively
            with patch.object(tools, "act", side_effect=OSError(errno.EIO, "write interrupted")):
                reg.execute({"action": "write_file", "path": "report.md", "content": "result"})
            return "Claimed report.md written"

        with patch("desktop_shell.agent_run", side_effect=fake_agent_run):
            r1, ev1 = run_and_wait("save report.md", settings)
        self.assertTrue(r1.get("ok"), r1)
        done1 = [e for e in ev1 if e.get("kind") == "done"][-1]
        self.assertEqual(done1["state"], "paused")
        self.assertEqual(model_calls["n"], 1)

        # Resume with a DIFFERENT model scope must be rejected
        bad_settings = {**settings, "model": "other-model"}
        r_bad, _ = run_and_wait("/resume", bad_settings)
        self.assertIn("error", r_bad)



    def test_bridge_e2e_same_scope_resume_skips_verified_and_completes_with_evidence(self):
        from desktop_shell import Bridge

        (self.ws / "source.txt").write_text("alpha-data", encoding="utf-8")
        bridge = Bridge(data_dir=self.root / "data_resume", credential_backend=InMemoryCredentialStore())
        bridge.add_workspace(str(self.ws))
        bridge.save_provider(
            {
                "id": "fixture",
                "kind": "custom",
                "name": "Fixture",
                "base_url": "http://127.0.0.1:12345/v1",
                "credential_mode": "none",
                "selected_model": "fixture",
            }
        )
        bridge._ask = lambda *a, **kw: True
        bridge.save_preferences({"taskEngine": {"enabled": True, "maxReadRetries": 2}})
        cid = bridge.create_conversation(str(self.ws))["conversation"]["id"]
        settings = {"workspace": str(self.ws), "mode": STRICT, "provider_id": "fixture", "model": "fixture", "use_mcp": False}

        def run_and_wait(prompt, st):
            r = bridge.start_task(prompt, st, cid)
            if not r.get("ok"):
                return r, []
            events = []
            end = time.monotonic() + 10
            while time.monotonic() < end:
                for ev in bridge.poll():
                    events.append(ev)
                    if ev.get("kind") == "done":
                        return r, events
                time.sleep(0.02)
            self.fail("Task timed out")

        read_execs = {"n": 0}
        write_execs = {"n": 0}
        turn = {"n": 0}

        def fake_agent_run(task, endpoint, tools, log, stopped, max_steps=12, **kwargs):
            turn["n"] += 1
            engine = kwargs["task_engine"]
            reg = ToolRegistry(tools, log, stopped, limit=max_steps, task_engine=engine)
            orig_act = tools.act
            def counting_act(action, **kw):
                if action.get("action") == "read_file":
                    read_execs["n"] += 1
                elif action.get("action") == "write_file":
                    write_execs["n"] += 1
                return orig_act(action, **kw)
            with patch.object(tools, "act", side_effect=counting_act):
                reg.execute({"action": "read_file", "path": "source.txt"})
                if turn["n"] == 1:
                    # Pause before writing report.md (no file delivered yet)
                    return "Paused after reading source.txt"
                # Turn 2 (/resume): write report.md with real approval bypassed via tool confirm
                tools.confirm = lambda *a: True
                reg.execute({"action": "write_file", "path": "report.md", "content": "final alpha-data"})
            return "Saved report.md"

        with patch("desktop_shell.agent_run", side_effect=fake_agent_run):
            r1, ev1 = run_and_wait("save report.md", settings)
            self.assertTrue(r1.get("ok"), r1)
            self.assertEqual([e for e in ev1 if e.get("kind") == "done"][-1]["state"], "paused")
            self.assertEqual(read_execs["n"], 1)
            self.assertEqual(write_execs["n"], 0)

            r2, ev2 = run_and_wait("/resume", settings)
            self.assertTrue(r2.get("ok"), r2)
            self.assertEqual([e for e in ev2 if e.get("kind") == "done"][-1]["state"], "complete")
            # Verified read_file step from turn 1 must NOT re-execute on resume!
            self.assertEqual(read_execs["n"], 1)
            self.assertEqual(write_execs["n"], 1)
            self.assertEqual((self.ws / "report.md").read_text(encoding="utf-8"), "final alpha-data")

    def test_tool_registry_halts_on_permission_error_preserving_verified_steps(self):
        (self.ws / "a.txt").write_text("first", encoding="utf-8")
        tools = Tools(self.ws, lambda *a: True, lambda x: None)
        eng = TaskExecutionEngine(
            task_id="t-1-bb0009",
            conversation_id="c-perm",
            scope={"workspace": str(self.ws), "mode": STRICT},
            goal_text="Read a.txt then write b.txt",
            config={"enabled": True, "maxReadRetries": 2},
            state_dir=self.root / "states_perm",
        )
        reg = ToolRegistry(tools, lambda m: None, lambda: False, limit=6, task_engine=eng)
        out1 = reg.execute({"action": "read_file", "path": "a.txt"})
        self.assertIn("first", out1)
        self.assertEqual(eng.steps["step-1"]["state"], "verified")

        with patch.object(tools, "act", side_effect=PermissionError("denied by policy")):
            out2 = reg.execute({"action": "write_file", "path": "b.txt", "content": "x"})
        self.assertTrue(eng.halted)
        self.assertEqual(eng.stop_reason, "approval_denied")
        # Subsequent actions must be blocked immediately while step-1 remains verified
        called_after = {"n": 0}
        with patch.object(tools, "act", side_effect=lambda *a, **kw: called_after.__setitem__("n", 1)):
            out3 = reg.execute({"action": "read_file", "path": "a.txt"})
        self.assertEqual(called_after["n"], 0)
        self.assertEqual(eng.steps["step-1"]["state"], "verified")
        self.assertTrue(bool(out2) and bool(out3))


    def test_concurrent_inflight_side_effect_blocks_duplicate_execution(self):
        import threading
        engine = TaskExecutionEngine(
            task_id="t-1-abcdef",
            conversation_id="conv-harden",
            scope={"workspace": str(self.root), "profile": "p1", "model": "m1"},
            goal_text="harden test",
            config={"enabled": True},
            state_dir=self.root,
        )
        action = {"action": "write_file", "path": "out.txt", "content": "once"}
        barrier = threading.Barrier(4)
        runs = 0
        run_lock = threading.Lock()
        decisions = []

        def worker():
            nonlocal runs
            barrier.wait()
            res = engine.before_tool(action)
            decisions.append(res["decision"])
            if res["decision"] == "run":
                with run_lock:
                    runs += 1
                time.sleep(0.05)
                engine.after_tool_success(res["step_id"], verified=True, evidence={"sha256": "abc"})

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(runs, 1)
        self.assertEqual(decisions.count("run"), 1)
        self.assertEqual(len(engine.steps), 1)

    def test_post_write_persistence_failure_rolls_back_memory_state_to_paused(self):
        engine = TaskExecutionEngine(
            task_id="t-1-abcdef",
            conversation_id="conv-harden",
            scope={"workspace": str(self.root), "profile": "p1", "model": "m1"},
            goal_text="harden test",
            config={"enabled": True},
            state_dir=self.root,
        )
        action = {"action": "write_file", "path": "a.txt", "content": "v1"}
        gate = engine.before_tool(action)
        self.assertEqual(gate["decision"], "run")
        orig_save = engine._save
        def fail_save():
            raise OSError("disk full")
        engine._save = fail_save
        try:
            res = engine.after_tool_success(gate["step_id"], verified=True, evidence={"sha256": "xyz"})
        finally:
            engine._save = orig_save
        self.assertFalse(res["ok"])
        self.assertEqual(res["state"], "paused")
        self.assertEqual(res["stop_reason"], "persistence_failed")
        self.assertFalse(engine.can_mark_complete())
        self.assertEqual(engine.steps[gate["step_id"]]["state"], "paused")
        self.assertEqual(engine.summary()["counts"]["paused"], 1)
        self.assertEqual(engine.summary()["counts"]["verified"], 0)

    def test_run_command_nonzero_exit_without_failure_prefix_never_marked_verified(self):
        from tool_plugins import ToolRegistry
        engine = TaskExecutionEngine(
            task_id="t-1-abcdef",
            conversation_id="conv-harden",
            scope={"workspace": str(self.root), "profile": "p1", "model": "m1"},
            goal_text="harden test",
            config={"enabled": True},
            state_dir=self.root,
        )
        class FakeExec:
            def __init__(self, root):
                self.root = root
                self.task_engine = engine
                self.task_journal = None
                self.context_governor = None
                self._last_verified_receipt = None
            def act(self, action):
                return "EXIT 1\nsomething subtle went wrong"
        reg = ToolRegistry(FakeExec(self.root), lambda _m: None, lambda: False, task_engine=engine)
        reg.execute({"action": "run_command", "command": "false"})
        step = next(iter(engine.steps.values()))
        self.assertNotEqual(step["state"], "verified")
        self.assertEqual(step["state"], "paused")
        self.assertFalse(engine.can_mark_complete())


if __name__ == "__main__":
    unittest.main()
