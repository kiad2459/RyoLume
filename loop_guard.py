"""Loop/progress guard & 5-pattern semantic StuckDetector (0.4.3.09).

Covers 5 semantic stall patterns while preserving 100% LoopGuard API compatibility:
1. Exact repeat & varying-args low-progress same-tool loop (closes LOAD-04307 ST4, <= 4 steps halt).
2. A-B-A-B oscillation loop.
3. Same-file repeated edit-error non-convergence (default 3x).
4. Tool-less monologue / empty spin.
5. Repeated context overflow errors (>= 2x).
"""
from __future__ import annotations

import hashlib
import json
import re
import time


_WRITE_ACTIONS = frozenset({"write_file", "edit_file", "create_document", "organize_files"})
_WRITE_OK_PREFIXES = ("已写入", "已编辑", "已创建并回读", "已移动")
_DIGIT_NOISE_RE = re.compile(r"\b[0-9a-f]{8,}\b|\d+(?:\.\d+)?", re.I)
_CONTEXT_OVERFLOW_RE = re.compile(
    r"context[_\s-]*length[_\s-]*exceeded|maximum context length|prompt is too long|too many tokens|context window|input.*exceeds.*limit|上下文.*过长|超过.*上下文",
    re.I,
)


def _normalize_output_template(text: str) -> str:
    collapsed = _DIGIT_NOISE_RE.sub("#", (text or "")[:1200]).strip()
    return hashlib.sha256(collapsed.encode("utf-8", "replace")).hexdigest()[:16]


_DISTINCT_READ_TOOLS = frozenset({
    "read_file",
    "outline_file",
    "read_document",
    "file_info",
    "list_files",
    "repo_map",
    "governance_read_evidence",
})


def _target_key(action: dict) -> str:
    if not isinstance(action, dict):
        return ""
    parts = []
    for k in ("path", "file", "ref", "target", "command", "query", "url"):
        v = action.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(f"{k}:{v.strip()[:120]}")
            break
    for wk in ("start_line", "end_line", "start", "end", "page", "offset", "max_lines", "length"):
        wv = action.get(wk)
        if wv is not None:
            parts.append(f"{wk}={wv}")
    return "|".join(parts)


class LoopDetected(RuntimeError):
    pass


