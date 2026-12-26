"""0.4.3.09 Explicit PlanState state machine & bounded replanning (pure stdlib).

Design invariants:
- Zero-overhead fast path: simple single-turn/single-step tasks skip planning entirely (0 extra LLM calls).
- KV-Cache prefix stability: never mutates system prompt or historical messages; emits a compact tail-only
  note (`[PlanState ...]`) strictly when the plan changes or drift risk occurs.
- Strict receipt binding: steps can only enter `verified` with a non-empty receipt_ref (e.g. from
  TaskExecutionEngine or file sha256 receipt), and verified steps can NEVER regress or be erased on replan.
- Bounded replan: exceeding `max_replans` halts cleanly with a structured checkpoint instead of looping.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field


STEP_STATUSES = frozenset({"pending", "in_progress", "verified", "failed", "blocked"})
_COMPLEX_RE = re.compile(
    r"(?:^\s*\d+[\.\)]\s+.*(?:\n\s*\d+[\.\)]\s+))|(?:先.+再.+最后)|(?:step\s*1.*step\s*2)|(?:重构|多文件|迁移|分步|验收并修复|refactor|migrate|multi-file)",
    re.I | re.S,
)


_NUMBERED_ITEM_RE = re.compile(r"(?m)^\s*\d+[\.\)、]\s+(.+?)\s*$")
_STEP_ITEM_RE = re.compile(r"(?i)step\s*\d+\s*[:：\-]?\s*([^\n;；]+)")
_BULLET_ITEM_RE = re.compile(r"(?m)^\s*[-*•]\s+(.+?)\s*$")
_SEQ_ZH_RE = re.compile(r"先(.+?)(?:，|,|；|;|\s)+再(.+?)(?:，|,|；|;|\s)+最后(.+)", re.S)


def should_activate_plan(task_text: str, *, max_steps: int = 12, chat_only: bool = False, force: bool = False) -> bool:
    """Return True only when explicit planning adds value; simple single-step tasks return False (0 overhead)."""
    if chat_only:
        return False
    if force:
        return True
    text = (task_text or "").strip()
    if not text or max_steps <= 2 or len(text) < 40:
        return False
    return bool(_COMPLEX_RE.search(text))


def extract_initial_steps(task_text: str, *, max_items: int = 12) -> list[dict]:
    """Extract real initial steps from multi-step prompts, or return an aggregate s_root step."""
    text = (task_text or "").strip()
    if not text:
        return []
    items = [m.strip() for m in _NUMBERED_ITEM_RE.findall(text) if m.strip()]
    if len(items) < 2:
        items = [m.strip() for m in _STEP_ITEM_RE.findall(text) if m.strip()]
    if len(items) < 2:
        items = [m.strip() for m in _BULLET_ITEM_RE.findall(text) if m.strip()]
    if len(items) < 2:
        seq = _SEQ_ZH_RE.search(text)
        if seq:
            items = [g.strip(" ，,；;。") for g in seq.groups() if g.strip(" ，,；;。")]
    if len(items) >= 2:
        return [
            {
                "step_id": f"s{i}",
                "goal": item[:120],
                "status": "in_progress" if i == 1 else "pending",
                "verify_hint": "verified tool receipt",
            }
            for i, item in enumerate(items[:max_items], 1)
        ]
    return [
        {
            "step_id": "s_root",
            "goal": text[:120],
            "status": "in_progress",
            "verify_hint": "aggregate task goal",
        }
    ]


@dataclass
class PlanStep:
    step_id: str
    goal: str
    status: str = "pending"
    verify_hint: str = ""
    receipt_ref: str | None = None

    def to_dict(self) -> dict:
        return {
            "step_id": self.step_id,
            "goal": self.goal,
            "status": self.status,
            "verify_hint": self.verify_hint,
            "receipt_ref": self.receipt_ref,
        }


class PlanState:
    """Explicit, lightweight, receipt-bound plan state machine with bounded replanning."""

    def __init__(
        self,
        steps: list[dict | PlanStep] | None = None,
        *,
        max_replans: int = 3,
        active: bool = False,
    ):
        self.plan_version: int = 1
        self.replan_count: int = 0
        self.max_replans: int = max(0, int(max_replans))
        self.active: bool = bool(active or steps)
        self.steps: list[PlanStep] = []
        self.halted: bool = False
        self.halt_reason: str = ""
        self.last_replan_reason: str = ""
        self.dirty: bool = False
        if steps:
            self.set_steps(steps)

    @classmethod
    def for_task(cls, task_text: str, *, max_steps: int = 12, chat_only: bool = False, max_replans: int = 3, force: bool = False) -> "PlanState":
        active = should_activate_plan(task_text, max_steps=max_steps, chat_only=chat_only, force=force)
        return cls(max_replans=max_replans, active=active)

    def _coerce(self, item: dict | PlanStep, idx: int) -> PlanStep:
        if isinstance(item, PlanStep):
            st = item.status if item.status in STEP_STATUSES else "pending"
            return PlanStep(item.step_id, item.goal, st, item.verify_hint, item.receipt_ref)
        if not isinstance(item, dict):
            raise TypeError("Plan step must be a dict or PlanStep")
        sid = str(item.get("step_id") or f"s{idx}").strip()
        goal = str(item.get("goal") or "").strip()
        if not sid or not goal:
            raise ValueError("Plan step requires non-empty step_id and goal")
        st = str(item.get("status") or "pending")
        if st not in STEP_STATUSES:
            st = "pending"
        receipt_ref = item.get("receipt_ref")
        if st == "verified" and not (isinstance(receipt_ref, str) and receipt_ref.strip()):
            raise ValueError("Verified step requires a non-empty receipt_ref")
        return PlanStep(
            step_id=sid,
            goal=goal,
            status=st,
            verify_hint=str(item.get("verify_hint") or ""),
            receipt_ref=receipt_ref.strip() if isinstance(receipt_ref, str) and receipt_ref.strip() else None,
        )

    def set_steps(self, steps: list[dict | PlanStep]) -> None:
        self.steps = [self._coerce(s, i) for i, s in enumerate(steps, 1)]
        self.active = True
        self.dirty = True

    def _find(self, step_id: str) -> PlanStep | None:
        for s in self.steps:
            if s.step_id == step_id:
                return s
        return None

    def start_step(self, step_id: str) -> bool:
        step = self._find(step_id)
        if step is None or step.status == "verified":
            return False
        step.status = "in_progress"
        self.dirty = True
        return True

    def mark_verified(self, step_id: str, receipt_ref: str) -> bool:
        """Bind a step to a verified TaskExecutionEngine/file receipt. Refuses unverified claims."""
        if not isinstance(receipt_ref, str) or not receipt_ref.strip():
            raise ValueError("mark_verified requires a non-empty verifiable receipt_ref")
        step = self._find(step_id)
        if step is None:
            return False
        step.status = "verified"
        step.receipt_ref = receipt_ref.strip()
        self.dirty = True
        return True

    def sync_from_task_engine(self, task_engine) -> int:
        """Synchronize verified receipts from TaskExecutionEngine (dict or object records) without regressing verified steps."""
        if task_engine is None:
            return 0
        updated = 0
        te_steps = getattr(task_engine, "steps", None) or {}
        bound_receipts = {s.receipt_ref for s in self.steps if s.status == "verified" and s.receipt_ref}
        for sid, rec in te_steps.items():
            if isinstance(rec, dict):
                state = rec.get("state")
                ev = rec.get("evidence_digest") or rec.get("step_id") or str(sid)
            else:
                state = getattr(rec, "state", None)
                ev = getattr(rec, "evidence_digest", None) or getattr(rec, "step_id", None) or str(sid)
            if state != "verified":
                continue
            receipt = f"{sid}:{str(ev)[:24]}" if str(ev) != str(sid) else str(sid)
            if receipt in bound_receipts:
                continue
            plan_step = self._find(str(sid))
            if plan_step is None:
                # Map step-N -> sN if present, otherwise next active (pending/in_progress) non-root step in order.
                # Never overwrite a failed step with an unrelated receipt.
                m = re.match(r"step-(\d+)$", str(sid))
                if m:
                    cand = self._find(f"s{m.group(1)}")
                    if cand is not None and cand.step_id != "s_root" and cand.status in ("pending", "in_progress"):
                        plan_step = cand
                if plan_step is None:
                    plan_step = next(
                        (s for s in self.steps if s.status in ("pending", "in_progress") and s.step_id != "s_root"),
                        None,
                    )
            if plan_step is not None and plan_step.status in ("pending", "in_progress"):
                plan_step.status = "verified"
                plan_step.receipt_ref = receipt
                bound_receipts.add(receipt)
                self.dirty = True
                updated += 1
            elif plan_step is None and len(self.steps) < 12:
                # Record unmatched verified receipt as its own sub-step (ahead of s_root if present)
                # without overwriting failed steps or prematurely verifying aggregate s_root.
                rec_goal = (rec.get("tool") if isinstance(rec, dict) else getattr(rec, "tool", None)) or str(sid)
                root_idx = next((i for i, s in enumerate(self.steps) if s.step_id == "s_root"), len(self.steps))
                self.steps.insert(
                    root_idx,
                    PlanStep(
                        step_id=str(sid),
                        goal=str(rec_goal)[:120],
                        status="verified",
                        verify_hint="verified tool receipt",
                        receipt_ref=receipt,
                    ),
                )
                bound_receipts.add(receipt)
                self.dirty = True
                updated += 1
        return updated

    def replan(
        self,
        failed_step_id: str,
        reason: str,
        new_steps: list[dict | PlanStep] | None = None,
    ) -> tuple[bool, str]:
        """Bounded replan preserving all already-verified steps intact."""
        self.active = True
        self.replan_count += 1
        self.plan_version += 1
        self.last_replan_reason = str(reason or "").strip()

        target = self._find(failed_step_id)
        if target is not None and target.status != "verified":
            if target.step_id != "s_root" or self.replan_count > self.max_replans:
                target.status = "failed"

        if self.replan_count > self.max_replans:
            self.halted = True
            self.halt_reason = (
                f"重规划次数超过上限 ({self.max_replans})，已安全停止。"
                f"最后失败步骤: {failed_step_id} ({self.last_replan_reason or '未知原因'})"
            )
            self.dirty = True
            return False, self.halt_reason

        # Verified steps are strictly immutable and preserved in order.
        verified = [s for s in self.steps if s.status == "verified"]
        verified_ids = {s.step_id for s in verified}
        if new_steps is not None:
            coerced = []
            for idx, item in enumerate(new_steps, len(verified) + 1):
                st = self._coerce(item, idx)
                if st.step_id in verified_ids:
                    continue
                coerced.append(st)
            self.steps = verified + coerced
        self.dirty = True
        return True, f"已触发第 {self.replan_count}/{self.max_replans} 次有界重规划 (plan_version={self.plan_version})。"

    def render_tail_note(self) -> str | None:
        """Emit compact tail-only state note strictly when dirty (KV-cache prefix safe)."""
        if not self.active or not self.dirty or not self.steps:
            return None
        compact_steps = [
            {
                "id": s.step_id,
                "goal": s.goal[:80],
                "status": s.status,
                **({"receipt": s.receipt_ref[:16]} if s.receipt_ref else {}),
            }
            for s in self.steps[:12]
        ]
        payload = {
            "v": self.plan_version,
            "replans": f"{self.replan_count}/{self.max_replans}",
            "steps": compact_steps,
        }
        if self.last_replan_reason:
            payload["lastReplan"] = self.last_replan_reason[:120]
        self.dirty = False
        return "[PlanState] " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    def snapshot(self) -> dict:
        return {
            "active": self.active,
            "planVersion": self.plan_version,
            "replanCount": self.replan_count,
            "maxReplans": self.max_replans,
            "halted": self.halted,
            "haltReason": self.halt_reason,
            "steps": [s.to_dict() for s in self.steps],
        }