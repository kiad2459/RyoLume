import tempfile
import threading
import time
import unittest
from pathlib import Path

from config_store import default_config, normalize_config
from local_memory import Memory
from multi_agent_scheduler import (
    DEFAULT_MULTI_AGENT_CONFIG,
    MultiAgentScheduler,
    SubtaskSpec,
    SubtaskTimeoutError,
    normalize_multi_agent_config,
)
from task_execution import TaskExecutionEngine


class MultiAgentSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mem = Memory(self.root / "mem.sqlite3")
        self.scope = "scope-ma"
        self.mem.manage("settings", self.scope, "c1", {"enabled": True})
        self.w1 = str(self.root / "ws1")

    def tearDown(self):
        self.tmp.cleanup()

    def test_conservative_defaults_and_simple_task_zero_extra_model_calls(self):
        cfg = normalize_multi_agent_config({"enabled": True, "maxWorkers": 99, "allowSideEffectReplay": True})
        self.assertFalse(DEFAULT_MULTI_AGENT_CONFIG["enabled"])
        self.assertFalse(default_config()["multiAgent"]["enabled"])
        self.assertFalse(normalize_config({"multiAgent": {"allowSideEffectReplay": True}})["multiAgent"]["allowSideEffectReplay"])
        self.assertEqual(cfg["maxWorkers"], 4)
        self.assertFalse(cfg["allowSideEffectReplay"])

        for enabled in (False, True):
            calls = []
            def simple_runner(rt):
                rt.reserve_model_call(120)
                calls.append(rt.subtask_id)
                return {"verified": True, "output": "done", "evidence": {"sha": "ok"}}
            sched = MultiAgentScheduler(scope=self.scope, cid="c1", workspace=self.w1, config={"enabled": enabled})
            res = sched.run([SubtaskSpec("only", "simple goal", simple_runner)])
            self.assertTrue(res.ok)
            self.assertEqual(res.mode, "single_fast_path")
            self.assertEqual(res.used_worker_threads, 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(res.budget["used_requests"], 1)

    def test_disabled_fast_path_respects_dependency_order_when_dependent_listed_first(self):
        order = []

        def failing(_rt):
            order.append("a")
            return {"verified": False, "error": "fail"}

        def dependent(_rt):
            order.append("b")
            return {"verified": True, "output": "b", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(scope=self.scope, cid="c1", workspace=self.w1, config={"enabled": False})
        res = sched.run([
            SubtaskSpec("b", "dependent", dependent, depends_on=("a",)),
            SubtaskSpec("a", "upstream", failing),
        ])
        self.assertEqual(order, ["a"])
        self.assertFalse(res.ok)
        self.assertEqual(res.results["a"].state, "failed")
        self.assertEqual(res.results["b"].state, "skipped")
        self.assertNotIn("b", res.verified_outputs)

    def test_parallel_readonly_dag_respects_max_workers_and_skips_downstream_on_failure(self):
        active = 0
        peak = 0
        lock = threading.Lock()

        def ok_reader(rt):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.04)
            with lock:
                active -= 1
            return {"verified": True, "output": f"read-{rt.subtask_id}", "evidence": {"ok": True}}

        def failing_node(_rt):
            return {"verified": False, "output": "unverified claim", "error": "boom"}

        downstream_ran = []
        def downstream_node(_rt):
            downstream_ran.append(True)
            return {"verified": True, "output": "should not run", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2},
        )
        res = sched.run([
            SubtaskSpec("r1", "read 1", ok_reader, reads=("doc.md",)),
            SubtaskSpec("r2", "read 2", ok_reader, reads=("doc.md",)),
            SubtaskSpec("r3", "read 3", ok_reader, reads=("doc.md",)),
            SubtaskSpec("bad", "failing step", failing_node),
            SubtaskSpec("down", "dependent step", downstream_node, depends_on=("bad",)),
        ])
        self.assertEqual(res.mode, "multi_agent_dag")
        self.assertLessEqual(peak, 2)
        self.assertFalse(res.ok)
        self.assertIn("bad", res.failed_subtasks)
        self.assertIn("down", res.skipped_subtasks)
        self.assertNotIn("bad", res.verified_outputs)
        self.assertEqual(downstream_ran, [])

    def test_same_resource_write_conflict_and_duplicate_side_effect_blocked(self):
        engine = TaskExecutionEngine(
            task_id="t-1-abcdef",
            conversation_id="c1",
            scope={"workspace": self.w1, "profile": "p1", "model": "m1"},
            goal_text="multi-agent write guard",
            config={"enabled": True},
            state_dir=self.root,
        )
        target = self.root / "shared.txt"
        write_count = 0
        wlock = threading.Lock()
        same_action = {"action": "write_file", "path": "shared.txt", "content": "hello"}

        def writer(_rt):
            nonlocal write_count
            with wlock:
                write_count += 1
            time.sleep(0.03)
            target.write_text("hello", encoding="utf-8")
            return {"verified": True, "output": "written", "evidence": {"sha256": "deadbeef"}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 3},
            task_engine=engine,
        )
        res = sched.run([
            SubtaskSpec("w1", "write once", writer, writes=("file:shared.txt",), action=same_action),
            SubtaskSpec("w2", "duplicate write", writer, writes=("file:shared.txt",), action=same_action),
        ])
        self.assertTrue(res.ok)
        self.assertEqual(write_count, 1)
        self.assertEqual(target.read_text(encoding="utf-8"), "hello")

    def test_hard_request_token_budget_and_cancel_event_cascade_stop(self):
        api_calls = 0
        lock = threading.Lock()

        def greedy(rt):
            nonlocal api_calls
            for _ in range(3):
                rt.reserve_model_call(400)
                with lock:
                    api_calls += 1
                time.sleep(0.01)
            return {"verified": True, "output": "ok", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2, "maxTotalRequests": 2, "maxTotalTokens": 5000},
        )
        res = sched.run([
            SubtaskSpec("a", "task a", greedy),
            SubtaskSpec("b", "task b", greedy),
            SubtaskSpec("c", "task c", greedy, depends_on=("a",)),
        ])
        self.assertFalse(res.ok)
        self.assertLessEqual(api_calls, 2)
        self.assertLessEqual(res.budget["used_requests"], 2)
        self.assertEqual(res.stop_reason, "request_budget_exceeded")

        stop_ev = threading.Event()
        stop_ev.set()
        sched2 = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2},
            cancel_event=stop_ev,
        )
        res2 = sched2.run([
            SubtaskSpec("x", "x", greedy),
            SubtaskSpec("y", "y", greedy),
        ])
        self.assertFalse(res2.ok)
        self.assertEqual(sorted(res2.cancelled_subtasks), ["x", "y"])

    def test_subtask_memory_isolation_and_failed_subtask_cannot_pollute_long_term(self):
        self.mem.manage("save", self.scope, "c1", {
            "kind": "task", "task_id": "subA", "workspace": self.w1,
            "tags": "alpha", "body": "secret-for-subA-only", "source": "Subtask:subA",
        })
        self.mem.manage("save", self.scope, "c1", {
            "kind": "task", "task_id": "subB", "workspace": self.w1,
            "tags": "alpha", "body": "secret-for-subB-only", "source": "Subtask:subB",
        })
        seen_contexts = {}

        def runner_a(rt):
            seen_contexts["subA"] = rt.assembled_context
            return {"verified": True, "output": "okA", "evidence": {"ok": True}}

        def runner_b(rt):
            seen_contexts["subB"] = rt.assembled_context
            with self.assertRaises(ValueError):
                rt.save_long_term_memory(
                    kind="preference", tags="alpha", body="dirty pref",
                    verified=False, step_state="failed",
                )
            return {"verified": False, "output": "failedB", "error": "failed"}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2},
            memory=self.mem,
        )
        res = sched.run([
            SubtaskSpec("subA", "check alpha", runner_a, memory_query="alpha"),
            SubtaskSpec("subB", "check alpha", runner_b, memory_query="alpha"),
        ])
        self.assertIn("secret-for-subA-only", seen_contexts["subA"])
        self.assertNotIn("secret-for-subB-only", seen_contexts["subA"])
        self.assertIn("secret-for-subB-only", seen_contexts["subB"])
        self.assertNotIn("secret-for-subA-only", seen_contexts["subB"])
        self.assertFalse(res.ok)
        self.assertIn("subA", res.verified_outputs)
        self.assertIn("subB", res.failed_subtasks)
        prefs = self.mem.retrieve(self.scope, "c1", "alpha", kinds=("preference",))
        self.assertEqual(prefs, [])

    def test_node_timeout_isolates_sibling_and_skips_downstream(self):
        downstream_ran = []

        def slow_coop(rt):
            while True:
                rt.check_cancelled()
                time.sleep(0.01)

        def fast_sibling(_rt):
            time.sleep(0.02)
            return {"verified": True, "output": "sib-ok", "evidence": {"ok": True}}

        def downstream(_rt):
            downstream_ran.append(True)
            return {"verified": True, "output": "never", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2, "nodeTimeoutSec": 0.06, "taskTimeoutSec": 5.0},
        )
        res = sched.run([
            SubtaskSpec("slow", "slow node", slow_coop),
            SubtaskSpec("sib", "independent sibling", fast_sibling),
            SubtaskSpec("down", "downstream of slow", downstream, depends_on=("slow",)),
        ])
        self.assertFalse(res.ok)
        self.assertEqual(res.results["slow"].state, "timeout")
        self.assertEqual(res.results["slow"].stop_reason, "node_timeout")
        self.assertIn("slow", res.timed_out_subtasks)
        self.assertEqual(res.results["sib"].state, "verified")
        self.assertEqual(res.verified_outputs.get("sib"), "sib-ok")
        self.assertEqual(res.results["down"].state, "skipped")
        self.assertIn("down", res.skipped_subtasks)
        self.assertEqual(downstream_ran, [])
        self.assertFalse(res.budget["cancelled"])

    def test_remaining_time_and_effective_timeout_monotonic_and_bounded(self):
        samples = []

        def probe(rt):
            t1 = rt.remaining_time()
            e1 = rt.effective_timeout(0.05)
            e2 = rt.effective_timeout(10.0)
            time.sleep(0.02)
            t2 = rt.remaining_time()
            samples.append((t1, t2, e1, e2))
            return {"verified": True, "output": "ok", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2, "nodeTimeoutSec": 0.2, "taskTimeoutSec": 0.5},
        )
        res = sched.run([
            SubtaskSpec("p1", "probe 1", probe, timeout_s=0.12),
            SubtaskSpec("p2", "probe 2", probe, timeout_s=0.4),
        ])
        self.assertTrue(res.ok)
        self.assertEqual(len(samples), 2)
        for t1, t2, e1, e2 in samples:
            self.assertGreaterEqual(t1, t2)
            self.assertLessEqual(e1, 0.05)
            self.assertLessEqual(e2, 0.2 + 0.02)

    def test_uncooperative_blocking_worker_does_not_hang_scheduler(self):
        release_ev = threading.Event()

        def uncooperative(_rt):
            # Intentionally ignores node_cancel_event and sleeps longer than nodeTimeoutSec.
            release_ev.wait(timeout=0.35)
            return {"verified": True, "output": "late", "evidence": {"ok": True}}

        def healthy_sibling(_rt):
            return {"verified": True, "output": "healthy", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2, "nodeTimeoutSec": 0.05, "taskTimeoutSec": 3.0},
        )
        t0 = time.monotonic()
        res = sched.run([
            SubtaskSpec("zombie", "blocking worker", uncooperative),
            SubtaskSpec("ok_sib", "healthy sibling", healthy_sibling),
        ])
        elapsed = time.monotonic() - t0
        release_ev.set()
        self.assertLess(elapsed, 0.25)
        self.assertFalse(res.ok)
        self.assertEqual(res.results["zombie"].state, "timeout")
        self.assertEqual(res.results["zombie"].stop_reason, "node_timeout")
        self.assertTrue(res.results["zombie"].uncooperative_worker)
        self.assertIn("zombie", res.uncooperative_workers)
        self.assertEqual(res.results["ok_sib"].state, "verified")

    def test_saturated_pool_queued_healthy_nodes_not_marked_uncooperative(self):
        release_ev = threading.Event()

        def zombie(_rt):
            release_ev.wait(timeout=0.4)
            return {"verified": True, "output": "late", "evidence": {"ok": True}}

        def healthy(_rt):
            return {"verified": True, "output": "ok", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2, "nodeTimeoutSec": 0.05, "taskTimeoutSec": 2.0},
        )
        res = sched.run([
            SubtaskSpec("z1", "z1", zombie),
            SubtaskSpec("z2", "z2", zombie),
            SubtaskSpec("h1", "h1", healthy),
            SubtaskSpec("h2", "h2", healthy),
        ])
        release_ev.set()
        self.assertEqual(sorted(res.uncooperative_workers), ["z1", "z2"])
        self.assertNotIn("h1", res.uncooperative_workers)
        self.assertNotIn("h2", res.uncooperative_workers)
        self.assertEqual(res.results["h1"].stop_reason, "worker_pool_saturated")
        self.assertEqual(res.results["h2"].stop_reason, "worker_pool_saturated")

    def test_blocking_writer_lock_reports_resource_lock_blocked_not_unscheduled(self):
        release_ev = threading.Event()

        def slow_writer(_rt):
            release_ev.wait(timeout=0.4)
            return {"verified": True, "output": "late", "evidence": {"ok": True}}

        def next_writer(_rt):
            return {"verified": True, "output": "next", "evidence": {"ok": True}}

        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2, "nodeTimeoutSec": 0.05, "taskTimeoutSec": 2.0},
        )
        res = sched.run([
            SubtaskSpec("w1", "w1", slow_writer, writes=("res:a",)),
            SubtaskSpec("w2", "w2", next_writer, writes=("res:a",)),
        ])
        release_ev.set()
        self.assertEqual(res.results["w1"].state, "timeout")
        self.assertEqual(res.results["w2"].stop_reason, "resource_lock_blocked")
        self.assertNotEqual(res.results["w2"].stop_reason, "unscheduled")

    def test_external_cancel_event_returns_immediately_with_cancelled_stop_reason(self):
        stop_ev = threading.Event()
        release_ev = threading.Event()

        def blocking(_rt):
            release_ev.wait(timeout=0.6)
            return {"verified": True, "output": "late", "evidence": {"ok": True}}

        def trigger_cancel():
            time.sleep(0.04)
            stop_ev.set()

        t = threading.Thread(target=trigger_cancel, daemon=True)
        t.start()
        sched = MultiAgentScheduler(
            scope=self.scope, cid="c1", workspace=self.w1,
            config={"enabled": True, "maxWorkers": 2, "nodeTimeoutSec": 0.5, "taskTimeoutSec": 3.0},
            cancel_event=stop_ev,
        )
        t0 = time.monotonic()
        res = sched.run([
            SubtaskSpec("b1", "b1", blocking),
            SubtaskSpec("b2", "b2", blocking),
        ])
        elapsed = time.monotonic() - t0
        release_ev.set()
        self.assertLess(elapsed, 0.25)
        self.assertFalse(res.ok)
        self.assertEqual(res.stop_reason, "cancelled")
        self.assertEqual(sorted(res.cancelled_subtasks), ["b1", "b2"])


if __name__ == "__main__":
    unittest.main()