class LoopGuard:
    def __init__(
        self,
        repeat_limit=2,
        warning_limit=2,
        error_limit=2,
        clock=time.monotonic,
        idle_seconds=90,
        *,
        varying_tool_limit=4,
        edit_error_limit=3,
        monologue_limit=3,
        overflow_limit=2,
    ):
        self.repeat_limit = max(2, int(repeat_limit))
        self.warning_limit = max(1, int(warning_limit))
        self.error_limit = max(2, int(error_limit))
        self.varying_tool_limit = max(3, int(varying_tool_limit))
        self.edit_error_limit = max(2, int(edit_error_limit))
        self.monologue_limit = max(2, int(monologue_limit))
        self.overflow_limit = max(2, int(overflow_limit))

        self._counts = {}
        self._error_counts = {}
        self.state_version = 0
        self.warnings = 0
        self.duplicates_skipped = 0
        self.same_error_events = 0
        self.clock = clock
        self.last_progress = clock()
        self.idle_seconds = idle_seconds
        self.stalled = 0
        self.outputs = set()

        # 0.4.3.09 5-pattern semantic diagnostics
        self.halted = False
        self.reason = ""
        self.pattern = ""
        self.step_window = []
        self._recent_steps = []
        self._edit_fail_counts = {}
        self._last_edited_path = ""
        self._monologue_streak = 0
        self._last_monologue_hash = ""
        self._overflow_streak = 0

    @staticmethod
    def signature(action):
        try:
            return json.dumps(action, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        except (TypeError, ValueError):
            return repr(action)

    @staticmethod
    def is_context_overflow_error(text_or_exc) -> bool:
        return bool(_CONTEXT_OVERFLOW_RE.search(str(text_or_exc or "")))

    def diagnostic(self) -> dict:
        return {
            "halted": self.halted,
            "pattern": self.pattern,
            "reason": self.reason,
            "step_window": list(self.step_window[-8:]),
        }

    def _halt(self, pattern: str, reason: str):
        self.halted = True
        self.pattern = pattern
        self.reason = reason
        return ("任务已暂停：" + self.reason, True)

    def _warn(self, message, halt=False, pattern="exact_repeat"):
        self.warnings += 1
        if halt or self.warnings >= self.warning_limit:
            self.halted = True
            self.pattern = pattern
            self.reason = "检测到重复工具调用或相同错误且没有带来进展，任务已暂停。请调整指令、范围或方法后再继续。"
            return ("任务已暂停：" + self.reason, True)
        return (message, False)

    def before(self, action):
        if self.halted:
            return ("任务已暂停：" + self.reason, True)
        name = action.get("action")
        signature = self.signature(action)
        key = (signature, "write") if name in _WRITE_ACTIONS else (signature, self.state_version)
        count = self._counts.get(key, 0) + 1
        self._counts[key] = count
        if count < self.repeat_limit:
            return None
        self.duplicates_skipped += 1
        if name in {"read_file", "list_files", "outline_file", "repo_map"}:
            return self._warn("检测到重复工具调用，已跳过本次执行。请使用已有结果，或读取其他文件 / 行范围后继续。")
        if name in {"write_file", "edit_file"}:
            return self._warn("检测到相同写入重复，已跳过本次执行。请检查先前写入结果并继续，不要重复提交相同修改。")
        if name == "run_command":
            return self._warn("检测到相同状态下的重复命令，已跳过本次执行。请改变策略或总结已有结果。")
        return self._warn("检测到重复工具调用，已跳过本次执行。请调整策略后继续。")

    def after(self, action, result):
        if self.halted:
            return ("任务已暂停：" + self.reason, True)
        text = str(result or "")
        name = str(action.get("action") or "") if isinstance(action, dict) else ""
        target = _target_key(action)
        path = str(action.get("path") or "").strip() if isinstance(action, dict) else ""

        self._monologue_streak = 0
        self._overflow_streak = 0

        is_error = (
            text.startswith("操作失败：")
            or "用户拒绝" in text
            or text.startswith("只读规划模式：")
            or text.startswith("预览后文件变化")
            or text.startswith("预览后文件发生变化")
            or (text.startswith("EXIT ") and not text.startswith("EXIT 0"))
        )
        wrote_ok = (name in _WRITE_ACTIONS and text.startswith(_WRITE_OK_PREFIXES))
        if wrote_ok:
            self.state_version += 1
            if path:
                self._last_edited_path = path

        if name == "run_command" and text.startswith("EXIT 0") and self._last_edited_path:
            self._edit_fail_counts[self._last_edited_path] = 0

        # Record structured step window
        tpl_hash = _normalize_output_template(text)
        step_rec = {
            "tool": name,
            "target": target,
            "state": self.state_version,
            "error": is_error,
            "tpl": tpl_hash,
            "sig": self.signature(action),
        }
        self._recent_steps.append(step_rec)
        if len(self._recent_steps) > 16:
            self._recent_steps = self._recent_steps[-16:]
        self.step_window.append({"tool": name, "target": target, "error": is_error, "state": self.state_version})
        if len(self.step_window) > 16:
            self.step_window = self.step_window[-16:]

        # Pattern 5: Context overflow inside tool result
        if self.is_context_overflow_error(text):
            ov = self.record_context_overflow(text)
            if ov is not None:
                return ov

        # Pattern 3: Same-file repeated edit-error non-convergence (default 3x)
        if name in {"edit_file", "write_file"} and is_error and path:
            self._edit_fail_counts[path] = self._edit_fail_counts.get(path, 0) + 1
            if self._edit_fail_counts[path] >= self.edit_error_limit:
                return self._halt(
                    "edit_error_non_convergence",
                    f"检测到对同一文件 ({path}) 连续 {self._edit_fail_counts[path]} 次编辑-报错未收敛，已止损暂停。",
                )
        elif name == "run_command" and is_error and self._last_edited_path:
            # Edit -> failing command -> edit -> failing command cycle on the same file
            if len(self._recent_steps) >= 2 and self._recent_steps[-2]["tool"] in {"edit_file", "write_file"}:
                p = self._last_edited_path
                self._edit_fail_counts[p] = self._edit_fail_counts.get(p, 0) + 1
                if self._edit_fail_counts[p] >= self.edit_error_limit:
                    return self._halt(
                        "edit_error_non_convergence",
                        f"检测到对同一文件 ({p}) 连续 {self._edit_fail_counts[p]} 次编辑-报错未收敛，已止损暂停。",
                    )

        # Pattern 2: A-B-A-B oscillation loop
        if len(self._recent_steps) >= 4:
            a1, b1, a2, b2 = self._recent_steps[-4:]
            key_a1 = (a1["tool"], a1["target"])
            key_b1 = (b1["tool"], b1["target"])
            key_a2 = (a2["tool"], a2["target"])
            key_b2 = (b2["tool"], b2["target"])
            if key_a1 == key_a2 and key_b1 == key_b2 and key_a1 != key_b1:
                if a1["state"] == b2["state"] or (a1["tool"] in _WRITE_ACTIONS and b1["tool"] in _WRITE_ACTIONS):
                    return self._halt(
                        "ab_oscillation",
                        f"检测到 A-B-A-B 往复振荡循环 ({key_a1[0]} <-> {key_b1[0]})，已止损暂停。",
                    )

        # Pattern 1 (semantic): Varying-args low-progress same-tool loop (closes LOAD-04307 ST4, <= 4 steps)
        if len(self._recent_steps) >= self.varying_tool_limit:
            tail = self._recent_steps[-self.varying_tool_limit :]
            same_tool = len({s["tool"] for s in tail}) == 1 and bool(tail[0]["tool"])
            same_state = len({s["state"] for s in tail}) == 1
            if same_tool and same_state:
                tool_name = tail[0]["tool"]
                all_errors = all(s["error"] for s in tail)
                distinct_targets = {s["target"] for s in tail if s["target"]}
                # Legitimate multi-file or multi-window read calls (even when offloaded to similar preview JSON)
                # yield genuinely new information and must NOT trip varying_args_low_progress.
                is_distinct_reads = (
                    tool_name in _DISTINCT_READ_TOOLS
                    and not all_errors
                    and len(distinct_targets) == len(tail)
                )
                same_template = len({s["tpl"] for s in tail}) == 1
                same_target = len(distinct_targets) == 1 and bool(tail[0]["target"])
                if not is_distinct_reads and (all_errors or same_template or same_target):
                    return self._halt(
                        "varying_args_low_progress",
                        f"检测到同一工具 ({tool_name}) 在状态未推进下连续 {self.varying_tool_limit} 步变参低进展调用（语义死循环），已止损暂停。",
                    )

        # Legacy exact output stall & idle check
        # Repeated content at different confirmed source windows is still
        # legitimate progress (e.g. monthly tables with the same totals).
        paged = name in ("read_file","read_document","governance_read_evidence") and any(
            type(action.get(k)) is int and action[k]>=0 for k in ("start","start_line","page","offset"))
        meaningful = text.strip().casefold() not in ("","(empty)","empty","(no results)")
        coverage = target if paged and not is_error and meaningful else ""
        outcome = hashlib.sha256((coverage+"\0"+text).encode("utf8", "replace")).digest()
        self.stalled = self.stalled + 1 if outcome in self.outputs or not text.strip() else 0
        self.outputs.add(outcome)
        if not self.stalled:
            self.last_progress = self.clock()
        if self.stalled >= 4 or (self.stalled and self.clock() - self.last_progress >= self.idle_seconds):
            return self._warn("连续工具调用没有新结果", halt=True, pattern="exact_repeat")

        if is_error:
            digest = hashlib.sha256(text[:1000].encode("utf-8", "replace")).hexdigest()[:16]
            key = digest
            self._error_counts[key] = self._error_counts.get(key, 0) + 1
            if self._error_counts[key] >= self.error_limit:
                self.same_error_events += 1
                message, halt = self._warn(
                    "检测到相同错误重复出现。请先查看错误信息并调整参数、路径或方案，不要重复相同调用。",
                    pattern="same_error_repeat",
                )
                return ("任务已暂停：" + self.reason, True) if halt else (message, False)
        return None

    def record_model_turn(self, *, has_tool_calls: bool, text: str = "", is_final: bool = False):
        """Pattern 4: Detect consecutive tool-less monologue / empty spins that make no progress."""
        if self.halted:
            return ("任务已暂停：" + self.reason, True)
        if has_tool_calls or is_final:
            self._monologue_streak = 0
            self._last_monologue_hash = ""
            return None
        cleaned = (text or "").strip()
        h = _normalize_output_template(cleaned)
        if not cleaned or h == self._last_monologue_hash:
            self._monologue_streak += 1
        else:
            self._monologue_streak += 1
        self._last_monologue_hash = h
        if self._monologue_streak >= self.monologue_limit or (cleaned and self._monologue_streak >= 2 and h == self._last_monologue_hash):
            return self._halt(
                "toolless_monologue",
                f"检测到连续 {self._monologue_streak} 轮无工具独白/空转未推进任务，已止损暂停。",
            )
        return None

    def record_context_overflow(self, error_text: str):
        """Pattern 5: Halt safely on repeated context overflow errors (>= overflow_limit)."""
        if self.halted:
            return ("任务已暂停：" + self.reason, True)
        if not self.is_context_overflow_error(error_text):
            return None
        self._overflow_streak += 1
        if self._overflow_streak >= self.overflow_limit:
            return self._halt(
                "context_overflow_loop",
                f"检测到连续 {self._overflow_streak} 次触发上下文溢出错误，已安全停止。",
            )
        return None


StuckDetector = LoopGuard