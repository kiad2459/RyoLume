"""Pure-stdlib bounded-parallel DAG task scheduler with R/W resource locks,
strict evidence verification, atomic persistent ledger, and cooperative cancellation.

Design boundaries:
- Zero third-party dependencies (stdlib only).
- Does not modify existing studio_task_graph / studio_scoped_tools permissions.
- Task runners are code-registered callables, never arbitrary model text.
- No automatic replay of interrupted or existing run directories.
- Cooperative cancellation only: Python threads are never force-killed, and
  an in-flight worker is awaited rather than claimed stopped prematurely.
"""
from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
from typing import Any, Callable, Iterable, Mapping

SCHEMA_VERSION = 1
DEFAULT_MAX_WORKERS = 2
HARD_MAX_WORKERS = 8
DEFAULT_MAX_NODES = 64
HARD_MAX_NODES = 256
DEFAULT_MAX_BYTES = 40_000

ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
RUN_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
RESOURCE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$")
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")

# Matches the same credential patterns as account_access.SECRET_VALUE
# without importing modules that pull in optional runtime dependencies.
SECRET_VALUE_RE = re.compile(
    r"""(?:api[_ -]?key|password|passwd|secret|access[_ -]?token|口令|密钥|密码)["']?\s*[:=]\s*["']?[^'"\s,;]{8,}|"""
    r"\b(?:authorization\s*:\s*)?bearer\s+[A-Za-z0-9._~+/=-]{12,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-[A-Za-z0-9_-]{16,}",
    re.I,
)

NODE_STATES = frozenset(
    {"pending", "running", "verified", "failed", "cancelled", "blocked", "interrupted"}
)
TERMINAL_NODE_STATES = frozenset(
    {"verified", "failed", "cancelled", "blocked", "interrupted"}
)
RUN_STATES = frozenset(
    {"pending", "running", "verified", "partial", "failed", "cancelled", "interrupted"}
)
ALLOWED_EVIDENCE_TYPES = frozenset(
    {"artifact_readback", "read_receipt", "compute_receipt", "verification_receipt"}
)

_PLAN_KEYS = frozenset(
    {"schema", "plan_id", "max_workers", "budget", "nodes", "approval_digest", "capabilities", "scope"}
)
_BUDGET_KEYS = frozenset({"max_nodes", "max_operations", "max_workers"})
_NODE_KEYS = frozenset(
    {"id", "agent_id", "operation", "depends_on", "reads", "writes", "max_ops", "payload", "expected_evidence_type"}
)

_THREAD_STATE = threading.local()


class SchedulerError(ValueError):
    """Raised when a task plan, resource scope, receipt, or lifecycle check fails."""


