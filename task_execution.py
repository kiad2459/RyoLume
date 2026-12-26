"""0.4.3.04 Native Task Execution Engine: traceable steps, bounded read retries, evidence gates, and scoped resume.

Complements TaskJournal without duplicating it or creating a parallel runtime:
- Traceable step IDs and states: queued / running / verified / failed / paused.
- Model-claimed text is never treated as verified; credible evidence is required.
- Verified steps execute only once (both within a run and across scoped resumes).
- Bounded retries apply strictly to explicitly read-only, transient retryable failures.
- Writes, commands, and external side effects never auto-retry or auto-replay; uncertain
  side effects pause conservatively with manual verification guidance.
- Budget, cancel, approval, or persistence failure stops subsequent actions immediately
  while preserving completed steps and the exact stop reason.
- Persisted step state stores only digests and safe metadata—never prompts, paths,
  commands, credentials, or raw tool outputs.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

_TASK_RE = re.compile(r"t-[0-9]+-[0-9a-f]{6}")
_STEP_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_DIGEST_RE = re.compile(r"[0-9a-f]{64}")

STEP_STATES = frozenset({"queued", "running", "verified", "failed", "paused"})
EVIDENCE_STATUSES = frozenset({"none", "unverified", "verified"})
FINAL_TASK_STATES = frozenset({"complete", "failed", "cancelled", "paused", "budget_exceeded"})

READ_ONLY_ACTIONS = frozenset({
    "list_files",
    "read_file",
    "read_document",
    "search_files",
    "file_info",
    "web_search",
    "governance_load_tool",
    "governance_read_evidence",
    "outline_file",
    "repo_map",
})
MUTATION_ACTIONS = frozenset({"write_file", "edit_file", "create_document", "organize_files"})
COMMAND_ACTIONS = frozenset({"run_command"})

DEFAULT_TASK_ENGINE_CONFIG = {
    "enabled": False,
    "maxReadRetries": 2,
    "maxSteps": 16,
    "requireVerifiableEvidence": True,
    "autoPlanComplexOnly": True,
    "allowSideEffectReplay": False,
}

_TRANSIENT_ERRNOS = frozenset(
    e
    for e in (
        getattr(errno, "EAGAIN", None),
        getattr(errno, "EWOULDBLOCK", None),
        getattr(errno, "EBUSY", None),
        getattr(errno, "ETIMEDOUT", None),
        getattr(errno, "EINTR", None),
        getattr(errno, "ECONNRESET", None),
        getattr(errno, "ECONNABORTED", None),
    )
    if e is not None
)
_TRANSIENT_WINERRORS = frozenset({32, 33, 121, 10053, 10054, 10060})

_MANUAL_VERIFY_GUIDANCE = (
    "Side effect outcome is uncertain; automatic replay is disabled. "
    "Inspect the target workspace/files manually to verify whether the change took effect, "
    "then issue a new explicit instruction if further action is needed."
)
_UNVERIFIED_EVIDENCE_GUIDANCE = (
    "No credible verifiable evidence was observed for this step; it is marked unverified and paused. "
    "Verify the actual artifact or workspace state manually before marking the task complete."
)


class RetryableReadError(RuntimeError):
    """Explicitly marks a transient, retryable read-only failure."""


class NonRetryableStepError(RuntimeError):
    """Explicitly marks a fatal non-retryable step error."""


class ScopeMismatchError(RuntimeError):
    """Raised when resume scope, conversation, profile, or goal does not match."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _digest(value) -> str:
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def normalize_task_engine_config(raw=None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_TASK_ENGINE_CONFIG)
    if isinstance(raw.get("enabled"), bool):
        out["enabled"] = raw["enabled"]
    if type(raw.get("maxReadRetries")) is int:
        out["maxReadRetries"] = max(0, min(3, raw["maxReadRetries"]))
    if type(raw.get("maxSteps")) is int:
        out["maxSteps"] = max(1, min(64, raw["maxSteps"]))
    if isinstance(raw.get("requireVerifiableEvidence"), bool):
        out["requireVerifiableEvidence"] = raw["requireVerifiableEvidence"]
    if isinstance(raw.get("autoPlanComplexOnly"), bool):
        out["autoPlanComplexOnly"] = raw["autoPlanComplexOnly"]
    # Hard invariant: never allow automatic replay of side effects via config.
    out["allowSideEffectReplay"] = False
    return out


