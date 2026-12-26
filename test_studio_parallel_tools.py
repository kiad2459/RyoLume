"""Deterministic stdlib-only tests for studio_parallel_tools using real loopback HTTP endpoints."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

from studio_parallel_tools import (
    ALLOWED_TOOLS,
    ParallelToolsError,
    SharedRequestBudget,
    build_parallel_plan,
    execute_parallel_plan,
    read_verified_source_file,
    run_specialist_tool_loop,
    validate_parallel_plan,
)
from studio_scheduler import SchedulerError, sha256_bytes


class _LoopbackEndpoint:
    """Real local HTTP chat-completion fixture bound to 127.0.0.1:0."""

    def __init__(self, handler_fn):
        self.handler_fn = handler_fn
        self.requests: list[dict] = []
        self.auth_headers: list[str] = []
        self._lock = threading.Lock()
        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                auth = self.headers.get("Authorization", "")
                with outer._lock:
                    outer.requests.append(body)
                    outer.auth_headers.append(auth)
                    idx = len(outer.requests) - 1
                resp = outer.handler_fn(body, idx, auth)
                raw = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/v1/chat/completions"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> "_LoopbackEndpoint":
        self._thread.start()
        return self

    def __exit__(self, *args) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3.0)


def _http_invoke(url: str, api_key: str, model: str):
    def _call(messages: list[dict], tools: list[dict]) -> dict:
        payload = json.dumps({"model": model, "messages": messages, "tools": tools}).encode("utf-8")
        req = Request(
            url,
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        with urlopen(req, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choice = data["choices"][0]
        msg = choice["message"]
        parsed_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc["function"]
            parsed_calls.append(
                {
                    "id": tc["id"],
                    "name": fn["name"],
                    "args": json.loads(fn["arguments"]),
                }
            )
        return {
            "content": msg.get("content"),
            "tool_calls": parsed_calls,
            "invalid_tool_calls": [],
            "finish_reason": choice.get("finish_reason"),
        }

    return _call


def _tool_resp(name: str, args: dict, cid: str) -> dict:
    return {
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": cid,
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                },
            }
        ]
    }


def _text_resp(text: str) -> dict:
    return {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": text},
            }
        ]
    }


def _make_assignment(
    aid: str,
    agent_id: str,
    url: str,
    model: str,
    source_meta: dict,
    *,
    depends_on: list[str] | None = None,
    output_filename: str = "report.md",
    instruction: str = "Review the approved artifact.",
    role: str = "specialist",
    max_requests: int = 5,
    allowed_tools: list[str] | None = None,
) -> dict:
    return {
        "id": aid,
        "agent": {
            "id": agent_id,
            "name": f"Specialist {aid}",
            "role": role,
            "provider_id": f"prov-{aid}",
            "model": model,
            "endpoint_url": url,
            "credential_mode": "api_key",
        },
        "skill_sha256": "a" * 64,
        "profile_sha256": "b" * 64,
        "max_output_tokens": 128,
        "instruction": instruction,
        "source": dict(source_meta),
        "allowed_tools": list(ALLOWED_TOOLS) if allowed_tools is None else list(allowed_tools),
        "output_filename": output_filename,
        "depends_on": [] if depends_on is None else list(depends_on),
        "max_requests": max_requests,
    }


class ParallelToolsValidationTests(unittest.TestCase):
    def setUp(self):
        self.src_meta = {
            "filename": "agent-01.md",
            "sha256": sha256_bytes(b"SOURCE_DATA"),
            "bytes": len(b"SOURCE_DATA"),
        }

    def test_rejects_invalid_plans_without_any_network_calls(self):
        called = 0

        def fake_worker(assignment):
            nonlocal called
            called += 1
            raise AssertionError("Worker must not run for invalid plan")

        invalid_specs = [
            # Non-specialist role
            [_make_assignment("t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta, role="manager")],
            # Duplicate assignment ID
            [
                _make_assignment("t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta),
                _make_assignment("t1", "a2", "http://127.0.0.1:1", "m2", self.src_meta),
            ],
            # Duplicate specialist agent
            [
                _make_assignment("t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta),
                _make_assignment("t2", "a1", "http://127.0.0.1:1", "m2", self.src_meta),
            ],
            # Unapproved tool in allowed_tools
            [
                _make_assignment(
                    "t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta, allowed_tools=["shell"]
                )
            ],
            # Unknown dependency
            [_make_assignment("t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta, depends_on=["missing"])],
            # Cycle
            [
                _make_assignment("t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta, depends_on=["t2"]),
                _make_assignment("t2", "a2", "http://127.0.0.1:1", "m2", self.src_meta, depends_on=["t1"]),
            ],
            # Path traversal output filename
            [
                _make_assignment(
                    "t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta, output_filename="../escape.md"
                )
            ],
            # Secret in instruction
            [
                _make_assignment(
                    "t1",
                    "a1",
                    "http://127.0.0.1:1",
                    "m1",
                    self.src_meta,
                    instruction="Use " + "sk-" + "1234567890abcdefghijklmnopqrstuvwxyz",
                )
            ],
        ]
        for idx, assignments in enumerate(invalid_specs):
            with self.subTest(case=idx):
                with self.assertRaises(ParallelToolsError):
                    build_parallel_plan(
                        plan_id=f"bad-{idx}",
                        group_id="g-1",
                        discussion_id="disc-1",
                        assignments=assignments,
                    )

        # Approval digest mismatch rejected before any worker runs
        good = build_parallel_plan(
            plan_id="tamper",
            group_id="g-1",
            discussion_id="disc-1",
            assignments=[_make_assignment("t1", "a1", "http://127.0.0.1:1", "m1", self.src_meta)],
        )
        tampered = json.loads(json.dumps(good))
        tampered["assignments"][0]["agent"]["model"] = "different-model"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ParallelToolsError):
                execute_parallel_plan(tampered, base_dir=tmp, run_id="r-tamper", worker_factory=fake_worker)
        self.assertEqual(called, 0)


class ParallelToolsExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.source_dir = Path(self.tmp) / "sources"
        self.source_dir.mkdir()
        self.runs_dir = Path(self.tmp) / "runs"
        self.runs_dir.mkdir()
        self.source_bytes = b"VERIFIED_SOURCE_ARTIFACT_BODY"
        (self.source_dir / "agent-01.md").write_bytes(self.source_bytes)
        self.src_meta = {
            "filename": "agent-01.md",
            "sha256": sha256_bytes(self.source_bytes),
            "bytes": len(self.source_bytes),
        }

    def test_two_real_loopback_specialists_overlap_with_distinct_keys(self):
        barrier = threading.Barrier(2, timeout=5.0)
        key_a = "fixture-key-alpha-111111"
        key_b = "fixture-key-beta-222222"

        def make_handler(tag: str):
            def handler(body, idx, auth):
                tool_count = sum(1 for m in body["messages"] if m.get("role") == "tool")
                if idx == 0:
                    barrier.wait()
                if tool_count == 0:
                    return _tool_resp("read_approved_artifact", {}, f"{tag}-read")
                if tool_count == 1:
                    assert "VERIFIED_SOURCE_ARTIFACT_BODY" in body["messages"][-1]["content"]
                    return _tool_resp(
                        "write_review_report",
                        {"content": f"Report from {tag} on VERIFIED_SOURCE_ARTIFACT_BODY."},
                        f"{tag}-write",
                    )
                return _text_resp(f"{tag} final summary text.")

            return handler

        with _LoopbackEndpoint(make_handler("alpha")) as ep_a, _LoopbackEndpoint(make_handler("beta")) as ep_b:
            plan = build_parallel_plan(
                plan_id="parallel-ok",
                group_id="g-1",
                discussion_id="disc-1",
                max_workers=2,
                assignments=[
                    _make_assignment("spec-a", "agent-a", ep_a.url, "model-alpha", self.src_meta),
                    _make_assignment("spec-b", "agent-b", ep_b.url, "model-beta", self.src_meta),
                ],
            )
            creds = {"agent-a": (ep_a.url, key_a, "model-alpha"), "agent-b": (ep_b.url, key_b, "model-beta")}

            def factory(assignment):
                url, key, model = creds[assignment["agent"]["id"]]
                return (
                    f"System prompt for {assignment['id']}",
                    _http_invoke(url, key, model),
                    lambda: read_verified_source_file(
                        self.source_dir,
                        self.src_meta["filename"],
                        self.src_meta["sha256"],
                        self.src_meta["bytes"],
                        known_secrets=(key_a, key_b),
                    )[0],
                )

            ledger = execute_parallel_plan(
                plan,
                base_dir=self.runs_dir,
                run_id="run-ok",
                worker_factory=factory,
                known_secrets=(key_a, key_b),
            )

            self.assertEqual(ledger["state"], "verified", ledger)
            self.assertEqual(ledger["total_model_requests"], 6)
            self.assertEqual(len(ep_a.requests), 3)
            self.assertEqual(len(ep_b.requests), 3)
            # Each endpoint only ever received its own key
            self.assertEqual(set(ep_a.auth_headers), {f"Bearer {key_a}"})
            self.assertEqual(set(ep_b.auth_headers), {f"Bearer {key_b}"})
            # Tool schema strictly limited to the two approved functions
            self.assertEqual(
                {t["function"]["name"] for t in ep_a.requests[0]["tools"]},
                set(ALLOWED_TOOLS),
            )
            # Outputs are separate, verified by SHA-256, and separated from final model text
            for aid in ("spec-a", "spec-b"):
                rec = ledger["assignments"][aid]
                self.assertEqual(rec["state"], "verified")
                self.assertEqual([e["tool"] for e in rec["events"]], list(ALLOWED_TOOLS))
                self.assertIn("final summary text", rec["result"])
                art = rec["artifact"]
                raw = Path(art["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), art["sha256"])
                self.assertEqual(len(raw), art["bytes"])
            self.assertNotEqual(
                ledger["assignments"]["spec-a"]["artifact"]["path"],
                ledger["assignments"]["spec-b"]["artifact"]["path"],
            )
            # No secrets persisted in ledger JSON
            raw_ledger = (self.runs_dir / "run-ok" / "record.json").read_text("utf-8")
            self.assertNotIn(key_a, raw_ledger)
            self.assertNotIn(key_b, raw_ledger)

            # Re-running same run_id fails closed (no replay)
            with self.assertRaises(SchedulerError):
                execute_parallel_plan(
                    plan,
                    base_dir=self.runs_dir,
                    run_id="run-ok",
                    worker_factory=factory,
                    known_secrets=(key_a, key_b),
                )

    def test_failure_blocks_descendant_while_independent_completes(self):
        def bad_handler(body, idx, auth):
            # Model tries to claim finished without calling any tool
            return _text_resp("I pretend to be done.")

        def good_handler(body, idx, auth):
            tool_count = sum(1 for m in body["messages"] if m.get("role") == "tool")
            if tool_count == 0:
                return _tool_resp("read_approved_artifact", {}, "g-read")
            if tool_count == 1:
                return _tool_resp("write_review_report", {"content": "Verified report."}, "g-write")
            return _text_resp("Done.")

        with _LoopbackEndpoint(bad_handler) as ep_bad, _LoopbackEndpoint(good_handler) as ep_good:
            plan = build_parallel_plan(
                plan_id="partial",
                group_id="g-1",
                discussion_id="disc-1",
                max_workers=2,
                assignments=[
                    _make_assignment("a-fail", "agent-1", ep_bad.url, "m1", self.src_meta),
                    _make_assignment("b-child", "agent-2", ep_good.url, "m2", self.src_meta, depends_on=["a-fail"]),
                    _make_assignment("c-indep", "agent-3", ep_good.url, "m3", self.src_meta),
                ],
            )
            url_map = {"agent-1": ep_bad.url, "agent-2": ep_good.url, "agent-3": ep_good.url}

            def factory(assignment):
                aid = assignment["agent"]["id"]
                return (
                    "sys",
                    _http_invoke(url_map[aid], "local-key", assignment["agent"]["model"]),
                    lambda: read_verified_source_file(
                        self.source_dir,
                        self.src_meta["filename"],
                        self.src_meta["sha256"],
                        self.src_meta["bytes"],
                    )[0],
                )

            ledger = execute_parallel_plan(
                plan,
                base_dir=self.runs_dir,
                run_id="run-partial",
                worker_factory=factory,
            )

        by_id = {n["id"]: n for n in ledger["nodes"]}
        self.assertEqual(ledger["state"], "partial")
        self.assertEqual(by_id["a-fail"]["state"], "failed")
        self.assertEqual(by_id["b-child"]["state"], "blocked")
        self.assertEqual(by_id["c-indep"]["state"], "verified")
        self.assertIsNone(ledger["assignments"]["a-fail"]["artifact"])
        self.assertNotIn("b-child", ledger["assignments"])

    def test_shared_request_budget_enforced_before_requests(self):
        calls = 0

        def handler(body, idx, auth):
            nonlocal calls
            calls += 1
            tool_count = sum(1 for m in body["messages"] if m.get("role") == "tool")
            if tool_count == 0:
                return _tool_resp("read_approved_artifact", {}, "r1")
            if tool_count == 1:
                return _tool_resp("write_review_report", {"content": "report"}, "w1")
            return _text_resp("done")

        with _LoopbackEndpoint(handler) as ep:
            plan = build_parallel_plan(
                plan_id="budget-cap",
                group_id="g-1",
                discussion_id="disc-1",
                max_workers=1,
                total_max_requests=2,
                assignments=[_make_assignment("s1", "a1", ep.url, "m1", self.src_meta)],
            )
            ledger = execute_parallel_plan(
                plan,
                base_dir=self.runs_dir,
                run_id="run-budget",
                worker_factory=lambda a: (
                    "sys",
                    _http_invoke(ep.url, "k", "m1"),
                    lambda: read_verified_source_file(
                        self.source_dir,
                        self.src_meta["filename"],
                        self.src_meta["sha256"],
                        self.src_meta["bytes"],
                    )[0],
                ),
            )
        self.assertEqual(ledger["state"], "failed")
        self.assertEqual(ledger["total_model_requests"], 2)
        self.assertEqual(calls, 2)
        self.assertIn("budget exhausted", ledger["assignments"]["s1"]["error"].lower())

    def test_cancellation_stops_new_requests(self):
        cancel = threading.Event()
        calls = 0

        def handler(body, idx, auth):
            nonlocal calls
            calls += 1
            cancel.set()
            return _tool_resp("read_approved_artifact", {}, "r1")

        with _LoopbackEndpoint(handler) as ep:
            plan = build_parallel_plan(
                plan_id="cancel",
                group_id="g-1",
                discussion_id="disc-1",
                max_workers=1,
                assignments=[
                    _make_assignment("s1", "a1", ep.url, "m1", self.src_meta),
                    _make_assignment("s2", "a2", ep.url, "m2", self.src_meta),
                ],
            )
            ledger = execute_parallel_plan(
                plan,
                base_dir=self.runs_dir,
                run_id="run-cancel",
                cancel_event=cancel,
                worker_factory=lambda a: (
                    "sys",
                    _http_invoke(ep.url, "k", a["agent"]["model"]),
                    lambda: read_verified_source_file(
                        self.source_dir,
                        self.src_meta["filename"],
                        self.src_meta["sha256"],
                        self.src_meta["bytes"],
                    )[0],
                ),
            )
        by_id = {n["id"]: n for n in ledger["nodes"]}
        self.assertEqual(ledger["state"], "cancelled")
        self.assertEqual(calls, 1)
        self.assertEqual(by_id["s1"]["state"], "cancelled")
        self.assertEqual(by_id["s2"]["state"], "cancelled")

    def test_forbidden_tool_and_path_arg_fail_without_writing(self):
        for mode, resp in [
            ("shell", _tool_resp("shell", {"command": "whoami"}, "bad-1")),
            ("path_arg", _tool_resp("write_review_report", {"content": "x", "path": "../evil"}, "bad-2")),
            ("write_before_read", _tool_resp("write_review_report", {"content": "x"}, "bad-3")),
        ]:
            with self.subTest(mode=mode):
                with _LoopbackEndpoint(lambda body, idx, auth, r=resp: r) as ep:
                    plan = build_parallel_plan(
                        plan_id=f"neg-{mode}",
                        group_id="g-1",
                        discussion_id="disc-1",
                        assignments=[_make_assignment("s1", "a1", ep.url, "m1", self.src_meta)],
                    )
                    ledger = execute_parallel_plan(
                        plan,
                        base_dir=self.runs_dir,
                        run_id=f"run-{mode}",
                        worker_factory=lambda a: (
                            "sys",
                            _http_invoke(ep.url, "k", "m1"),
                            lambda: read_verified_source_file(
                                self.source_dir,
                                self.src_meta["filename"],
                                self.src_meta["sha256"],
                                self.src_meta["bytes"],
                            )[0],
                        ),
                    )
                self.assertEqual(ledger["state"], "failed")
                self.assertIsNone(ledger["assignments"]["s1"]["artifact"])

    def test_source_hash_tamper_fails_read(self):
        (self.source_dir / "agent-01.md").write_bytes(b"TAMPERED_SOURCE")
        with _LoopbackEndpoint(
            lambda body, idx, auth: _tool_resp("read_approved_artifact", {}, "r1")
        ) as ep:
            plan = build_parallel_plan(
                plan_id="tamper-src",
                group_id="g-1",
                discussion_id="disc-1",
                assignments=[_make_assignment("s1", "a1", ep.url, "m1", self.src_meta)],
            )
            ledger = execute_parallel_plan(
                plan,
                base_dir=self.runs_dir,
                run_id="run-tamper-src",
                worker_factory=lambda a: (
                    "sys",
                    _http_invoke(ep.url, "k", "m1"),
                    lambda: read_verified_source_file(
                        self.source_dir,
                        self.src_meta["filename"],
                        self.src_meta["sha256"],
                        self.src_meta["bytes"],
                    )[0],
                ),
            )
        self.assertEqual(ledger["state"], "failed")
        self.assertEqual(ledger["assignments"]["s1"]["events"], [])
        self.assertIsNone(ledger["assignments"]["s1"]["artifact"])


if __name__ == "__main__":
    unittest.main()