class CancelledTaskError(SchedulerError):
    """Raised by a cooperative task callable when cancellation is observed."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def compute_plan_digest(plan: Mapping[str, Any]) -> str:
    """Compute SHA-256 digest of a plan excluding any existing approval_digest."""
    if not isinstance(plan, Mapping):
        raise SchedulerError("Plan must be a mapping")
    body = {k: v for k, v in plan.items() if k != "approval_digest"}
    try:
        raw = canonical_json(body).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SchedulerError("Plan is not strictly JSON-serializable") from exc
    return sha256_bytes(raw)


def _is_strict_int(value: Any) -> bool:
    return type(value) is int


def _check_safe_id(value: Any, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise SchedulerError(f"Invalid {label}")
    if ".." in value or value.endswith(".") or "/" in value or "\\" in value or "\x00" in value:
        raise SchedulerError(f"Unsafe {label}")
    return value


def _check_resource_id(value: Any) -> str:
    if not isinstance(value, str) or not RESOURCE_ID_RE.fullmatch(value):
        raise SchedulerError("Invalid resource ID")
    if ".." in value or value.endswith(".") or "/" in value or "\\" in value or "\x00" in value:
        raise SchedulerError("Path traversal or unsafe character in resource ID")
    # Reject Windows drive-letter style identifiers such as "C:foo"
    if len(value) >= 2 and value[1] == ":" and value[0].isalpha():
        raise SchedulerError("Drive-letter resource ID is not permitted")
    return value


def _contains_secret(text: str, known_secrets: tuple[str, ...] = ()) -> bool:
    if SECRET_VALUE_RE.search(text):
        return True
    for secret in known_secrets:
        if secret and len(secret) >= 6 and secret in text:
            return True
    return False


def _scrub_error(text: Any, known_secrets: tuple[str, ...] = (), limit: int = 400) -> str:
    msg = str(text or "Task execution failed")
    for secret in known_secrets:
        if secret and len(secret) >= 4:
            msg = msg.replace(secret, "[REDACTED]")
    msg = SECRET_VALUE_RE.sub("[REDACTED]", msg)
    msg = "".join(ch if (ord(ch) >= 32 or ch == " ") else " " for ch in msg).strip()
    return msg[:limit] or "Task execution failed"


def _scan_json_value(value: Any, label: str, known_secrets: tuple[str, ...] = (), depth: int = 0) -> None:
    if depth > 12:
        raise SchedulerError(f"{label} nesting exceeds limit")
    if value is None or isinstance(value, (bool, int, float)):
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            raise SchedulerError(f"{label} contains non-finite float")
        return
    if isinstance(value, str):
        if _contains_secret(value, known_secrets):
            raise SchedulerError(f"{label} contains potential credential material")
        return
    if isinstance(value, list):
        if len(value) > 512:
            raise SchedulerError(f"{label} list exceeds limit")
        for item in value:
            _scan_json_value(item, label, known_secrets, depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > 256:
            raise SchedulerError(f"{label} object exceeds limit")
        for k, v in value.items():
            if not isinstance(k, str):
                raise SchedulerError(f"{label} keys must be strings")
            if _contains_secret(k, known_secrets):
                raise SchedulerError(f"{label} key contains potential credential material")
            _scan_json_value(v, label, known_secrets, depth + 1)
        return
    raise SchedulerError(f"{label} must be strictly JSON-serializable")


def _safe_child(parent: Path, name: str, *, create_dir: bool = False) -> Path:
    """Resolve a single safe child component without following symlinks or reparse points."""
    raw_parent = Path(parent)
    if not raw_parent.exists() or not raw_parent.is_dir():
        raise SchedulerError("Storage boundary is not an existing directory")
    if raw_parent.is_symlink() or getattr(raw_parent.lstat(), "st_file_attributes", 0) & 1024:
        raise SchedulerError("Linked storage directory is not permitted")
    # Resolve Windows 8.3 short names (e.g. ADMINI~1) while still rejecting link escapes below.
    resolved_parent = raw_parent.resolve()
    if resolved_parent.is_symlink() or getattr(resolved_parent.lstat(), "st_file_attributes", 0) & 1024:
        raise SchedulerError("Linked storage directory is not permitted")
    _check_safe_id(name, RUN_ID_RE if create_dir else ID_RE, "storage name")
    target = resolved_parent / name
    try:
        info = target.lstat()
    except FileNotFoundError:
        if create_dir:
            target.mkdir()  # exclusive creation, never reuse an existing run directory
        return target
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & 1024
        or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)
    ):
        raise SchedulerError("Linked storage path is not permitted")
    if target.resolve() != target:
        raise SchedulerError("Storage path escapes boundary")
    if create_dir:
        raise SchedulerError("Run directory already exists; no automatic replay")
    return target


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    """Write JSON atomically via temp file + fsync + os.replace."""
    parent = path.parent
    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".ledger-", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _read_json_dict(path: Path, max_bytes: int = 4_000_000) -> dict[str, Any]:
    if not path.is_file():
        raise SchedulerError("Ledger record does not exist")
    info = path.lstat()
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & 1024
        or not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_size > max_bytes
    ):
        raise SchedulerError("Ledger record cannot be read safely")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise SchedulerError("Ledger record is corrupted or unreadable") from exc
    if not isinstance(data, dict):
        raise SchedulerError("Ledger record must be a JSON object")
    return data


@dataclass(frozen=True)
class EvidenceReceipt:
    """Typed, validated proof returned by a registered task executor."""

    evidence_type: str
    method: str
    proof: dict[str, Any]
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_type": self.evidence_type,
            "method": self.method,
            "proof": deepcopy(self.proof),
            "summary": self.summary,
        }


def validate_receipt(
    receipt: Any,
    *,
    expected_evidence_type: str | None = None,
    known_secrets: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate that a task returned a real, typed EvidenceReceipt without secrets."""
    if not isinstance(receipt, EvidenceReceipt):
        raise SchedulerError("Task must return an EvidenceReceipt instance")
    if not isinstance(receipt.evidence_type, str) or receipt.evidence_type not in ALLOWED_EVIDENCE_TYPES:
        raise SchedulerError("Invalid evidence_type in receipt")
    if expected_evidence_type and receipt.evidence_type != expected_evidence_type:
        raise SchedulerError(
            f"Evidence type mismatch: expected {expected_evidence_type}, got {receipt.evidence_type}"
        )
    if not isinstance(receipt.method, str) or not receipt.method.strip() or len(receipt.method) > 120:
        raise SchedulerError("Receipt method must be a non-empty string")
    if _contains_secret(receipt.method, known_secrets):
        raise SchedulerError("Receipt method contains potential credential material")
    if not isinstance(receipt.proof, dict) or not receipt.proof:
        raise SchedulerError("Receipt proof must be a non-empty dict")
    _scan_json_value(receipt.proof, "receipt.proof", known_secrets)
    if not isinstance(receipt.summary, str) or len(receipt.summary) > 1000:
        raise SchedulerError("Receipt summary must be a bounded string")
    if _contains_secret(receipt.summary, known_secrets):
        raise SchedulerError("Receipt summary contains potential credential material")

    if receipt.evidence_type == "artifact_readback":
        sha = receipt.proof.get("sha256")
        size = receipt.proof.get("bytes")
        target = receipt.proof.get("path") or receipt.proof.get("filename")
        if not isinstance(sha, str) or not DIGEST_RE.fullmatch(sha):
            raise SchedulerError("artifact_readback proof requires a valid sha256 digest")
        if not _is_strict_int(size) or size < 0:
            raise SchedulerError("artifact_readback proof requires non-negative integer bytes")
        if not isinstance(target, str) or not target.strip():
            raise SchedulerError("artifact_readback proof requires path or filename")

    return receipt.to_dict()