def classify_effect(action_name: str, *, is_external: bool = False) -> str:
    if is_external:
        return "external"
    if action_name in READ_ONLY_ACTIONS:
        return "read"
    if action_name in COMMAND_ACTIONS:
        return "command"
    if action_name in MUTATION_ACTIONS:
        return "mutation"
    return "external"


def is_retryable_read_error(exc: BaseException) -> bool:
    if isinstance(exc, (NonRetryableStepError, PermissionError, FileNotFoundError, IsADirectoryError, NotADirectoryError, ValueError, KeyError, TypeError, UnicodeError)):
        return False
    if isinstance(exc, (RetryableReadError, TimeoutError, ConnectionError, BlockingIOError)):
        return True
    if isinstance(exc, OSError):
        if getattr(exc, "errno", None) in _TRANSIENT_ERRNOS:
            return True
        if getattr(exc, "winerror", None) in _TRANSIENT_WINERRORS:
            return True
    return False


def is_complex_task(text: str) -> bool:
    """Heuristic distinguishing multi-step complex tasks from simple single-turn prompts.

    Simple tasks (greetings, short Q&A, single read) return False so no extra planning
    or model requests are introduced.
    """
    if not isinstance(text, str):
        return False
    cleaned = text.strip()
    if len(cleaned) < 12:
        return False
    if len(re.findall(r"(?:^|\n)\s*(?:\d+[.)]|[-*]\s+)", cleaned)) >= 2:
        return True
    if re.search(r"(?:然后|接着|并且|同时|最后|先.{1,40}再)", cleaned):
        return True
    if re.search(r"\b(?:and then|after that|followed by|step\s*1|first\b.+\bthen\b)\b", cleaned, re.I):
        return True
    return False


def _canonical_action_fingerprint(action: dict, *, is_external: bool = False) -> str:
    payload = action if isinstance(action, dict) else {"action": str(action)}
    return _digest({"external": bool(is_external), "action": payload})


def _evidence_digest(payload) -> str:
    if payload is None or payload == "" or payload == {} or payload == []:
        return ""
    if isinstance(payload, str):
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return _digest(payload)


