"""Lightweight native multi-agent DAG scheduler for LumeGlide 0.4.3.06.

Design principles (Charter priority: Correctness & Safety > Verifiable Delivery >
Real Cost Efficiency > Fluidity > Feature Count):
- Zero new third-party dependencies (stdlib + existing LumeGlide modules).
- Conservative default switch (config["multiAgent"]["enabled"] = False).
- Fast path for simple single-node tasks: 0 extra threads, 0 extra model calls.
- Bounded parallel execution with shared hard budgets (requests, tokens, time)
  and cascading cancellation on budget exhaustion, timeout, or external stop.
- Triple isolation: per-subtask scoped memory/context (0.4.3.05), R/W resource
  locks (studio_scheduler.ResourceLockManager), and in-flight side-effect dedup
  (0.4.3.04/0.4.3.06-pre TaskExecutionEngine).
- Evidence-only aggregation: failed or unverified subtasks never report as
  completed and cannot pollute long-term preference/workspace memory.
"""
from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
import re
import threading
import time
from typing import Any, Callable, Iterable, Mapping

from context_pack import assemble_context
from studio_scheduler import ResourceLockManager

DEFAULT_MULTI_AGENT_CONFIG = {
    "enabled": False,
    "maxWorkers": 2,
    "maxTotalRequests": 12,
    "maxTotalTokens": 16000,
    "nodeTimeoutSec": 30.0,
    "taskTimeoutSec": 120.0,
    "allowSideEffectReplay": False,
}

HARD_MAX_WORKERS = 4
HARD_MAX_REQUESTS = 64
HARD_MAX_TOKENS = 200_000
_SUBTASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def normalize_multi_agent_config(raw: Mapping[str, Any] | None = None) -> dict[str, Any]:
    src = raw if isinstance(raw, Mapping) else {}
    enabled = bool(src.get("enabled", False)) if isinstance(src.get("enabled", False), bool) else False

    def _clamp_int(key: str, default: int, lo: int, hi: int) -> int:
        val = src.get(key, default)
        if type(val) is not int:
            return default
        return max(lo, min(hi, val))

    def _clamp_float(key: str, default: float, lo: float, hi: float) -> float:
        val = src.get(key, default)
        if type(val) not in (int, float):
            return default
        return max(lo, min(hi, float(val)))

    return {
        "enabled": enabled,
        "maxWorkers": _clamp_int("maxWorkers", DEFAULT_MULTI_AGENT_CONFIG["maxWorkers"], 1, HARD_MAX_WORKERS),
        "maxTotalRequests": _clamp_int("maxTotalRequests", DEFAULT_MULTI_AGENT_CONFIG["maxTotalRequests"], 1, HARD_MAX_REQUESTS),
        "maxTotalTokens": _clamp_int("maxTotalTokens", DEFAULT_MULTI_AGENT_CONFIG["maxTotalTokens"], 100, HARD_MAX_TOKENS),
        "nodeTimeoutSec": _clamp_float("nodeTimeoutSec", DEFAULT_MULTI_AGENT_CONFIG["nodeTimeoutSec"], 0.05, 600.0),
        "taskTimeoutSec": _clamp_float("taskTimeoutSec", DEFAULT_MULTI_AGENT_CONFIG["taskTimeoutSec"], 0.05, 1800.0),
        "allowSideEffectReplay": False,
    }


class BudgetExhaustedError(RuntimeError):
    """Raised when shared request, token, or time budget is exceeded."""


class SubtaskTimeoutError(BudgetExhaustedError):
    """Raised when a single subtask exceeds its node-level timeout."""


class SubtaskCancelledError(RuntimeError):
    """Raised when cooperative cancellation is triggered."""