def verify_file_readback(
    directory: str | Path,
    filename: str,
    *,
    expected_sha256: str | None = None,
    expected_bytes: int | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> EvidenceReceipt:
    """Read back a real local regular file and return a verified artifact_readback receipt."""
    target = _safe_child(Path(directory), filename, create_dir=False)
    if not target.is_file():
        raise SchedulerError("Artifact file does not exist")
    with target.open("rb") as f:
        info = os.fstat(f.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 1024
        ):
            raise SchedulerError("Artifact file is not a regular unlinked file")
        if info.st_size > max_bytes:
            raise SchedulerError("Artifact exceeds maximum allowed size")
        raw = f.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise SchedulerError("Artifact exceeds maximum allowed size")
    actual_sha = sha256_bytes(raw)
    if expected_bytes is not None and len(raw) != expected_bytes:
        raise SchedulerError("Artifact size verification failed")
    if expected_sha256 is not None and actual_sha != expected_sha256:
        raise SchedulerError("Artifact digest verification failed")
    return EvidenceReceipt(
        evidence_type="artifact_readback",
        method="readback-sha256",
        proof={
            "filename": filename,
            "path": str(target),
            "bytes": len(raw),
            "sha256": actual_sha,
        },
        summary=f"Verified {filename} ({len(raw)} bytes)",
    )


@dataclass(frozen=True)
class ExecutionContext:
    """Read-only execution context passed to a registered operation callable."""

    run_id: str
    plan_digest: str
    node_id: str
    agent_id: str
    operation: str
    read_resources: tuple[str, ...]
    write_resources: tuple[str, ...]
    dependency_receipts: dict[str, dict[str, Any]]
    payload: dict[str, Any]
    cancel_event: threading.Event
    budget_remaining: int

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise CancelledTaskError("Cancelled by caller")


class ResourceLockManager:
    """Exact read/write lock manager allowing parallel readers and exclusive writers.

    Uses non-blocking atomic try_acquire under a single mutex so blocked nodes never
    occupy ThreadPoolExecutor worker threads and locks cannot be acquired out of order.
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._readers: dict[str, int] = {}
        self._writers: dict[str, int] = {}

    def try_acquire(self, reads: Iterable[str], writes: Iterable[str]) -> bool:
        r_keys = tuple(sorted(set(reads)))
        w_keys = tuple(sorted(set(writes)))
        with self._guard:
            for r in r_keys:
                if self._writers.get(r, 0) > 0:
                    return False
            for w in w_keys:
                if self._writers.get(w, 0) > 0 or self._readers.get(w, 0) > 0:
                    return False
            for r in r_keys:
                self._readers[r] = self._readers.get(r, 0) + 1
            for w in w_keys:
                self._writers[w] = self._writers.get(w, 0) + 1
            return True

    def release(self, reads: Iterable[str], writes: Iterable[str]) -> None:
        r_keys = tuple(sorted(set(reads)))
        w_keys = tuple(sorted(set(writes)))
        with self._guard:
            for r in r_keys:
                count = self._readers.get(r, 0)
                if count <= 1:
                    self._readers.pop(r, None)
                else:
                    self._readers[r] = count - 1
            for w in w_keys:
                count = self._writers.get(w, 0)
                if count <= 1:
                    self._writers.pop(w, None)
                else:
                    self._writers[w] = count - 1


def validate_plan(
    plan: Mapping[str, Any],
    *,
    allowed_operations: Iterable[str] | None = None,
    require_approval_digest: bool = False,
    known_secrets: Iterable[str] = (),
) -> dict[str, Any]:
    """Validate a DAG plan strictly before any node executes.

    Returns an isolated deep-copied normalized plan dict with a computed `plan_digest`.
    """
    secrets = tuple(known_secrets)
    if not isinstance(plan, Mapping):
        raise SchedulerError("Plan must be a mapping")
    _scan_json_value(dict(plan), "plan", secrets)
    unknown_keys = set(plan.keys()) - _PLAN_KEYS
    if unknown_keys:
        raise SchedulerError(f"Unknown plan keys: {sorted(unknown_keys)}")
    for req in ("schema", "plan_id", "max_workers", "budget", "nodes"):
        if req not in plan:
            raise SchedulerError(f"Missing required plan field: {req}")

    if not _is_strict_int(plan["schema"]) or plan["schema"] != SCHEMA_VERSION:
        raise SchedulerError(f"Unsupported plan schema version: {plan['schema']!r}")
    plan_id = _check_safe_id(plan["plan_id"], ID_RE, "plan_id")

    max_workers = plan["max_workers"]
    if not _is_strict_int(max_workers) or not (1 <= max_workers <= HARD_MAX_WORKERS):
        raise SchedulerError(f"max_workers must be an integer in 1..{HARD_MAX_WORKERS}")

    budget = plan["budget"]
    if not isinstance(budget, Mapping):
        raise SchedulerError("budget must be a mapping")
    unknown_budget = set(budget.keys()) - _BUDGET_KEYS
    if unknown_budget:
        raise SchedulerError(f"Unknown budget keys: {sorted(unknown_budget)}")
    for req in ("max_nodes", "max_operations", "max_workers"):
        if req not in budget:
            raise SchedulerError(f"Missing required budget field: {req}")
        val = budget[req]
        if not _is_strict_int(val) or val < 1:
            raise SchedulerError(f"budget.{req} must be a positive integer")
    if budget["max_nodes"] > HARD_MAX_NODES:
        raise SchedulerError(f"budget.max_nodes exceeds hard cap {HARD_MAX_NODES}")
    if budget["max_workers"] > HARD_MAX_WORKERS:
        raise SchedulerError(f"budget.max_workers exceeds hard cap {HARD_MAX_WORKERS}")
    if max_workers > budget["max_workers"]:
        raise SchedulerError("Plan max_workers exceeds budget.max_workers")

    scope = plan.get("scope", "isolated-dag-run")
    if not isinstance(scope, str) or not scope.strip() or len(scope) > 200:
        raise SchedulerError("Invalid plan scope")
    if _contains_secret(scope, secrets):
        raise SchedulerError("Plan scope contains potential credential material")

    capabilities = plan.get("capabilities")
    norm_caps: dict[str, list[str]] | None = None
    if capabilities is not None:
        if not isinstance(capabilities, Mapping):
            raise SchedulerError("capabilities must be a mapping of agent_id to operation list")
        norm_caps = {}
        for agent_id, ops in capabilities.items():
            clean_agent = _check_safe_id(agent_id, ID_RE, "capability agent_id")
            if not isinstance(ops, list) or not all(isinstance(o, str) for o in ops):
                raise SchedulerError("capabilities entries must be lists of operation names")
            norm_caps[clean_agent] = sorted({_check_safe_id(o, ID_RE, "capability operation") for o in ops})

    raw_nodes = plan["nodes"]
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise SchedulerError("Plan must contain at least one node")
    if len(raw_nodes) > budget["max_nodes"]:
        raise SchedulerError("Node count exceeds budget.max_nodes")

    allowed_ops_set = set(allowed_operations) if allowed_operations is not None else None

    seen_ids: set[str] = set()
    norm_nodes: list[dict[str, Any]] = []
    for raw in raw_nodes:
        if not isinstance(raw, Mapping):
            raise SchedulerError("Each node must be a mapping")
        unknown_node = set(raw.keys()) - _NODE_KEYS
        if unknown_node:
            raise SchedulerError(f"Unknown node keys: {sorted(unknown_node)}")
        for req in ("id", "agent_id", "operation", "depends_on", "reads", "writes"):
            if req not in raw:
                raise SchedulerError(f"Node missing required field: {req}")

        node_id = _check_safe_id(raw["id"], ID_RE, "node id")
        if node_id in seen_ids:
            raise SchedulerError(f"Duplicate node id: {node_id}")
        seen_ids.add(node_id)

        agent_id = _check_safe_id(raw["agent_id"], ID_RE, "agent_id")
        operation = _check_safe_id(raw["operation"], ID_RE, "operation")

        if allowed_ops_set is not None and operation not in allowed_ops_set:
            raise SchedulerError(f"Unregistered operation: {operation}")
        if norm_caps is not None:
            agent_ops = norm_caps.get(agent_id)
            if agent_ops is None or operation not in agent_ops:
                raise SchedulerError(f"Agent {agent_id!r} lacks capability for operation {operation!r}")

        deps_raw = raw["depends_on"]
        if not isinstance(deps_raw, list):
            raise SchedulerError(f"Node {node_id} depends_on must be a list")
        deps = [_check_safe_id(d, ID_RE, "dependency id") for d in deps_raw]
        if len(deps) != len(set(deps)):
            raise SchedulerError(f"Node {node_id} contains duplicate dependencies")
        if node_id in deps:
            raise SchedulerError(f"Node {node_id} cannot depend on itself")

        reads_raw = raw["reads"]
        writes_raw = raw["writes"]
        if not isinstance(reads_raw, list) or not isinstance(writes_raw, list):
            raise SchedulerError(f"Node {node_id} reads/writes must be lists")
        reads = sorted({_check_resource_id(r) for r in reads_raw})
        writes = sorted({_check_resource_id(w) for w in writes_raw})
        overlap = set(reads) & set(writes)
        if overlap:
            raise SchedulerError(
                f"Node {node_id} declares conflicting read and write on resource(s): {sorted(overlap)}"
            )

        max_ops = raw.get("max_ops", 1)
        if not _is_strict_int(max_ops) or max_ops != 1:
            raise SchedulerError(f"Node {node_id} max_ops must be integer 1 (no retries)")

        payload = raw.get("payload", {})
        if not isinstance(payload, dict):
            raise SchedulerError(f"Node {node_id} payload must be a dict")
        _scan_json_value(payload, f"node.{node_id}.payload", secrets)

        expected_ev = raw.get("expected_evidence_type")
        if expected_ev is not None:
            if not isinstance(expected_ev, str) or expected_ev not in ALLOWED_EVIDENCE_TYPES:
                raise SchedulerError(f"Node {node_id} has invalid expected_evidence_type")

        node_entry: dict[str, Any] = {
            "id": node_id,
            "agent_id": agent_id,
            "operation": operation,
            "depends_on": sorted(deps),
            "reads": reads,
            "writes": writes,
            "max_ops": max_ops,
            "payload": deepcopy(payload),
        }
        if expected_ev is not None:
            node_entry["expected_evidence_type"] = expected_ev
        norm_nodes.append(node_entry)

    # Reject unknown dependencies
    for node in norm_nodes:
        for dep in node["depends_on"]:
            if dep not in seen_ids:
                raise SchedulerError(f"Node {node['id']} references unknown dependency: {dep}")

    # Deterministic Kahn's topological sort for cycle detection
    in_degree: dict[str, int] = {n["id"]: len(n["depends_on"]) for n in norm_nodes}
    dependents: dict[str, list[str]] = {n["id"]: [] for n in norm_nodes}
    for n in norm_nodes:
        for dep in n["depends_on"]:
            dependents[dep].append(n["id"])
    ready = sorted(nid for nid, deg in in_degree.items() if deg == 0)
    visited = 0
    while ready:
        cur = ready.pop(0)
        visited += 1
        for nxt in dependents[cur]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                ready.append(nxt)
        ready.sort()
    if visited != len(norm_nodes):
        raise SchedulerError("Cycle detected in task DAG")

    # Verify approval_digest against the caller's exact plan dict
    computed = compute_plan_digest(plan)
    provided_digest = plan.get("approval_digest")
    if require_approval_digest and not provided_digest:
        raise SchedulerError("Missing required approval_digest")
    if provided_digest is not None:
        if not isinstance(provided_digest, str) or not DIGEST_RE.fullmatch(provided_digest):
            raise SchedulerError("Invalid approval_digest format")
        if provided_digest != computed:
            raise SchedulerError("Plan approval_digest mismatch; review exact plan again")

    # Sort nodes canonically by id for deterministic ledger representation
    norm_nodes.sort(key=lambda n: n["id"])
    normalized: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "plan_id": plan_id,
        "max_workers": max_workers,
        "budget": {
            "max_nodes": budget["max_nodes"],
            "max_operations": budget["max_operations"],
            "max_workers": budget["max_workers"],
        },
        "scope": scope,
        "nodes": norm_nodes,
        "approval_digest": computed,
    }
    if norm_caps is not None:
        normalized["capabilities"] = norm_caps
    return normalized


def build_plan(
    *,
    plan_id: str,
    nodes: list[dict[str, Any]],
    max_workers: int = DEFAULT_MAX_WORKERS,
    max_nodes: int = DEFAULT_MAX_NODES,
    max_operations: int | None = None,
    capabilities: dict[str, list[str]] | None = None,
    scope: str = "isolated-dag-run",
) -> dict[str, Any]:
    """Convenience helper to construct and digest an approved plan."""
    budget = {
        "max_nodes": max_nodes,
        "max_operations": len(nodes) if max_operations is None else max_operations,
        "max_workers": max_workers,
    }
    plan: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "plan_id": plan_id,
        "max_workers": max_workers,
        "budget": budget,
        "scope": scope,
        "nodes": deepcopy(nodes),
    }
    if capabilities is not None:
        plan["capabilities"] = deepcopy(capabilities)
    plan["approval_digest"] = compute_plan_digest(plan)
    return plan


def inspect_run(base_dir: str | Path, run_id: str, *, mark_interrupted: bool = False) -> dict[str, Any]:
    """Reopen an existing run ledger without executing or replaying any node.

    Only if the caller has independently established the worker is gone and
    explicitly passes mark_interrupted=True is a running ledger marked 'interrupted', preserving all verified results and blocked/unstarted
    jobs, and returning an explicit recovery report.
    """
    parent = Path(base_dir)
    run_dir = _safe_child(parent, run_id, create_dir=False)
    if not run_dir.exists():
        raise SchedulerError("Run directory does not exist")
    record_path = _safe_child(run_dir, "record.json", create_dir=False)
    rec = _read_json_dict(record_path)
    if rec.get("run_id") != run_id or rec.get("schema") != SCHEMA_VERSION:
        raise SchedulerError("Run record identity mismatch")
    nodes = rec.get("nodes")
    if not isinstance(nodes, list):
        raise SchedulerError("Run record nodes field is invalid")

    changed = False
    if rec.get("state") == "running" and mark_interrupted:
        rec["state"] = "interrupted"
        changed = True
        for node in nodes:
            if node.get("state") == "running":
                node["state"] = "interrupted"
                node["finished_at"] = utc_now()
                node["error"] = "Interrupted before completion; no automatic replay"
                node["outcome"] = "Requires explicit user review before any new run"
                changed = True

    verified = [n["id"] for n in nodes if n.get("state") == "verified"]
    interrupted = [n["id"] for n in nodes if n.get("state") == "interrupted"]
    blocked = [n["id"] for n in nodes if n.get("state") == "blocked"]
    unstarted = [n["id"] for n in nodes if n.get("state") == "pending"]
    failed = [n["id"] for n in nodes if n.get("state") == "failed"]
    cancelled = [n["id"] for n in nodes if n.get("state") == "cancelled"]

    rec["recovery"] = {
        "replay_allowed": False,
        "interrupted": bool(interrupted) or rec.get("state") == "interrupted",
        "verified_nodes": verified,
        "interrupted_nodes": interrupted,
        "blocked_nodes": blocked,
        "unstarted_nodes": unstarted,
        "failed_nodes": failed,
        "cancelled_nodes": cancelled,
    }
    if changed and mark_interrupted:
        rec["recovered_at"] = utc_now()
        _atomic_write_json(record_path, rec)
    return deepcopy(rec)


def _summarize_nodes(nodes: list[dict[str, Any]]) -> dict[str, int]:
    counts = {s: 0 for s in sorted(NODE_STATES)}
    for n in nodes:
        st = n.get("state", "pending")
        if st in counts:
            counts[st] += 1
    return counts


class DAGScheduler:
    """Reusable bounded-parallel DAG task executor backed by registered callables."""

    def __init__(
        self,
        registry: Mapping[str, Callable[[ExecutionContext], EvidenceReceipt]],
        *,
        known_secrets: Iterable[str] = (),
    ) -> None:
        if not isinstance(registry, Mapping):
            raise SchedulerError("Operation registry must be a mapping")
        clean_registry: dict[str, Callable[[ExecutionContext], EvidenceReceipt]] = {}
        for name, fn in registry.items():
            clean_name = _check_safe_id(name, ID_RE, "registered operation")
            if not callable(fn):
                raise SchedulerError(f"Operation {clean_name!r} must be callable")
            clean_registry[clean_name] = fn
        self._registry = clean_registry
        self._known_secrets = tuple(known_secrets)

    def run(
        self,
        plan: Mapping[str, Any],
        *,
        base_dir: str | Path,
        run_id: str,
        cancel_event: threading.Event | None = None,
        require_approval_digest: bool = True,
        max_workers: int | None = None,
        on_update: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Validate plan, isolate run directory, execute DAG deterministically, persist ledger."""
        if getattr(_THREAD_STATE, "in_scheduler", False):
            raise SchedulerError("Recursive scheduler invocation is not permitted")

        if on_update is not None and not callable(on_update):raise SchedulerError("Invalid ledger observer")
        _check_safe_id(run_id, RUN_ID_RE, "run_id")
        validated = validate_plan(
            plan,
            allowed_operations=self._registry.keys(),
            require_approval_digest=require_approval_digest,
            known_secrets=self._known_secrets,
        )

        effective_workers = min(
            validated["max_workers"],
            validated["budget"]["max_workers"],
            HARD_MAX_WORKERS,
        )
        if max_workers is not None:
            if not _is_strict_int(max_workers) or max_workers < 1:
                raise SchedulerError("max_workers override must be a positive integer")
            effective_workers = min(effective_workers, max_workers)

        base_path = Path(base_dir)
        base_path.mkdir(parents=True, exist_ok=True)
        run_dir = _safe_child(base_path, run_id, create_dir=True)
        record_path = run_dir / "record.json"

        stop = cancel_event if cancel_event is not None else threading.Event()
        locks = ResourceLockManager()
        guard = threading.Lock()

        nodes_by_id = {n["id"]: n for n in validated["nodes"]}
        node_records: dict[str, dict[str, Any]] = {}
        node_list: list[dict[str, Any]] = []
        for n in validated["nodes"]:
            entry: dict[str, Any] = {
                "id": n["id"],
                "agent_id": n["agent_id"],
                "operation": n["operation"],
                "depends_on": list(n["depends_on"]),
                "reads": list(n["reads"]),
                "writes": list(n["writes"]),
                "state": "pending",
                "attempt": 0,
                "started_at": None,
                "finished_at": None,
                "error": None,
                "outcome": "Pending execution",
                "evidence": None,
            }
            node_records[n["id"]] = entry
            node_list.append(entry)

        ledger: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "run_id": run_id,
            "plan_id": validated["plan_id"],
            "approval_digest": validated["approval_digest"],
            "scope": validated["scope"],
            "state": "running",
            "max_workers": effective_workers,
            "budget": deepcopy(validated["budget"]),
            "operations_used": 0,
            "started_at": utc_now(),
            "finished_at": None,
            "cancelled": False,
            "cancellation_note": None,
            "nodes": node_list,
        }

        def persist() -> None:
            ledger["summary"] = _summarize_nodes(node_list)
            _atomic_write_json(record_path, ledger)
            if on_update is not None:on_update(deepcopy(ledger))

        persist()

        in_flight: dict[Future[tuple[str, dict[str, Any] | None, str | None]], str] = {}
        verified_receipts: dict[str, dict[str, Any]] = {}
        operations_used = 0
        budget_limit = validated["budget"]["max_operations"]

        def _invoke(node: dict[str, Any], remaining_budget: int) -> tuple[str, dict[str, Any] | None, str | None]:
            _THREAD_STATE.in_scheduler = True
            try:
                if stop.is_set():
                    return "cancelled", None, "Cancelled before callback execution"
                with guard:
                    dep_snapshot = {d: deepcopy(verified_receipts[d]) for d in node["depends_on"]}
                ctx = ExecutionContext(
                    run_id=run_id,
                    plan_digest=validated["approval_digest"],
                    node_id=node["id"],
                    agent_id=node["agent_id"],
                    operation=node["operation"],
                    read_resources=tuple(node["reads"]),
                    write_resources=tuple(node["writes"]),
                    dependency_receipts=dep_snapshot,
                    payload=deepcopy(node["payload"]),
                    cancel_event=stop,
                    budget_remaining=remaining_budget,
                )
                fn = self._registry[node["operation"]]
                raw_receipt = fn(ctx)
                if stop.is_set():
                    # If the callable returned despite cancellation, still validate its receipt
                    # rather than claiming an unverified stop; record cooperative outcome clearly.
                    try:
                        validated_receipt = validate_receipt(
                            raw_receipt,
                            expected_evidence_type=node.get("expected_evidence_type"),
                            known_secrets=self._known_secrets,
                        )
                        return "verified", validated_receipt, None
                    except SchedulerError as exc:
                        return "cancelled", None, _scrub_error(exc, self._known_secrets)
                validated_receipt = validate_receipt(
                    raw_receipt,
                    expected_evidence_type=node.get("expected_evidence_type"),
                    known_secrets=self._known_secrets,
                )
                return "verified", validated_receipt, None
            except CancelledTaskError as exc:
                return "cancelled", None, _scrub_error(exc, self._known_secrets)
            except Exception as exc:
                state = "cancelled" if stop.is_set() else "failed"
                return state, None, _scrub_error(exc, self._known_secrets)
            finally:
                _THREAD_STATE.in_scheduler = False
                locks.release(node["reads"], node["writes"])

        def _mark_unstarted_cancelled(dirty: list[bool]) -> None:
            for n in validated["nodes"]:
                rec = node_records[n["id"]]
                if rec["state"] == "pending":
                    rec["state"] = "cancelled"
                    rec["finished_at"] = utc_now()
                    rec["error"] = "Cancelled before dispatch"
                    rec["outcome"] = "Stopped before execution; no side effects attempted"
                    dirty[0] = True

        def _propagate_blocked(dirty: list[bool]) -> None:
            changed = True
            while changed:
                changed = False
                for n in validated["nodes"]:
                    rec = node_records[n["id"]]
                    if rec["state"] != "pending":
                        continue
                    blocking = [
                        d
                        for d in n["depends_on"]
                        if node_records[d]["state"] in {"failed", "cancelled", "blocked", "interrupted"}
                    ]
                    if blocking:
                        rec["state"] = "blocked"
                        rec["finished_at"] = utc_now()
                        rec["error"] = f"Blocked by unverified dependency: {', '.join(blocking)}"
                        rec["outcome"] = "Skipped because upstream dependency did not verify"
                        dirty[0] = True
                        changed = True

        try:
            with ThreadPoolExecutor(max_workers=effective_workers, thread_name_prefix="lg-dag") as pool:
                while True:
                    dirty = [False]
                    with guard:
                        if stop.is_set():
                            ledger["cancelled"] = True
                            ledger["cancellation_note"] = (
                                "Cooperative cancellation requested: future dispatches stopped immediately. "
                                "Python threads cannot be safely force-killed, so in-flight workers were "
                                "awaited rather than claimed stopped."
                            )
                            _mark_unstarted_cancelled(dirty)
                        else:
                            _propagate_blocked(dirty)
                            # Deterministic ready dispatch in ascending node_id order
                            for n in validated["nodes"]:
                                if len(in_flight) >= effective_workers:
                                    break
                                if stop.is_set():
                                    ledger["cancelled"] = True
                                    _mark_unstarted_cancelled(dirty)
                                    break
                                rec = node_records[n["id"]]
                                if rec["state"] != "pending":
                                    continue
                                if any(node_records[d]["state"] != "verified" for d in n["depends_on"]):
                                    continue
                                if operations_used >= budget_limit:
                                    rec["state"] = "blocked"
                                    rec["finished_at"] = utc_now()
                                    rec["error"] = "Operation budget exhausted"
                                    rec["outcome"] = "Not started because shared operation budget was reached"
                                    dirty[0] = True
                                    continue
                                if not locks.try_acquire(n["reads"], n["writes"]):
                                    continue
                                if rec["attempt"] != 0:
                                    locks.release(n["reads"], n["writes"])
                                    raise SchedulerError(f"Attempted double-start on node {n['id']}")
                                rec["state"] = "running"
                                rec["attempt"] = 1
                                rec["started_at"] = utc_now()
                                rec["outcome"] = f"Running {n['operation']} on {n['agent_id']}"
                                operations_used += 1
                                ledger["operations_used"] = operations_used
                                remaining = budget_limit - operations_used
                                dirty[0] = True
                                # Persist before executing the callback (fail-closed)
                                persist()
                                dirty[0] = False
                                fut = pool.submit(_invoke, n, remaining)
                                in_flight[fut] = n["id"]

                        if dirty[0]:
                            persist()

                        pending_count = sum(1 for r in node_records.values() if r["state"] == "pending")
                        if not in_flight:
                            if pending_count == 0:
                                break
                            # Should never happen in a valid acyclic DAG, fail closed instead of spinning.
                            raise SchedulerError("Scheduler deadlock detected: pending nodes have no runnable path")

                    # Wait cooperatively for at least one in-flight future to complete.
                    done, _ = wait(tuple(in_flight.keys()), timeout=0.1, return_when=FIRST_COMPLETED)
                    with guard:
                        for fut in done:
                            nid = in_flight.pop(fut)
                            rec = node_records[nid]
                            try:
                                status, evidence, err = fut.result()
                            except Exception as exc:
                                status, evidence, err = "failed", None, _scrub_error(exc, self._known_secrets)
                            rec["state"] = status
                            rec["finished_at"] = utc_now()
                            rec["error"] = err
                            rec["evidence"] = evidence
                            if status == "verified":
                                verified_receipts[nid] = evidence  # type: ignore[assignment]
                                rec["outcome"] = (
                                    evidence.get("summary") or f"Verified via {evidence.get('method')}"
                                    if evidence
                                    else "Verified"
                                )
                            elif status == "cancelled":
                                rec["outcome"] = "Cancelled cooperatively"
                            else:
                                rec["outcome"] = "Failed closed; dependents blocked"
                        persist()
        except Exception as exc:
            with guard:
                ledger["state"] = "failed"
                ledger["finished_at"] = utc_now()
                ledger["error"] = _scrub_error(exc, self._known_secrets)
                for rec in node_list:
                    if rec["state"] == "running":
                        rec["state"] = "interrupted"
                        rec["finished_at"] = utc_now()
                        rec["error"] = "Scheduler aborted before recording verified receipt"
                        rec["outcome"] = "Inspect actual artifacts before any new run"
                    elif rec["state"] == "pending":
                        rec["state"] = "blocked"
                        rec["finished_at"] = utc_now()
                        rec["error"] = "Scheduler aborted"
                persist()
            raise

        with guard:
            counts = _summarize_nodes(node_list)
            if counts["verified"] == len(node_list):
                final_state = "verified"
            elif ledger["cancelled"]:
                final_state = "cancelled"
            elif counts["verified"] > 0 and (counts["failed"] > 0 or counts["blocked"] > 0):
                final_state = "partial"
            else:
                final_state = "failed"
            ledger["state"] = final_state
            ledger["finished_at"] = utc_now()
            persist()
            return deepcopy(ledger)