class TaskExecutionEngine:
    """Minimal, durable, scope-bound step execution engine for 0.4.3.04."""

    def __init__(
        self,
        *,
        task_id: str,
        conversation_id: str,
        scope: dict,
        goal_text: str,
        config: dict | None = None,
        state_dir: str | Path | None = None,
        inherited_steps: dict[str, dict] | None = None,
    ):
        if not isinstance(task_id, str) or not _TASK_RE.fullmatch(task_id):
            raise ValueError("Invalid task identifier")
        if not isinstance(conversation_id, str) or not conversation_id:
            raise ValueError("Invalid conversation identifier")
        if not isinstance(scope, dict):
            raise ValueError("Scope must be a dictionary")
        if not isinstance(goal_text, str):
            raise ValueError("Goal text must be a string")

        self.config = normalize_task_engine_config(config)
        self.enabled = bool(self.config["enabled"])
        self.task_id = task_id
        self.conversation_digest = _digest(conversation_id)
        self.scope_digest = _digest(scope)
        self.goal_digest = _digest(goal_text)
        self.lock = RLock()

        self.state_dir = Path(state_dir) if state_dir is not None else None
        self.path = None
        if self.state_dir is not None:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self.path = self.state_dir / f"{task_id}.steps.json"

        self.steps: dict[str, dict] = {}
        self._step_order: list[str] = []
        self._seq = 0
        self._verified_fingerprints: dict[str, str] = {}
        self._uncertain_fingerprints: dict[str, str] = {}
        self._inflight_fingerprints: dict[str, str] = {}

        if inherited_steps:
            for sid, entry in inherited_steps.items():
                copied = dict(entry)
                self.steps[sid] = copied
                self._step_order.append(sid)
                fp = copied.get("fingerprint", "")
                if copied.get("state") == "verified" and fp:
                    self._verified_fingerprints[fp] = sid
                elif copied.get("effect") != "read" and copied.get("state") in ("paused", "running") and fp:
                    copied["state"] = "paused"
                    if not copied.get("stop_reason"):
                        copied["stop_reason"] = "uncertain_side_effect"
                    if not copied.get("verification_guidance"):
                        copied["verification_guidance"] = _MANUAL_VERIFY_GUIDANCE
                    self._uncertain_fingerprints[fp] = sid
            self._seq = len(self._step_order)

        self.task_state = "running"
        self.halted = False
        self.stop_reason = ""
        self.stop_message = ""
        self.created_at = _utc_now()
        self.updated_at = self.created_at

        if self.path is not None:
            self._save()

    @classmethod
    def read_state(cls, state_dir: str | Path, task_id: str) -> dict | None:
        if not isinstance(task_id, str) or not _TASK_RE.fullmatch(task_id):
            raise ValueError("Invalid task identifier")
        source = Path(state_dir) / f"{task_id}.steps.json"
        if not source.exists():
            return None
        if source.is_symlink() or source.stat().st_nlink != 1 or source.stat().st_size > 2_000_000:
            raise ScopeMismatchError("Step state file cannot be read safely.")
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError) as exc:
            raise ScopeMismatchError("Step state file is corrupt or unreadable.") from exc
        if (
            not isinstance(data, dict)
            or data.get("schema") != 1
            or data.get("task_id") != task_id
            or not isinstance(data.get("steps"), list)
        ):
            raise ScopeMismatchError("Step state schema is invalid.")
        return data

    @classmethod
    def resume_from(
        cls,
        *,
        state_dir: str | Path,
        previous_task_id: str,
        task_id: str,
        conversation_id: str,
        scope: dict,
        goal_text: str,
        config: dict | None = None,
    ) -> "TaskExecutionEngine":
        old = cls.read_state(state_dir, previous_task_id)
        if old is None:
            raise ScopeMismatchError("Previous task step state is missing.")
        if old.get("conversation") != _digest(conversation_id):
            raise ScopeMismatchError("Conversation mismatch on resume.")
        if old.get("scope") != _digest(scope):
            raise ScopeMismatchError("Scope mismatch on resume (workspace/profile/model/mode changed).")
        if old.get("goal") != _digest(goal_text):
            raise ScopeMismatchError("Goal mismatch on resume.")

        inherited: dict[str, dict] = {}
        for item in old.get("steps", []):
            if not isinstance(item, dict):
                continue
            sid = item.get("step_id")
            if not isinstance(sid, str) or not _STEP_ID_RE.fullmatch(sid):
                continue
            if item.get("state") not in STEP_STATES:
                continue
            if item.get("evidence_status") not in EVIDENCE_STATUSES:
                continue
            if not isinstance(item.get("fingerprint"), str) or not _DIGEST_RE.fullmatch(item["fingerprint"]):
                continue
            inherited[sid] = dict(item)

        return cls(
            task_id=task_id,
            conversation_id=conversation_id,
            scope=scope,
            goal_text=goal_text,
            config=config,
            state_dir=state_dir,
            inherited_steps=inherited,
        )

    def _snapshot(self) -> dict:
        return {
            "schema": 1,
            "task_id": self.task_id,
            "conversation": self.conversation_digest,
            "scope": self.scope_digest,
            "goal": self.goal_digest,
            "task_state": self.task_state,
            "halted": self.halted,
            "stop_reason": self.stop_reason,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "steps": [dict(self.steps[sid]) for sid in self._step_order if sid in self.steps],
        }

    def _save(self) -> None:
        if self.path is None:
            return
        self.updated_at = _utc_now()
        payload = self._snapshot()
        fd, tmp_name = tempfile.mkstemp(prefix=".steps-", suffix=".tmp", dir=self.state_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp_name, self.path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    def _persist_or_halt(self) -> bool:
        try:
            self._save()
            return True
        except OSError:
            self.halted = True
            self.stop_reason = "persistence_failed"
            self.stop_message = "Step state persistence failed; stopped subsequent actions while preserving completed steps."
            return False

    def halt(self, reason: str, message: str = "") -> None:
        with self.lock:
            self.halted = True
            self.stop_reason = reason
            self.stop_message = message or reason
            if self.path is not None:
                try:
                    self._save()
                except OSError:
                    pass

    def _next_step_id(self) -> str:
        self._seq += 1
        while f"step-{self._seq}" in self.steps:
            self._seq += 1
        return f"step-{self._seq}"

    def _ensure_step(self, action: dict, *, step_id: str | None = None, is_external: bool = False) -> dict:
        name = str(action.get("action", "external")) if isinstance(action, dict) else "external"
        effect = classify_effect(name, is_external=is_external)
        fp = _canonical_action_fingerprint(action, is_external=is_external)

        if step_id is not None:
            if not isinstance(step_id, str) or not _STEP_ID_RE.fullmatch(step_id):
                raise ValueError("Invalid step identifier")
            if step_id in self.steps:
                return self.steps[step_id]
        else:
            if fp in self._verified_fingerprints:
                return self.steps[self._verified_fingerprints[fp]]
            if fp in self._uncertain_fingerprints:
                return self.steps[self._uncertain_fingerprints[fp]]
            if fp in self._inflight_fingerprints:
                return self.steps[self._inflight_fingerprints[fp]]
            step_id = self._next_step_id()

        now = _utc_now()
        entry = {
            "step_id": step_id,
            "action": name,
            "effect": effect,
            "fingerprint": fp,
            "state": "queued",
            "evidence_status": "none",
            "evidence_digest": "",
            "attempts": 0,
            "stop_reason": "",
            "verification_guidance": "",
            "created_at": now,
            "updated_at": now,
        }
        self.steps[step_id] = entry
        self._step_order.append(step_id)
        return entry

    def _precheck(self, action: dict, *, stopped=None, budget_check=None, approval_check=None) -> tuple[str, str] | None:
        if self.halted:
            return self.stop_reason or "halted", self.stop_message or "Task execution already halted."
        if callable(stopped) and stopped():
            self.halt("cancelled", "Task cancelled; stopped subsequent actions while preserving completed steps.")
            return "cancelled", self.stop_message
        if callable(budget_check):
            breason = budget_check()
            if breason:
                code = breason if isinstance(breason, str) else "budget_exceeded"
                self.halt(code, "Task budget exceeded; stopped subsequent actions while preserving completed steps.")
                return code, self.stop_message
        if callable(approval_check) and not approval_check(action):
            self.halt("approval_denied", "Approval denied; stopped subsequent actions while preserving completed steps.")
            return "approval_denied", self.stop_message
        return None

    def before_tool(
        self,
        action: dict,
        *,
        is_external: bool = False,
        step_id: str | None = None,
        stopped=None,
        budget_check=None,
        approval_check=None,
    ) -> dict:
        """Gate a tool call inside ToolRegistry.execute.

        Returns {"decision": "run"|"skip_verified"|"stop"|"pause", "step_id": ..., ...}.
        """
        with self.lock:
            blocked = self._precheck(action, stopped=stopped, budget_check=budget_check, approval_check=approval_check)
            if blocked is not None:
                code, msg = blocked
                return {"decision": "stop", "stop_reason": code, "message": msg, "step_id": step_id or ""}

            entry = self._ensure_step(action, step_id=step_id, is_external=is_external)
            sid = entry["step_id"]
            fp = entry["fingerprint"]

            if entry["state"] == "verified" or fp in self._verified_fingerprints:
                verified_sid = sid if entry["state"] == "verified" else self._verified_fingerprints[fp]
                return {
                    "decision": "skip_verified",
                    "step_id": verified_sid,
                    "state": "verified",
                    "evidence_status": "verified",
                    "message": f"Step {verified_sid} is already verified; skipping duplicate execution.",
                }

            if entry["effect"] != "read" and (entry["state"] == "paused" or fp in self._uncertain_fingerprints):
                guidance = entry.get("verification_guidance") or _MANUAL_VERIFY_GUIDANCE
                entry["state"] = "paused"
                entry["stop_reason"] = entry.get("stop_reason") or "uncertain_side_effect"
                entry["verification_guidance"] = guidance
                self.halt("uncertain_side_effect", guidance)
                return {
                    "decision": "pause",
                    "step_id": sid,
                    "state": "paused",
                    "stop_reason": "uncertain_side_effect",
                    "verification_guidance": guidance,
                    "message": guidance,
                }

            if entry["effect"] != "read" and (entry["state"] == "running" or fp in self._inflight_fingerprints):
                inflight_sid = self._inflight_fingerprints.get(fp, sid)
                return {
                    "decision": "pause",
                    "step_id": inflight_sid,
                    "state": "running",
                    "stop_reason": "inflight_side_effect",
                    "verification_guidance": _MANUAL_VERIFY_GUIDANCE,
                    "message": f"Step {inflight_sid} side effect is already in flight; blocked duplicate concurrent execution.",
                }

            if len(self._step_order) > self.config["maxSteps"]:
                self.halt("budget_exceeded", "Step limit reached; stopped subsequent actions.")
                return {
                    "decision": "stop",
                    "step_id": sid,
                    "stop_reason": "budget_exceeded",
                    "message": self.stop_message,
                }

            entry["state"] = "running"
            entry["attempts"] = int(entry.get("attempts", 0)) + 1
            entry["updated_at"] = _utc_now()
            if entry["effect"] != "read":
                self._inflight_fingerprints[fp] = sid
            if not self._persist_or_halt():
                if self._inflight_fingerprints.get(fp) == sid:
                    self._inflight_fingerprints.pop(fp, None)
                entry["state"] = "paused"
                entry["stop_reason"] = "persistence_failed"
                return {
                    "decision": "stop",
                    "step_id": sid,
                    "stop_reason": "persistence_failed",
                    "message": self.stop_message,
                }
            return {"decision": "run", "step_id": sid, "effect": entry["effect"], "attempts": entry["attempts"]}

    def record_retry_attempt(self, step_id: str, *, stopped=None, budget_check=None, approval_check=None, action=None) -> tuple[bool, str, str]:
        """Authorize a bounded retry for a read-only step."""
        with self.lock:
            entry = self.steps.get(step_id)
            if entry is None:
                return False, "non_retryable_error", "Unknown step."
            if entry["effect"] != "read":
                return False, "uncertain_side_effect", _MANUAL_VERIFY_GUIDANCE
            blocked = self._precheck(action or {}, stopped=stopped, budget_check=budget_check, approval_check=approval_check)
            if blocked is not None:
                code, msg = blocked
                entry["state"] = "paused" if code in ("cancelled", "budget_exceeded", "approval_denied") else "failed"
                entry["stop_reason"] = code
                entry["updated_at"] = _utc_now()
                self._persist_or_halt()
                return False, code, msg
            max_attempts = 1 + int(self.config["maxReadRetries"])
            if int(entry["attempts"]) >= max_attempts:
                entry["state"] = "failed"
                entry["stop_reason"] = "retry_exhausted"
                entry["evidence_status"] = "unverified"
                entry["updated_at"] = _utc_now()
                self._persist_or_halt()
                return False, "retry_exhausted", f"Read-only step {step_id} exhausted retry limit ({self.config['maxReadRetries']})."
            entry["attempts"] = int(entry["attempts"]) + 1
            entry["state"] = "running"
            entry["updated_at"] = _utc_now()
            if not self._persist_or_halt():
                entry["state"] = "paused"
                entry["stop_reason"] = "persistence_failed"
                return False, "persistence_failed", self.stop_message
            return True, "", ""

    def after_tool_error(self, step_id: str, exc: BaseException) -> dict:
        """Record a terminal error on a step after retries are inapplicable or exhausted."""
        with self.lock:
            entry = self.steps.get(step_id)
            if entry is None:
                return {"ok": False, "state": "failed", "stop_reason": "non_retryable_error"}
            if self._inflight_fingerprints.get(entry["fingerprint"]) == step_id:
                self._inflight_fingerprints.pop(entry["fingerprint"], None)
            if isinstance(exc, PermissionError):
                entry["state"] = "paused"
                entry["stop_reason"] = "approval_denied"
                entry["evidence_status"] = "unverified"
                entry["updated_at"] = _utc_now()
                self.halt("approval_denied", "Approval or permission denied; stopped subsequent actions.")
                return dict(entry, ok=False)
            if entry["effect"] != "read":
                entry["state"] = "paused"
                entry["stop_reason"] = "uncertain_side_effect"
                entry["evidence_status"] = "unverified"
                entry["verification_guidance"] = _MANUAL_VERIFY_GUIDANCE
                entry["updated_at"] = _utc_now()
                self._uncertain_fingerprints[entry["fingerprint"]] = step_id
                self.halt("uncertain_side_effect", _MANUAL_VERIFY_GUIDANCE)
                return dict(entry, ok=False)
            reason = "retry_exhausted" if entry.get("stop_reason") == "retry_exhausted" else "non_retryable_error"
            entry["state"] = "failed"
            entry["stop_reason"] = reason
            entry["evidence_status"] = "unverified"
            entry["updated_at"] = _utc_now()
            self._persist_or_halt()
            return dict(entry, ok=False)

    def after_tool_success(
        self,
        step_id: str,
        *,
        verified: bool,
        evidence=None,
        guidance: str = "",
    ) -> dict:
        """Finalize a step after tool return, gating verified status on credible evidence."""
        with self.lock:
            entry = self.steps.get(step_id)
            if entry is None:
                return {"ok": False, "state": "failed", "evidence_status": "unverified"}
            digest = _evidence_digest(evidence)
            if self._inflight_fingerprints.get(entry["fingerprint"]) == step_id:
                self._inflight_fingerprints.pop(entry["fingerprint"], None)
            if verified and digest:
                entry["state"] = "verified"
                entry["evidence_status"] = "verified"
                entry["evidence_digest"] = digest
                entry["stop_reason"] = ""
                entry["verification_guidance"] = ""
                entry["updated_at"] = _utc_now()
                self._verified_fingerprints[entry["fingerprint"]] = step_id
                if not self._persist_or_halt():
                    self._verified_fingerprints.pop(entry["fingerprint"], None)
                    entry["state"] = "paused"
                    entry["evidence_status"] = "unverified"
                    entry["stop_reason"] = "persistence_failed"
                    entry["verification_guidance"] = _MANUAL_VERIFY_GUIDANCE
                    if entry["effect"] != "read":
                        self._uncertain_fingerprints[entry["fingerprint"]] = step_id
                    return dict(entry, ok=False, stop_reason="persistence_failed")
                return dict(entry, ok=True)

            # Never treat unverified return as verified.
            entry["state"] = "paused"
            entry["evidence_status"] = "unverified"
            entry["evidence_digest"] = ""
            entry["stop_reason"] = "unverified_evidence"
            entry["verification_guidance"] = guidance or _UNVERIFIED_EVIDENCE_GUIDANCE
            entry["updated_at"] = _utc_now()
            if entry["effect"] != "read":
                self._uncertain_fingerprints[entry["fingerprint"]] = step_id
            self._persist_or_halt()
            return dict(entry, ok=False)

    def execute_step(
        self,
        action: dict,
        fn,
        *,
        step_id: str | None = None,
        is_external: bool = False,
        verifier=None,
        stopped=None,
        budget_check=None,
        approval_check=None,
    ) -> dict:
        """Execute a single traceable step with bounded read retry, evidence verification, and fail-closed stops."""
        gate = self.before_tool(
            action,
            is_external=is_external,
            step_id=step_id,
            stopped=stopped,
            budget_check=budget_check,
            approval_check=approval_check,
        )
        decision = gate["decision"]
        if decision == "skip_verified":
            return {
                "ok": True,
                "skipped": True,
                "step_id": gate["step_id"],
                "state": "verified",
                "evidence_status": "verified",
                "output": None,
                "stop_reason": "",
                "verification_guidance": "",
            }
        if decision in ("stop", "pause"):
            return {
                "ok": False,
                "skipped": False,
                "step_id": gate.get("step_id", ""),
                "state": "paused",
                "evidence_status": "unverified",
                "output": None,
                "stop_reason": gate.get("stop_reason", "halted"),
                "verification_guidance": gate.get("verification_guidance", gate.get("message", "")),
            }

        sid = gate["step_id"]
        effect = gate["effect"]
        while True:
            try:
                output = fn()
            except BaseException as exc:
                if effect == "read" and is_retryable_read_error(exc):
                    can_retry, code, _msg = self.record_retry_attempt(
                        sid,
                        stopped=stopped,
                        budget_check=budget_check,
                        approval_check=approval_check,
                        action=action,
                    )
                    if can_retry:
                        continue
                    entry = self.steps[sid]
                    return {
                        "ok": False,
                        "skipped": False,
                        "step_id": sid,
                        "state": entry["state"],
                        "evidence_status": entry["evidence_status"],
                        "output": None,
                        "stop_reason": code or entry["stop_reason"],
                        "verification_guidance": entry.get("verification_guidance", ""),
                    }
                res = self.after_tool_error(sid, exc)
                if not isinstance(exc, Exception):
                    raise
                return {
                    "ok": False,
                    "skipped": False,
                    "step_id": sid,
                    "state": res["state"],
                    "evidence_status": res.get("evidence_status", "unverified"),
                    "output": None,
                    "stop_reason": res.get("stop_reason", ""),
                    "verification_guidance": res.get("verification_guidance", ""),
                }

            # Verify credible evidence before marking verified
            if callable(verifier):
                v_ok, v_evidence = verifier(output)
                verified = bool(v_ok) and bool(_evidence_digest(v_evidence))
                evidence_payload = v_evidence if verified else None
            elif effect == "read":
                verified = output is not None and not str(output).startswith("操作失败：")
                evidence_payload = {"read_digest": _evidence_digest(str(output))} if verified else None
            else:
                # Side effects without an explicit verifier or receipt cannot be marked verified
                verified = not self.config["requireVerifiableEvidence"]
                evidence_payload = {"unverified_passthrough": True} if verified else None

            res = self.after_tool_success(sid, verified=verified, evidence=evidence_payload)
            return {
                "ok": bool(res.get("ok")),
                "skipped": False,
                "step_id": sid,
                "state": res["state"],
                "evidence_status": res["evidence_status"],
                "output": output,
                "stop_reason": res.get("stop_reason", ""),
                "verification_guidance": res.get("verification_guidance", ""),
            }

    def has_uncertain_side_effect(self) -> bool:
        with self.lock:
            return bool(self._uncertain_fingerprints) or any(
                s["effect"] != "read" and s["state"] == "paused" and s.get("stop_reason") in ("uncertain_side_effect", "unverified_evidence")
                for s in self.steps.values()
            )

    def manual_verification_guidance(self) -> str:
        with self.lock:
            for sid in self._step_order:
                g = self.steps[sid].get("verification_guidance")
                if g:
                    return g
            if self.stop_reason == "uncertain_side_effect":
                return _MANUAL_VERIFY_GUIDANCE
            if self.stop_reason == "unverified_evidence":
                return _UNVERIFIED_EVIDENCE_GUIDANCE
            return ""

    def can_mark_complete(self) -> bool:
        with self.lock:
            if self.halted:
                return False
            for s in self.steps.values():
                if s["state"] in ("failed", "paused", "running"):
                    return False
                if self.config["requireVerifiableEvidence"] and s["evidence_status"] != "verified":
                    return False
            return True

    def summary(self) -> dict:
        with self.lock:
            counts = {k: 0 for k in STEP_STATES}
            for s in self.steps.values():
                counts[s["state"]] = counts.get(s["state"], 0) + 1
            return {
                "task_id": self.task_id,
                "task_state": self.task_state,
                "halted": self.halted,
                "stop_reason": self.stop_reason,
                "steps_total": len(self.steps),
                "counts": counts,
                "can_complete": self.can_mark_complete(),
            }

    def finish(self, status: str) -> None:
        with self.lock:
            if status not in FINAL_TASK_STATES:
                raise ValueError("Unknown task state")
            self.task_state = status
            if self.path is not None:
                try:
                    self._save()
                except OSError:
                    pass