class SharedMultiAgentBudget:
    """Thread-safe hard budget & cascading cancellation guard shared across subtasks."""

    def __init__(
        self,
        *,
        max_total_requests: int = 12,
        max_total_tokens: int = 16000,
        task_timeout_s: float = 120.0,
        cancel_event: threading.Event | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.Lock()
        self.max_total_requests = max(1, int(max_total_requests))
        self.max_total_tokens = max(1, int(max_total_tokens))
        self.task_timeout_s = max(0.01, float(task_timeout_s))
        self.cancel_event = cancel_event if cancel_event is not None else threading.Event()
        self._clock = clock
        self._started_at = clock()
        self._deadline = self._started_at + self.task_timeout_s
        self.used_requests = 0
        self.used_tokens = 0
        self.stop_reason = ""

    def remaining_time(self) -> float:
        return max(0.0, self._deadline - self._clock())

    def cancel(self, reason: str = "cancelled") -> None:
        with self._lock:
            if not self.stop_reason:
                self.stop_reason = reason
            self.cancel_event.set()

    def check_active(self) -> None:
        if self.cancel_event.is_set():
            raise SubtaskCancelledError(self.stop_reason or "cancelled")
        if self._clock() >= self._deadline:
            self.cancel("timeout")
            raise BudgetExhaustedError("Task timeout budget exceeded")

    def reserve_model_call(self, estimated_tokens: int = 0) -> None:
        tokens = max(0, int(estimated_tokens))
        with self._lock:
            if self.cancel_event.is_set():
                raise SubtaskCancelledError(self.stop_reason or "cancelled")
            if self._clock() >= self._deadline:
                if not self.stop_reason:
                    self.stop_reason = "timeout"
                self.cancel_event.set()
                raise BudgetExhaustedError("Task timeout budget exceeded")
            if self.used_requests + 1 > self.max_total_requests:
                if not self.stop_reason:
                    self.stop_reason = "request_budget_exceeded"
                self.cancel_event.set()
                raise BudgetExhaustedError("Shared request budget exceeded")
            if self.used_tokens + tokens > self.max_total_tokens:
                if not self.stop_reason:
                    self.stop_reason = "token_budget_exceeded"
                self.cancel_event.set()
                raise BudgetExhaustedError("Shared token budget exceeded")
            self.used_requests += 1
            self.used_tokens += tokens

    def record_actual_tokens(self, extra_tokens: int) -> None:
        extra = max(0, int(extra_tokens))
        if not extra:
            return
        with self._lock:
            self.used_tokens += extra
            if self.used_tokens > self.max_total_tokens:
                if not self.stop_reason:
                    self.stop_reason = "token_budget_exceeded"
                self.cancel_event.set()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            reason = self.stop_reason
            if not reason and self.cancel_event.is_set():
                reason = "cancelled"
                self.stop_reason = reason
            return {
                "used_requests": self.used_requests,
                "max_total_requests": self.max_total_requests,
                "used_tokens": self.used_tokens,
                "max_total_tokens": self.max_total_tokens,
                "cancelled": self.cancel_event.is_set(),
                "stop_reason": reason,
                "elapsed_s": round(max(0.0, self._clock() - self._started_at), 4),
            }


@dataclass(frozen=True)
class SubtaskSpec:
    subtask_id: str
    goal: str
    runner: Callable[["SubtaskRuntime"], dict[str, Any]]
    depends_on: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    action: Mapping[str, Any] | None = None
    memory_query: str = ""
    timeout_s: float | None = None


@dataclass
class SubtaskResult:
    subtask_id: str
    state: str
    output: Any = None
    evidence: Any = None
    error: str = ""
    stop_reason: str = ""
    elapsed_s: float = 0.0
    context_chars: int = 0
    uncooperative_worker: bool = False


@dataclass
class SubtaskRuntime:
    """Isolated runtime view handed to a single subtask runner."""

    subtask_id: str
    scope: str
    cid: str
    workspace: str
    assembled_context: str
    budget: SharedMultiAgentBudget
    memory: Any = None
    task_engine: Any = None
    upstream_evidence: dict[str, Any] = field(default_factory=dict)
    node_cancel_event: threading.Event = field(default_factory=threading.Event)
    node_deadline: float | None = None
    _clock: Callable[[], float] = time.monotonic

    def remaining_time(self) -> float:
        rem = self.budget.remaining_time()
        if self.node_deadline is not None:
            rem = min(rem, max(0.0, self.node_deadline - self._clock()))
        return max(0.0, rem)

    def effective_timeout(self, cap_s: float | None = None) -> float:
        rem = self.remaining_time()
        if cap_s is not None:
            return max(0.0, min(rem, float(cap_s)))
        return rem

    def _check_node_timeout(self) -> None:
        if self.node_cancel_event.is_set():
            raise SubtaskTimeoutError(f"Subtask {self.subtask_id} node timeout exceeded")
        if self.node_deadline is not None and self._clock() >= self.node_deadline:
            self.node_cancel_event.set()
            raise SubtaskTimeoutError(f"Subtask {self.subtask_id} node timeout exceeded")

    def check_cancelled(self) -> None:
        self.budget.check_active()
        self._check_node_timeout()

    def reserve_model_call(self, estimated_tokens: int = 0) -> None:
        self._check_node_timeout()
        self.budget.reserve_model_call(estimated_tokens)

    def save_task_memory(self, *, tags: str, body: str, source: str = "") -> dict[str, Any]:
        if self.memory is None:
            return {"ok": False, "error": "memory_not_configured"}
        return self.memory.manage("save", self.scope, self.cid, {
            "kind": "task",
            "task_id": self.subtask_id,
            "workspace": self.workspace,
            "tags": tags,
            "body": body,
            "source": source or f"Subtask:{self.subtask_id}",
        })

    def retrieve_memory(self, query: str, *, max_items: int = 3, max_chars: int = 1200) -> list[dict[str, Any]]:
        if self.memory is None:
            return []
        return self.memory.retrieve(
            self.scope,
            self.cid,
            query,
            task_id=self.subtask_id,
            workspace=self.workspace,
            max_items=max_items,
            max_chars=max_chars,
            include_meta=True,
        )

    def save_long_term_memory(
        self,
        *,
        kind: str,
        tags: str,
        body: str,
        verified: bool,
        step_state: str = "verified",
        source: str = "",
    ) -> dict[str, Any]:
        if self.memory is None:
            return {"ok": False, "error": "memory_not_configured"}
        return self.memory.manage("save", self.scope, self.cid, {
            "kind": kind,
            "workspace": self.workspace if kind == "workspace" else "",
            "tags": tags,
            "body": body,
            "source": source or f"Subtask:{self.subtask_id}",
            "verified": bool(verified),
            "step_state": step_state,
        })


@dataclass
class MultiAgentRunResult:
    ok: bool
    mode: str
    results: dict[str, SubtaskResult]
    verified_outputs: dict[str, Any]
    failed_subtasks: list[str]
    skipped_subtasks: list[str]
    cancelled_subtasks: list[str]
    budget: dict[str, Any]
    used_worker_threads: int = 0
    stop_reason: str = ""
    timed_out_subtasks: list[str] = field(default_factory=list)
    uncooperative_workers: list[str] = field(default_factory=list)


def _topo_order(subtasks: list[SubtaskSpec], by_id: dict[str, SubtaskSpec]) -> list[SubtaskSpec]:
    """Stable topological order so a dependent never runs before its dependencies."""
    indeg = {st.subtask_id: 0 for st in subtasks}
    children: dict[str, list[str]] = {st.subtask_id: [] for st in subtasks}
    for st in subtasks:
        for dep in st.depends_on:
            indeg[st.subtask_id] += 1
            children[dep].append(st.subtask_id)
    ready = [st.subtask_id for st in subtasks if indeg[st.subtask_id] == 0]
    ordered: list[SubtaskSpec] = []
    while ready:
        cur = ready.pop(0)
        ordered.append(by_id[cur])
        for nxt in children[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
    if len(ordered) != len(subtasks):
        raise ValueError("Subtask dependency graph contains a cycle")
    return ordered


def _validate_dag(subtasks: list[SubtaskSpec]) -> dict[str, SubtaskSpec]:
    by_id: dict[str, SubtaskSpec] = {}
    for st in subtasks:
        if not isinstance(st.subtask_id, str) or not _SUBTASK_ID_RE.fullmatch(st.subtask_id):
            raise ValueError(f"Invalid subtask_id: {st.subtask_id!r}")
        if st.subtask_id in by_id:
            raise ValueError(f"Duplicate subtask_id: {st.subtask_id}")
        by_id[st.subtask_id] = st
    indeg: dict[str, int] = {sid: 0 for sid in by_id}
    children: dict[str, list[str]] = {sid: [] for sid in by_id}
    for st in subtasks:
        for dep in st.depends_on:
            if dep not in by_id:
                raise ValueError(f"Subtask {st.subtask_id} depends on unknown subtask {dep}")
            indeg[st.subtask_id] += 1
            children[dep].append(st.subtask_id)
    queue = [sid for sid, d in indeg.items() if d == 0]
    visited = 0
    while queue:
        cur = queue.pop()
        visited += 1
        for nxt in children[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if visited != len(by_id):
        raise ValueError("Subtask dependency graph contains a cycle")
    return by_id


class MultiAgentScheduler:
    """Bounded-parallel, budget-guarded, evidence-verified multi-agent scheduler."""

    def __init__(
        self,
        *,
        scope: str,
        cid: str,
        workspace: str = "",
        config: Mapping[str, Any] | None = None,
        memory: Any = None,
        task_engine: Any = None,
        cancel_event: threading.Event | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.scope = str(scope)
        self.cid = str(cid)
        self.workspace = str(workspace)
        self.config = normalize_multi_agent_config(config)
        self.memory = memory
        self.task_engine = task_engine
        self.cancel_event = cancel_event if cancel_event is not None else threading.Event()
        self._clock = clock

    def _build_context(self, st: SubtaskSpec, upstream_evidence: Mapping[str, Any]) -> str:
        mem_items: list[dict[str, Any]] = []
        if self.memory is not None:
            query = st.memory_query or st.goal
            mem_items = self.memory.retrieve(
                self.scope,
                self.cid,
                query,
                task_id=st.subtask_id,
                workspace=self.workspace,
                max_items=3,
                max_chars=1200,
                include_meta=True,
            )
        evidence_lines = [f"{k}: {v}" for k, v in sorted(upstream_evidence.items())]
        packed = assemble_context(
            intent=st.goal,
            evidence=evidence_lines,
            memories=mem_items,
            char_budget=2400,
        )
        return str(packed.get("text", ""))

    def _compute_node_deadline(self, st: SubtaskSpec, budget: SharedMultiAgentBudget) -> float:
        cfg_limit = float(self.config["nodeTimeoutSec"])
        raw_node = min(float(st.timeout_s), cfg_limit) if st.timeout_s is not None else cfg_limit
        node_limit = max(0.005, raw_node)
        eff = max(0.0, min(node_limit, budget.remaining_time()))
        return self._clock() + eff

    def _execute_one(
        self,
        st: SubtaskSpec,
        budget: SharedMultiAgentBudget,
        upstream_evidence: dict[str, Any],
        *,
        node_cancel_event: threading.Event | None = None,
        node_deadline: float | None = None,
        start_box: list[float | None] | None = None,
    ) -> SubtaskResult:
        started = self._clock()
        node_ev = node_cancel_event if node_cancel_event is not None else threading.Event()
        deadline = node_deadline if node_deadline is not None else self._compute_node_deadline(st, budget)
        if start_box is not None:
            start_box[0] = started
            start_box[1] = deadline
        try:
            budget.check_active()
        except (SubtaskCancelledError, BudgetExhaustedError) as exc:
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="cancelled",
                error=str(exc),
                stop_reason=budget.stop_reason or "cancelled",
                elapsed_s=round(self._clock() - started, 4),
            )

        step_id = None
        if self.task_engine is not None and st.action is not None:
            gate = self.task_engine.before_tool(dict(st.action))
            decision = gate.get("decision")
            if decision == "skip_verified":
                return SubtaskResult(
                    subtask_id=st.subtask_id,
                    state="verified",
                    output=gate.get("message", "skipped_verified"),
                    evidence={"step_id": gate.get("step_id", ""), "reused": True},
                    elapsed_s=round(self._clock() - started, 4),
                )
            if decision in ("pause", "stop"):
                return SubtaskResult(
                    subtask_id=st.subtask_id,
                    state="paused" if decision == "pause" else "failed",
                    error=str(gate.get("message", decision)),
                    stop_reason=str(gate.get("stop_reason", decision)),
                    elapsed_s=round(self._clock() - started, 4),
                )
            step_id = gate.get("step_id")

        assembled = self._build_context(st, upstream_evidence)
        rt = SubtaskRuntime(
            subtask_id=st.subtask_id,
            scope=self.scope,
            cid=self.cid,
            workspace=self.workspace,
            assembled_context=assembled,
            budget=budget,
            memory=self.memory,
            task_engine=self.task_engine,
            upstream_evidence=dict(upstream_evidence),
            node_cancel_event=node_ev,
            node_deadline=deadline,
            _clock=self._clock,
        )
        try:
            rt.check_cancelled()
            raw = st.runner(rt)
        except SubtaskTimeoutError as exc:
            node_ev.set()
            if self.task_engine is not None and step_id is not None:
                self.task_engine.after_tool_error(step_id, exc)
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="timeout",
                error=str(exc),
                stop_reason="node_timeout",
                elapsed_s=round(self._clock() - started, 4),
                context_chars=len(assembled),
            )
        except SubtaskCancelledError as exc:
            if self.task_engine is not None and step_id is not None:
                self.task_engine.after_tool_error(step_id, exc)
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="cancelled",
                error=str(exc),
                stop_reason=budget.stop_reason or "cancelled",
                elapsed_s=round(self._clock() - started, 4),
                context_chars=len(assembled),
            )
        except BudgetExhaustedError as exc:
            if self.task_engine is not None and step_id is not None:
                self.task_engine.after_tool_error(step_id, exc)
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="cancelled",
                error=str(exc),
                stop_reason=budget.stop_reason or "budget_exceeded",
                elapsed_s=round(self._clock() - started, 4),
                context_chars=len(assembled),
            )
        except PermissionError as exc:
            budget.cancel("approval_denied")
            if self.task_engine is not None and step_id is not None:
                self.task_engine.after_tool_error(step_id, exc)
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="paused",
                error=str(exc),
                stop_reason="approval_denied",
                elapsed_s=round(self._clock() - started, 4),
                context_chars=len(assembled),
            )
        except Exception as exc:
            if self.task_engine is not None and step_id is not None:
                self.task_engine.after_tool_error(step_id, exc)
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="failed",
                error=str(exc),
                stop_reason="subtask_error",
                elapsed_s=round(self._clock() - started, 4),
                context_chars=len(assembled),
            )

        if node_ev.is_set():
            if self.task_engine is not None and step_id is not None:
                self.task_engine.after_tool_error(step_id, SubtaskTimeoutError("node_timeout"))
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="timeout",
                error=f"Subtask {st.subtask_id} node timeout exceeded",
                stop_reason="node_timeout",
                elapsed_s=round(self._clock() - started, 4),
                context_chars=len(assembled),
            )

        res_dict = raw if isinstance(raw, Mapping) else {}
        verified_flag = bool(res_dict.get("verified", False))
        evidence = res_dict.get("evidence")
        has_evidence = bool(evidence)
        is_verified = verified_flag and has_evidence
        if self.task_engine is not None and step_id is not None:
            te_res = self.task_engine.after_tool_success(
                step_id,
                verified=is_verified,
                evidence=evidence if is_verified else None,
            )
            if not te_res.get("ok"):
                return SubtaskResult(
                    subtask_id=st.subtask_id,
                    state="paused",
                    output=res_dict.get("output"),
                    evidence=None,
                    error="evidence_or_persistence_rejected",
                    stop_reason=str(te_res.get("stop_reason", "unverified_evidence")),
                    elapsed_s=round(self._clock() - started, 4),
                    context_chars=len(assembled),
                )

        if not is_verified:
            return SubtaskResult(
                subtask_id=st.subtask_id,
                state="failed",
                output=res_dict.get("output"),
                evidence=None,
                error=str(res_dict.get("error", "missing_verified_evidence")),
                stop_reason="unverified_evidence",
                elapsed_s=round(self._clock() - started, 4),
                context_chars=len(assembled),
            )

        return SubtaskResult(
            subtask_id=st.subtask_id,
            state="verified",
            output=res_dict.get("output"),
            evidence=evidence,
            elapsed_s=round(self._clock() - started, 4),
            context_chars=len(assembled),
        )

    def run(self, subtasks: Iterable[SubtaskSpec]) -> MultiAgentRunResult:
        specs = list(subtasks)
        by_id = _validate_dag(specs)
        budget = SharedMultiAgentBudget(
            max_total_requests=self.config["maxTotalRequests"],
            max_total_tokens=self.config["maxTotalTokens"],
            task_timeout_s=self.config["taskTimeoutSec"],
            cancel_event=self.cancel_event,
            clock=self._clock,
        )

        if (not self.config["enabled"]) or len(specs) <= 1:
            results: dict[str, SubtaskResult] = {}
            for st in _topo_order(specs, by_id):
                if any(d not in results or results[d].state != "verified" for d in st.depends_on):
                    results[st.subtask_id] = SubtaskResult(
                        subtask_id=st.subtask_id,
                        state="skipped",
                        stop_reason="dependency_failed",
                    )
                    continue
                up = {d: results[d].evidence for d in st.depends_on if d in results}
                results[st.subtask_id] = self._execute_one(st, budget, up)
            return self._summarize("single_fast_path", results, budget, used_worker_threads=0)

        locks = ResourceLockManager()
        results = {}
        pending = [st.subtask_id for st in specs]
        # running: fut -> (spec, node_ev, start_box=[started_at, node_deadline])
        running: dict[Future[SubtaskResult], tuple[SubtaskSpec, threading.Event, list[float | None]]] = {}
        # detached: uncooperative/cancelled futures still occupying a worker thread or lock
        detached: dict[Future[SubtaskResult], SubtaskSpec] = {}
        max_workers = min(self.config["maxWorkers"], len(specs))
        had_uncooperative = False
        stall_started_at: float | None = None

        def _prune_detached() -> bool:
            freed = False
            for dfut in [f for f in detached if f.done()]:
                detached.pop(dfut, None)
                freed = True
            return freed

        def _detached_holds_conflict(st: SubtaskSpec) -> bool:
            if not detached:
                return False
            st_r = set(st.reads)
            st_w = set(st.writes)
            if not st_r and not st_w:
                return False
            for dst in detached.values():
                dw = set(dst.writes)
                dr = set(dst.reads)
                if (st_r & dw) or (st_w & (dw | dr)):
                    return True
            return False

        pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="lume-ma")
        try:
            while pending or running:
                if _prune_detached():
                    stall_started_at = None

                if budget.cancel_event.is_set() or budget.remaining_time() <= 0:
                    if budget.remaining_time() <= 0:
                        budget.cancel("timeout")
                    else:
                        budget.cancel("cancelled")
                    reason = budget.stop_reason or "cancelled"
                    now = self._clock()
                    for fut, (st, node_ev, sbox) in list(running.items()):
                        running.pop(fut)
                        node_ev.set()
                        if fut.done():
                            locks.release(st.reads, st.writes)
                            try:
                                results[st.subtask_id] = fut.result()
                            except Exception as exc:
                                results[st.subtask_id] = SubtaskResult(
                                    subtask_id=st.subtask_id,
                                    state="cancelled",
                                    error=str(exc),
                                    stop_reason=reason,
                                    elapsed_s=round(max(0.0, now - (sbox[0] or now)), 4),
                                )
                        else:
                            had_uncooperative = True
                            detached[fut] = st
                            fut.add_done_callback(lambda _f, r=st.reads, w=st.writes: locks.release(r, w))
                            results[st.subtask_id] = SubtaskResult(
                                subtask_id=st.subtask_id,
                                state="cancelled",
                                error=reason,
                                stop_reason=reason,
                                elapsed_s=round(max(0.0, now - (sbox[0] or now)), 4),
                            )
                    for sid in pending:
                        results[sid] = SubtaskResult(
                            subtask_id=sid,
                            state="cancelled",
                            stop_reason=reason,
                        )
                    pending = []
                    break

                still_pending: list[str] = []
                for sid in pending:
                    st = by_id[sid]
                    dep_states = [results[d].state for d in st.depends_on if d in results]
                    if any(s != "verified" for s in dep_states):
                        results[sid] = SubtaskResult(
                            subtask_id=sid,
                            state="skipped",
                            stop_reason="dependency_failed",
                        )
                        continue
                    still_pending.append(sid)
                pending = still_pending

                next_pending: list[str] = []
                for sid in pending:
                    # Strictly respect real free worker slots (excluding detached zombies).
                    if len(running) + len(detached) >= max_workers:
                        next_pending.append(sid)
                        continue
                    st = by_id[sid]
                    if not all(d in results and results[d].state == "verified" for d in st.depends_on):
                        next_pending.append(sid)
                        continue
                    if not locks.try_acquire(st.reads, st.writes):
                        next_pending.append(sid)
                        continue
                    up = {d: results[d].evidence for d in st.depends_on}
                    node_ev = threading.Event()
                    sbox: list[float | None] = [None, None]
                    fut = pool.submit(
                        self._execute_one,
                        st,
                        budget,
                        up,
                        node_cancel_event=node_ev,
                        start_box=sbox,
                    )
                    running[fut] = (st, node_ev, sbox)
                    stall_started_at = None
                pending = next_pending

                if not running:
                    if pending and detached:
                        now = self._clock()
                        if stall_started_at is None:
                            stall_started_at = now
                        wait_cap = min(float(self.config["nodeTimeoutSec"]), budget.remaining_time())
                        elapsed_stall = now - stall_started_at
                        if elapsed_stall < wait_cap and not budget.cancel_event.is_set():
                            slice_s = min(0.015, max(0.002, wait_cap - elapsed_stall))
                            wait(detached.keys(), timeout=slice_s, return_when=FIRST_COMPLETED)
                            continue
                        # Still blocked by detached uncooperative workers after waiting within budget.
                        for sid in pending:
                            st = by_id[sid]
                            if _detached_holds_conflict(st):
                                results[sid] = SubtaskResult(
                                    subtask_id=sid,
                                    state="failed",
                                    stop_reason="resource_lock_blocked",
                                    error="resource lock held by timed-out uncooperative worker",
                                )
                            else:
                                results[sid] = SubtaskResult(
                                    subtask_id=sid,
                                    state="failed",
                                    stop_reason="worker_pool_saturated",
                                    error="all worker slots occupied by timed-out uncooperative workers",
                                )
                        pending = []
                    break

                now = self._clock()
                active_deadlines = [sbox[1] for (_st, _ev, sbox) in running.values() if sbox[1] is not None]
                nearest_node = min((max(0.0, dl - now) for dl in active_deadlines), default=0.015)
                wait_timeout = min(0.015, max(0.002, min(nearest_node, budget.remaining_time())))
                done, _ = wait(running.keys(), timeout=wait_timeout, return_when=FIRST_COMPLETED)
                now = self._clock()
                if budget.remaining_time() <= 0:
                    budget.cancel("timeout")
                elif budget.cancel_event.is_set():
                    budget.cancel("cancelled")

                for fut in done:
                    st, _node_ev, _sbox = running.pop(fut)
                    locks.release(st.reads, st.writes)
                    try:
                        res = fut.result()
                    except Exception as exc:
                        res = SubtaskResult(
                            subtask_id=st.subtask_id,
                            state="failed",
                            error=str(exc),
                            stop_reason="worker_exception",
                        )
                    results[st.subtask_id] = res

                # Enforce per-node deadlines only for nodes that have actually started executing.
                expired = [
                    fut for fut, (_st, _ev, sbox) in running.items()
                    if sbox[1] is not None and now >= sbox[1]
                ]
                for fut in expired:
                    st, node_ev, sbox = running.pop(fut)
                    node_ev.set()
                    started_at = sbox[0] if sbox[0] is not None else now
                    if fut.done():
                        locks.release(st.reads, st.writes)
                        try:
                            res = fut.result()
                        except Exception as exc:
                            res = SubtaskResult(
                                subtask_id=st.subtask_id,
                                state="timeout",
                                error=str(exc),
                                stop_reason="node_timeout",
                                elapsed_s=round(max(0.0, now - started_at), 4),
                            )
                        results[st.subtask_id] = res
                    else:
                        had_uncooperative = True
                        detached[fut] = st
                        fut.add_done_callback(lambda _f, r=st.reads, w=st.writes: locks.release(r, w))
                        results[st.subtask_id] = SubtaskResult(
                            subtask_id=st.subtask_id,
                            state="timeout",
                            error=f"Subtask {st.subtask_id} node timeout exceeded (uncooperative worker)",
                            stop_reason="node_timeout",
                            elapsed_s=round(max(0.0, now - started_at), 4),
                            uncooperative_worker=True,
                        )
        finally:
            pool.shutdown(wait=not had_uncooperative, cancel_futures=True)

        for sid in pending:
            if sid not in results:
                results[sid] = SubtaskResult(
                    subtask_id=sid,
                    state="failed",
                    stop_reason="unscheduled",
                    error="subtask was not scheduled",
                )
        return self._summarize("multi_agent_dag", results, budget, used_worker_threads=max_workers)

    def _summarize(
        self,
        mode: str,
        results: dict[str, SubtaskResult],
        budget: SharedMultiAgentBudget,
        *,
        used_worker_threads: int,
    ) -> MultiAgentRunResult:
        verified_outputs: dict[str, Any] = {}
        failed: list[str] = []
        skipped: list[str] = []
        cancelled: list[str] = []
        timed_out: list[str] = []
        uncooperative: list[str] = []
        for sid, r in results.items():
            if r.uncooperative_worker:
                uncooperative.append(sid)
            if r.state == "verified":
                verified_outputs[sid] = r.output
            elif r.state == "skipped":
                skipped.append(sid)
            elif r.state == "cancelled":
                cancelled.append(sid)
            elif r.state == "timeout":
                timed_out.append(sid)
            else:
                failed.append(sid)
        all_ok = bool(results) and not failed and not skipped and not cancelled and not timed_out
        snap = budget.snapshot()
        return MultiAgentRunResult(
            ok=all_ok,
            mode=mode,
            results=results,
            verified_outputs=verified_outputs,
            failed_subtasks=failed,
            skipped_subtasks=skipped,
            cancelled_subtasks=cancelled,
            budget=snap,
            used_worker_threads=used_worker_threads,
            stop_reason=snap["stop_reason"],
            timed_out_subtasks=timed_out,
            uncooperative_workers=uncooperative,
        )
