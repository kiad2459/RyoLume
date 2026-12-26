from pathlib import Path
import unittest

from agent_planner import PlanState, should_activate_plan
from loop_guard import LoopGuard, StuckDetector
from model_provider import trim_deepseek_reasoning_messages


class PlannerAndStuckDetector04309Tests(unittest.TestCase):
    def test_plan_state_simple_task_zero_overhead_skip(self):
        self.assertFalse(should_activate_plan("你好"))
        self.assertFalse(should_activate_plan("读取 README.md"))
        self.assertFalse(should_activate_plan("1. a\n2. b", chat_only=True))
        ps = PlanState.for_task("帮我看看 version_info.py")
        self.assertFalse(ps.active)
        self.assertIsNone(ps.render_tail_note())

    def test_plan_state_receipt_binding_immutable_verified_and_bounded_replan(self):
        ps = PlanState([
            {"step_id": "s1", "goal": "Read config", "verify_hint": "sha256"},
            {"step_id": "s2", "goal": "Patch module", "verify_hint": "test pass"},
        ], max_replans=2)
        self.assertTrue(ps.active)
        # Cannot verify without receipt
        with self.assertRaises(ValueError):
            ps.mark_verified("s1", "")
        self.assertTrue(ps.mark_verified("s1", "sha256:abc123"))

        # Tail note emitted once when dirty, then suppressed until next state change
        note1 = ps.render_tail_note()
        self.assertIsNotNone(note1)
        self.assertTrue(note1.startswith("[PlanState]"))
        self.assertIsNone(ps.render_tail_note())

        # DeepSeek historical reasoning trim ignores [PlanState] synthetic tail note
        msgs = [
            {"role": "user", "content": "real user turn"},
            {"role": "assistant", "content": "step1", "reasoning_content": "current turn thought"},
            {"role": "user", "content": note1},
        ]
        trimmed = [dict(m) for m in msgs]; trim_deepseek_reasoning_messages(msgs, trimmed)
        self.assertEqual(trimmed[1].get("reasoning_content"), "current turn thought")

        # Replan 1 & 2 preserve verified s1 intact
        ok1, _ = ps.replan("s2", "unit test failed", [{"step_id": "s2", "goal": "Patch module v2"}])
        self.assertTrue(ok1)
        self.assertEqual(ps.steps[0].step_id, "s1")
        self.assertEqual(ps.steps[0].status, "verified")
        self.assertEqual(ps.steps[0].receipt_ref, "sha256:abc123")

        ok2, _ = ps.replan("s2", "lint failed", [{"step_id": "s2", "goal": "Patch module v3"}])
        self.assertTrue(ok2)

        # Replan 3 exceeds max_replans=2 -> safe halt
        ok3, msg3 = ps.replan("s2", "still failing")
        self.assertFalse(ok3)
        self.assertTrue(ps.halted)
        self.assertIn("重规划次数超过上限", msg3)

    def test_stuck_pattern1_varying_args_st4_halts_in_4_steps_without_false_positive(self):
        # Legitimate reading of 4 distinct files -> NOT stuck
        legit = StuckDetector()
        for i in range(4):
            res = legit.after({"action": "read_file", "path": f"file_{i}.py"}, f"def unique_func_{i}(): return 'val_{'x'*i}'\n")
            self.assertIsNone(res)
        self.assertFalse(legit.halted)

        # LOAD-04307 ST4: varying args + varying output counter on same tool -> halts at step 4 (<= 4)
        sd = StuckDetector()
        halted_step = None
        for i in range(1, 7):
            out = sd.after({"action": "run_command", "command": f"echo probe_{i}"}, f"Attempt {i}: service still pending status 503")
            if out and out[1]:
                halted_step = i
                break
        self.assertEqual(halted_step, 4)
        self.assertTrue(sd.halted)
        self.assertEqual(sd.pattern, "varying_args_low_progress")

    def test_stuck_pattern2_ab_oscillation(self):
        sd = StuckDetector()
        seq = [
            ({"action": "read_file", "path": "a.py"}, "content a1"),
            ({"action": "read_file", "path": "b.py"}, "content b1"),
            ({"action": "read_file", "path": "a.py"}, "content a2"),
            ({"action": "read_file", "path": "b.py"}, "content b2"),
        ]
        res = None
        for act, out in seq:
            res = sd.after(act, out)
        self.assertIsNotNone(res)
        self.assertTrue(res[1])
        self.assertEqual(sd.pattern, "ab_oscillation")

    def test_stuck_pattern3_same_file_edit_error_non_convergence(self):
        sd = StuckDetector()
        for i in range(1, 4):
            res = sd.after(
                {"action": "edit_file", "path": "broken.py", "old_text": f"x{i}", "new_text": f"y{i}"},
                f"操作失败：匹配次数不符 attempt={i}",
            )
            if i < 3:
                self.assertFalse(sd.halted)
            else:
                self.assertIsNotNone(res)
                self.assertTrue(res[1])
                self.assertEqual(sd.pattern, "edit_error_non_convergence")

    def test_stuck_pattern4_toolless_monologue(self):
        sd = StuckDetector()
        self.assertIsNone(sd.record_model_turn(has_tool_calls=False, text="Let me think about step 1..."))
        res = sd.record_model_turn(has_tool_calls=False, text="Let me think about step 2...")
        self.assertIsNotNone(res)
        self.assertTrue(res[1])
        self.assertEqual(sd.pattern, "toolless_monologue")

    def test_stuck_pattern5_context_overflow(self):
        sd = StuckDetector()
        self.assertIsNone(sd.record_context_overflow("HTTP 400: maximum context length exceeded"))
        res = sd.record_context_overflow("HTTP 400: context_length_exceeded")
        self.assertIsNotNone(res)
        self.assertTrue(res[1])
        self.assertEqual(sd.pattern, "context_overflow_loop")
        self.assertEqual(sd.diagnostic()["pattern"], "context_overflow_loop")



    def test_stuck_pattern1_no_false_positive_on_four_distinct_24kb_offloaded_reads(self):
        import json, tempfile
        from agent_governance import Governance
        with tempfile.TemporaryDirectory() as td:
            g = Governance({"observeOnly": False, "toolResultMaxChars": 3200}, task_id="t-l4", artifact_dir=td)
            sd = StuckDetector()
            for i in range(1, 5):
                act = {"action": "read_file", "path": f"large_{i}.py"}
                raw = f"# file {i}\n" + ("x = 12345\n" * 2400)
                rendered = g.after_tool("read_file", act, raw, read_only=True, revision=f"r{i}")
                self.assertIn("ref", json.loads(rendered))
                self.assertIsNone(sd.before(act))
                res = sd.after(act, rendered)
                self.assertIsNone(res)
            self.assertFalse(sd.halted)

    def test_agent_engine_wires_plan_state_and_record_model_turn(self):
        ae = Path("agent_engine.py").read_text(encoding="utf-8")
        self.assertIn("should_activate_plan(", ae)
        self.assertIn("PlanState.for_task(", ae)
        self.assertIn("record_model_turn(", ae)



    def test_plan_state_sync_from_task_engine_dict_records(self):
        class FakeEngine:
            steps = {
                "step-1": {"step_id": "step-1", "state": "verified", "evidence_digest": "deadbeef12345678"},
                "step-2": {"step_id": "step-2", "state": "verified", "evidence_digest": "cafebabe87654321"},
                "step-3": {"step_id": "step-3", "state": "failed", "evidence_digest": None},
            }
        ps = PlanState([
            {"step_id": "s1", "goal": "Step 1"},
            {"step_id": "s2", "goal": "Step 2"},
            {"step_id": "s3", "goal": "Step 3"},
        ], max_replans=2)
        synced = ps.sync_from_task_engine(FakeEngine())
        self.assertEqual(synced, 2)
        self.assertEqual(ps.steps[0].status, "verified")
        self.assertEqual(ps.steps[1].status, "verified")
        self.assertEqual(ps.steps[2].status, "pending")

    def test_governance_offload_releases_observations_memory(self):
        import json, tempfile
        from agent_governance import Governance
        with tempfile.TemporaryDirectory() as td:
            g = Governance({"observeOnly": False, "toolResultMaxChars": 3200}, task_id="t-mem", artifact_dir=td)
            big = "line\n" * 12000  # 60KB
            rendered = g.after_tool("read_file", {"path": "huge.txt"}, big, read_only=True, revision="rev1")
            ref = json.loads(rendered)["ref"]
            self.assertIsNone(g.evidence[ref]["content"])
            self.assertLess(len(g.observations.get(ref, "")), 2000)


    def test_auto_plan_extracts_steps_and_triggers_replan_without_premature_verify(self):
        from agent_planner import PlanState, extract_initial_steps
        from tool_plugins import ToolRegistry

        numbered = "1. 写入 out1.txt\n2. 写入 out2.txt\n3. 写入 out3.txt\n4. 写入 out4.txt\n5. 写入 out5.txt\n6. 写入 out6.txt"
        steps = extract_initial_steps(numbered)
        self.assertEqual([s["step_id"] for s in steps], ["s1", "s2", "s3", "s4", "s5", "s6"])

        unnumbered = "请重构多文件模块并完成完整验收并修复所有边界问题，保证可验证交付。"
        root_steps = extract_initial_steps(unnumbered)
        self.assertEqual([s["step_id"] for s in root_steps], ["s_root"])

        class FakeEngine:
            def __init__(self):
                self.steps = {}
            def mark(self, sid, ev):
                self.steps[sid] = {"step_id": sid, "state": "verified", "evidence_digest": ev, "tool": "write_file"}

        eng = FakeEngine()
        plan = PlanState(root_steps, max_replans=2, active=True)
        eng.mark("step-1", "sha256:aaa111")
        plan.sync_from_task_engine(eng)
        root_step = next(s for s in plan.steps if s.step_id == "s_root")
        self.assertEqual(root_step.status, "in_progress")
        self.assertTrue(any(s.step_id == "step-1" and s.status == "verified" for s in plan.steps))

        # Subsequent failures through ToolRegistry must trigger bounded replan and halt after max_replans
        class FailingExec:
            def __init__(self):
                self.n = 0
            def act(self, action):
                self.n += 1
                return f"操作失败：boom-{self.n}"

        reg = ToolRegistry(FailingExec(), lambda *_: None, lambda: False, limit=12, planner=plan, task_engine=eng)
        reg.execute({"action": "write_file", "path": "x1.txt", "content": "1"})
        self.assertEqual(plan.replan_count, 1)
        self.assertFalse(plan.halted)
        reg.execute({"action": "write_file", "path": "x2.txt", "content": "2"})
        self.assertEqual(plan.replan_count, 2)
        self.assertFalse(plan.halted)
        res3 = reg.execute({"action": "write_file", "path": "x3.txt", "content": "3"})
        self.assertTrue(plan.halted)
        self.assertIn("重规划次数超过上限", res3)
        # Previously verified receipt step must remain verified (never regressed to failed)
        self.assertTrue(any(s.step_id == "step-1" and s.status == "verified" for s in plan.steps))
        self.assertEqual(root_step.status, "failed")

    def test_sync_never_overwrites_failed_step_and_large_window_footer(self):
        import tempfile
        from pathlib import Path
        from agent_planner import PlanState, extract_initial_steps
        from core import Tools

        numbered = "1. 写入 out1.txt\n2. 写入 out2.txt\n3. 写入 out3.txt\n4. 写入 out4.txt\n5. 写入 out5.txt\n6. 写入 out6.txt"
        plan = PlanState(extract_initial_steps(numbered), max_replans=3, active=True)

        class FakeEngine:
            def __init__(self):
                self.steps = {}
            def mark(self, sid, ev):
                self.steps[sid] = {"step_id": sid, "state": "verified", "evidence_digest": ev, "tool": "write_file"}

        eng = FakeEngine()
        eng.mark("step-1", "sha256:111")
        eng.mark("step-2", "sha256:222")
        plan.sync_from_task_engine(eng)
        ok, _ = plan.replan("s3", "write out3 failed")
        self.assertTrue(ok)
        eng.mark("step-4", "sha256:444")
        eng.mark("step-5", "sha256:555")
        eng.mark("step-6", "sha256:666")
        eng.mark("step-7", "sha256:777")
        plan.sync_from_task_engine(eng)

        s3 = next(s for s in plan.steps if s.step_id == "s3")
        self.assertEqual(s3.status, "failed")
        self.assertFalse(s3.receipt_ref)
        self.assertTrue(any(s.step_id == "step-7" and s.status == "verified" and "sha256:777" in s.receipt_ref for s in plan.steps))

        # Large-file windowed read emits footer next-page hint without altering header
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "big.txt").write_text("".join(f"line {i}\n" for i in range(1, 201)), encoding="utf-8", newline="\n")
            t = Tools(root, lambda *a: True, lambda x: None)
            out = t.act({"action": "read_file", "path": "big.txt", "start_line": 10, "end_line": 20})
            self.assertTrue(out.startswith("[big.txt 第 10-20 行 / 共 200 行"))
            self.assertIn("下一页 start_line=21", out)


if __name__ == "__main__":
    unittest.main()