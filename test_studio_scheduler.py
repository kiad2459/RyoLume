"""Deterministic stdlib-only tests for studio_scheduler."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest

from studio_scheduler import (
    CancelledTaskError,
    DAGScheduler,
    EvidenceReceipt,
    ExecutionContext,
    SchedulerError,
    build_plan,
    compute_plan_digest,
    inspect_run,
    validate_plan,
    verify_file_readback,
)


def _node(
    node_id: str,
    operation: str = "noop",
    *,
    agent_id: str = "agent-a",
    depends_on: list[str] | None = None,
    reads: list[str] | None = None,
    writes: list[str] | None = None,
    payload: dict | None = None,
    expected_evidence_type: str | None = None,
) -> dict:
    entry: dict = {
        "id": node_id,
        "agent_id": agent_id,
        "operation": operation,
        "depends_on": [] if depends_on is None else list(depends_on),
        "reads": [] if reads is None else list(reads),
        "writes": [] if writes is None else list(writes),
    }
    if payload is not None:
        entry["payload"] = payload
    if expected_evidence_type is not None:
        entry["expected_evidence_type"] = expected_evidence_type
    return entry


def _ok_receipt(label: str = "ok") -> EvidenceReceipt:
    return EvidenceReceipt(
        evidence_type="compute_receipt",
        method="deterministic-check",
        proof={"node": label, "verified": True},
        summary=f"Completed {label}",
    )


class DAGValidationTests(unittest.TestCase):
    def test_rejects_invalid_graphs_before_any_callback(self):
        called: list[str] = []

        def tracked(ctx: ExecutionContext) -> EvidenceReceipt:
            called.append(ctx.node_id)
            return _ok_receipt(ctx.node_id)

        scheduler = DAGScheduler({"noop": tracked})

        invalid_cases = [
            # Cycle A -> B -> A
            build_plan(
                plan_id="cycle",
                nodes=[
                    _node("a", depends_on=["b"]),
                    _node("b", depends_on=["a"]),
                ],
            ),
            # Self dependency
            build_plan(plan_id="self-dep", nodes=[_node("a", depends_on=["a"])]),
            # Unknown dependency
            build_plan(plan_id="unknown-dep", nodes=[_node("a", depends_on=["missing"])]),
            # Duplicate node IDs
            build_plan(plan_id="dup", nodes=[_node("a"), _node("a")]),
            # Read/write conflict on same node
            build_plan(plan_id="rw-conflict", nodes=[_node("a", reads=["res:1"], writes=["res:1"])]),
            # Path traversal in resource ID
            build_plan(plan_id="traversal", nodes=[_node("a", reads=["../secret"])]),
            # Slash in resource ID
            build_plan(plan_id="slash", nodes=[_node("a", writes=["dir/file"])]),
            # Drive-letter resource ID
            build_plan(plan_id="drive", nodes=[_node("a", reads=["C:boot.ini"])]),
            # Capability mismatch
            build_plan(
                plan_id="cap-mismatch",
                nodes=[_node("a", operation="noop", agent_id="agent-a")],
                capabilities={"agent-a": ["other"]},
            ),
            # Unregistered operation
            build_plan(plan_id="unreg", nodes=[_node("a", operation="shell_exec")]),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            for idx, plan in enumerate(invalid_cases):
                with self.subTest(case=plan["plan_id"]):
                    with self.assertRaises(SchedulerError):
                        scheduler.run(plan, base_dir=tmp, run_id=f"bad-{idx}")
        self.assertEqual(called, [])

    def test_rejects_closed_schema_violations_and_approval_mismatch(self):
        plan = build_plan(plan_id="strict", nodes=[_node("n1")])
        extra = dict(plan)
        extra["hidden_field"] = True
        with self.assertRaises(SchedulerError):
            validate_plan(extra, allowed_operations={"noop"}, require_approval_digest=True)

        tampered = json.loads(json.dumps(plan))
        tampered["nodes"][0]["operation"] = "other"
        with self.assertRaises(SchedulerError):
            validate_plan(tampered, allowed_operations={"noop", "other"}, require_approval_digest=True)

        # Missing digest rejected when required
        no_digest = {k: v for k, v in plan.items() if k != "approval_digest"}
        with self.assertRaises(SchedulerError):
            validate_plan(no_digest, allowed_operations={"noop"}, require_approval_digest=True)

        # Boolean rejected where strict int required
        bool_workers = dict(no_digest)
        bool_workers["max_workers"] = True
        bool_workers["approval_digest"] = compute_plan_digest(bool_workers)
        with self.assertRaises(SchedulerError):
            validate_plan(bool_workers, allowed_operations={"noop"})


class DAGConcurrencyAndLockTests(unittest.TestCase):
    def test_two_independent_nodes_overlap_with_barrier(self):
        barrier = threading.Barrier(2, timeout=5.0)
        active = 0
        peak = 0
        lock = threading.Lock()

        def op(ctx: ExecutionContext) -> EvidenceReceipt:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                barrier.wait()
                return _ok_receipt(ctx.node_id)
            finally:
                with lock:
                    active -= 1

        plan = build_plan(
            plan_id="overlap",
            max_workers=2,
            nodes=[
                _node("n1", writes=["res:a"]),
                _node("n2", writes=["res:b"]),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"noop": op}).run(plan, base_dir=tmp, run_id="run-overlap")
        self.assertEqual(res["state"], "verified")
        self.assertEqual(peak, 2)

    def test_max_workers_cap_never_exceeded(self):
        active = 0
        peak = 0
        lock = threading.Lock()
        gate = threading.Barrier(2, timeout=5.0)
        phase = {"first_wave": True}

        def op(ctx: ExecutionContext) -> EvidenceReceipt:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                first = phase["first_wave"]
                if active == 2 and first:
                    phase["first_wave"] = False
            try:
                if first:
                    gate.wait()
                return _ok_receipt(ctx.node_id)
            finally:
                with lock:
                    active -= 1

        plan = build_plan(
            plan_id="cap",
            max_workers=2,
            nodes=[_node(f"n{i}", writes=[f"res:{i}"]) for i in range(4)],
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"noop": op}).run(plan, base_dir=tmp, run_id="run-cap", max_workers=2)
        self.assertEqual(res["state"], "verified")
        self.assertLessEqual(peak, 2)
        self.assertEqual(peak, 2)

    def test_shared_reads_run_concurrently(self):
        barrier = threading.Barrier(2, timeout=5.0)
        active = 0
        peak = 0
        lock = threading.Lock()

        def reader(ctx: ExecutionContext) -> EvidenceReceipt:
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                barrier.wait()
                return EvidenceReceipt(
                    evidence_type="read_receipt",
                    method="shared-read",
                    proof={"resource": ctx.read_resources[0], "node": ctx.node_id},
                )
            finally:
                with lock:
                    active -= 1

        plan = build_plan(
            plan_id="shared-read",
            max_workers=2,
            nodes=[
                _node("r1", "read", reads=["doc:shared"]),
                _node("r2", "read", reads=["doc:shared"]),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"read": reader}).run(plan, base_dir=tmp, run_id="run-read")
        self.assertEqual(res["state"], "verified")
        self.assertEqual(peak, 2)

    def test_write_conflicts_serialize_reader_and_writer(self):
        active_on_res = 0
        peak_on_res = 0
        order: list[str] = []
        lock = threading.Lock()
        first_started = threading.Event()
        release_first = threading.Event()

        def op(ctx: ExecutionContext) -> EvidenceReceipt:
            nonlocal active_on_res, peak_on_res
            with lock:
                active_on_res += 1
                peak_on_res = max(peak_on_res, active_on_res)
                order.append(f"start:{ctx.node_id}")
                is_first = len(order) == 1
            if is_first:
                first_started.set()
                release_first.wait(timeout=3.0)
            try:
                return _ok_receipt(ctx.node_id)
            finally:
                with lock:
                    active_on_res -= 1
                    order.append(f"end:{ctx.node_id}")

        def helper() -> None:
            first_started.wait(timeout=3.0)
            # Release after confirming no second node entered on the same resource
            release_first.set()

        t = threading.Thread(target=helper)
        t.start()
        plan = build_plan(
            plan_id="write-serial",
            max_workers=2,
            nodes=[
                _node("a-writer", writes=["doc:x"]),
                _node("b-reader", reads=["doc:x"]),
                _node("c-writer", writes=["doc:x"]),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"noop": op}).run(plan, base_dir=tmp, run_id="run-serial")
        t.join(timeout=3.0)
        self.assertEqual(res["state"], "verified")
        self.assertEqual(peak_on_res, 1)
        # Verify strict start/end pairing without overlap
        for i in range(0, len(order), 2):
            self.assertTrue(order[i].startswith("start:"))
            self.assertEqual(order[i + 1], "end:" + order[i].split(":")[1])


class DAGEvidenceFailureAndBudgetTests(unittest.TestCase):
    def test_invalid_evidence_fails_closed(self):
        cases = {
            "string": lambda ctx: "done",  # type: ignore[return-value]
            "raw_dict": lambda ctx: {"evidence_type": "compute_receipt", "proof": {"a": 1}},  # type: ignore[return-value]
            "empty_proof": lambda ctx: EvidenceReceipt("compute_receipt", "check", {}),
            "bad_sha": lambda ctx: EvidenceReceipt(
                "artifact_readback", "readback", {"sha256": "not-a-hash", "bytes": 1, "filename": "a.md"}
            ),
            "secret_proof": lambda ctx: EvidenceReceipt(
                "compute_receipt", "check", {"token": "sk-1234567890abcdefghijklmnop"}
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, fn in cases.items():
                with self.subTest(case=name):
                    plan = build_plan(
                        plan_id=f"ev-{name}",
                        nodes=[_node("n1", expected_evidence_type="artifact_readback" if name == "bad_sha" else None)],
                    )
                    res = DAGScheduler({"noop": fn}).run(plan, base_dir=tmp, run_id=f"ev-{name}")
                    self.assertEqual(res["state"], "failed")
                    self.assertEqual(res["nodes"][0]["state"], "failed")
                    self.assertIsNone(res["nodes"][0]["evidence"])

    def test_failed_dependency_blocks_descendants_while_independent_continues(self):
        def op(ctx: ExecutionContext) -> EvidenceReceipt:
            if ctx.node_id == "a-root":
                raise RuntimeError("boom")
            return _ok_receipt(ctx.node_id)

        plan = build_plan(
            plan_id="partial-fail",
            max_workers=2,
            nodes=[
                _node("a-root"),
                _node("b-child", depends_on=["a-root"]),
                _node("c-grandchild", depends_on=["b-child"]),
                _node("d-independent"),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"noop": op}).run(plan, base_dir=tmp, run_id="run-partial")
        by_id = {n["id"]: n for n in res["nodes"]}
        self.assertEqual(res["state"], "partial")
        self.assertEqual(by_id["a-root"]["state"], "failed")
        self.assertEqual(by_id["b-child"]["state"], "blocked")
        self.assertEqual(by_id["c-grandchild"]["state"], "blocked")
        self.assertEqual(by_id["d-independent"]["state"], "verified")

    def test_cancellation_stops_future_dispatch_cooperatively(self):
        cancel = threading.Event()
        entered = threading.Event()
        executed: list[str] = []

        def op(ctx: ExecutionContext) -> EvidenceReceipt:
            executed.append(ctx.node_id)
            entered.set()
            cancel.set()
            ctx.check_cancelled()
            return _ok_receipt(ctx.node_id)

        plan = build_plan(
            plan_id="cancel-test",
            max_workers=1,
            nodes=[
                _node("n1"),
                _node("n2", depends_on=["n1"]),
                _node("n3"),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"noop": op}).run(
                plan, base_dir=tmp, run_id="run-cancel", cancel_event=cancel
            )
        by_id = {n["id"]: n for n in res["nodes"]}
        self.assertEqual(res["state"], "cancelled")
        self.assertEqual(executed, ["n1"])
        self.assertEqual(by_id["n1"]["state"], "cancelled")
        self.assertEqual(by_id["n2"]["state"], "cancelled")
        self.assertEqual(by_id["n3"]["state"], "cancelled")
        self.assertIn("force-killed", res["cancellation_note"])

    def test_shared_operation_budget_exact(self):
        executed: list[str] = []

        def op(ctx: ExecutionContext) -> EvidenceReceipt:
            executed.append(ctx.node_id)
            return _ok_receipt(ctx.node_id)

        plan = build_plan(
            plan_id="budget-test",
            max_workers=1,
            max_operations=2,
            nodes=[_node(f"n{i}") for i in range(4)],
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"noop": op}).run(plan, base_dir=tmp, run_id="run-budget")
        self.assertEqual(executed, ["n0", "n1"])
        self.assertEqual(res["operations_used"], 2)
        self.assertEqual(res["state"], "partial")
        by_id = {n["id"]: n for n in res["nodes"]}
        self.assertEqual(by_id["n0"]["state"], "verified")
        self.assertEqual(by_id["n1"]["state"], "verified")
        self.assertEqual(by_id["n2"]["state"], "blocked")
        self.assertEqual(by_id["n3"]["state"], "blocked")

    def test_secret_error_is_redacted_and_not_persisted(self):
        secret = "my-super-secret-value-123456"

        def leaky(ctx: ExecutionContext) -> EvidenceReceipt:
            raise RuntimeError(f"auth failed with {secret} and api_key=" + "sk-" + "abcdefghijklmnopqrstuvwxyz1234")

        plan = build_plan(plan_id="secret-err", nodes=[_node("n1")])
        with tempfile.TemporaryDirectory() as tmp:
            res = DAGScheduler({"noop": leaky}, known_secrets=[secret]).run(
                plan, base_dir=tmp, run_id="run-secret"
            )
            raw_ledger = (Path(tmp) / "run-secret" / "record.json").read_text("utf-8")
        self.assertEqual(res["state"], "failed")
        self.assertNotIn(secret, raw_ledger)
        self.assertNotIn("sk-" + "abcdefghijklmnopqrstuvwxyz1234", raw_ledger)
        self.assertIn("[REDACTED]", raw_ledger)

    def test_recursive_scheduler_invocation_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            scheduler: DAGScheduler

            def recurse(ctx: ExecutionContext) -> EvidenceReceipt:
                inner = build_plan(plan_id="inner", nodes=[_node("x")])
                scheduler.run(inner, base_dir=tmp, run_id="inner-run")
                return _ok_receipt("never")

            scheduler = DAGScheduler({"noop": recurse})
            outer = build_plan(plan_id="outer", nodes=[_node("n1")])
            res = scheduler.run(outer, base_dir=tmp, run_id="outer-run")
        self.assertEqual(res["state"], "failed")
        self.assertIn("Recursive", res["nodes"][0]["error"])


class DAGPersistenceAndArtifactTests(unittest.TestCase):
    def test_crash_reopen_marks_interrupted_without_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run-crash"
            run_dir.mkdir()
            crashed = {
                "schema": 1,
                "run_id": "run-crash",
                "plan_id": "plan-crash",
                "approval_digest": "a" * 64,
                "scope": "isolated-dag-run",
                "state": "running",
                "nodes": [
                    {"id": "n1", "state": "verified", "evidence": {"evidence_type": "compute_receipt"}},
                    {"id": "n2", "state": "running", "evidence": None},
                    {"id": "n3", "state": "pending", "evidence": None},
                ],
            }
            (run_dir / "record.json").write_text(json.dumps(crashed), encoding="utf-8")

            live=inspect_run(tmp,"run-crash")
            self.assertEqual(live["state"],"running")
            self.assertEqual(json.loads((run_dir/"record.json").read_text("utf8"))["state"],"running")
            rec = inspect_run(tmp, "run-crash", mark_interrupted=True)
            self.assertEqual(rec["state"], "interrupted")
            by_id = {n["id"]: n for n in rec["nodes"]}
            self.assertEqual(by_id["n1"]["state"], "verified")
            self.assertEqual(by_id["n2"]["state"], "interrupted")
            self.assertEqual(by_id["n3"]["state"], "pending")
            self.assertFalse(rec["recovery"]["replay_allowed"])
            self.assertEqual(rec["recovery"]["verified_nodes"], ["n1"])
            self.assertEqual(rec["recovery"]["interrupted_nodes"], ["n2"])
            self.assertEqual(rec["recovery"]["unstarted_nodes"], ["n3"])

            # Attempting to run again into the same run_id fails closed
            plan = build_plan(plan_id="plan-crash", nodes=[_node("n1")])
            with self.assertRaises(SchedulerError):
                DAGScheduler({"noop": lambda ctx: _ok_receipt()}).run(
                    plan, base_dir=tmp, run_id="run-crash"
                )

    def test_real_file_readback_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "artifacts"
            out_dir.mkdir()
            content = "Verified output line.\n".encode("utf-8")
            expected_sha = hashlib.sha256(content).hexdigest()

            def write_op(ctx: ExecutionContext) -> EvidenceReceipt:
                target = out_dir / "report.md"
                with target.open("xb") as f:
                    f.write(content)
                return verify_file_readback(
                    out_dir, "report.md", expected_sha256=expected_sha, expected_bytes=len(content)
                )

            def verify_op(ctx: ExecutionContext) -> EvidenceReceipt:
                dep = ctx.dependency_receipts["write-1"]
                return verify_file_readback(
                    out_dir,
                    "report.md",
                    expected_sha256=dep["proof"]["sha256"],
                    expected_bytes=dep["proof"]["bytes"],
                )

            plan = build_plan(
                plan_id="artifact-ok",
                max_workers=2,
                nodes=[
                    _node("write-1", "write", writes=["artifact:report.md"], expected_evidence_type="artifact_readback"),
                    _node("verify-1", "verify", depends_on=["write-1"], reads=["artifact:report.md"], expected_evidence_type="artifact_readback"),
                ],
            )
            res = DAGScheduler({"write": write_op, "verify": verify_op}).run(
                plan, base_dir=tmp, run_id="run-artifact-ok"
            )
            self.assertEqual(res["state"], "verified")
            self.assertEqual(res["nodes"][0]["evidence"]["proof"]["sha256"], expected_sha)

            # Tamper with file externally; verification node must fail closed
            (out_dir / "report.md").write_text("tampered content", encoding="utf-8")
            tamper_plan = build_plan(
                plan_id="artifact-tamper",
                nodes=[
                    _node(
                        "verify-tamper",
                        "check",
                        reads=["artifact:report.md"],
                        expected_evidence_type="artifact_readback",
                    )
                ],
            )
            res2 = DAGScheduler(
                {
                    "check": lambda ctx: verify_file_readback(
                        out_dir, "report.md", expected_sha256=expected_sha, expected_bytes=len(content)
                    )
                }
            ).run(tamper_plan, base_dir=tmp, run_id="run-artifact-tamper")
            self.assertEqual(res2["state"], "failed")
            self.assertIn("verification failed", res2["nodes"][0]["error"])


if __name__ == "__main__":
    unittest.main()
