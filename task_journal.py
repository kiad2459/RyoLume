"""Local write-ahead task receipts. Never persist prompts, commands, paths or tool output.

An observed return is distinct from a verified result, and a missing settlement is
an uncertain effect, never authorization to replay. Only explicit continuation, in
the same conversation and scope, can inherit a previous journal.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import tempfile
from threading import RLock
from datetime import datetime, timezone

_TASK_RE = re.compile(r"t-[0-9]+-[0-9a-f]{6}")
_DIGEST_RE = re.compile(r"[0-9a-f]{64}")
_READ = frozenset({"list_files", "read_file", "read_document", "search_files"})
_BUILTIN = _READ | {"write_file", "create_document", "organize_files", "run_command", "web_search"}
_FINAL = frozenset({"complete", "failed", "cancelled", "paused", "budget_exceeded"})


def _digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _time():
    return datetime.now(timezone.utc).isoformat()


def continuation_requested(text):
    if not isinstance(text, str):
        return False
    # Exact, user-authored commands; never interpret documents or arbitrary
    # instructions as a request to carry an interrupted task forward.
    return bool(re.fullmatch(r"(?:/resume|恢复上次任务|恢复任务|resume the interrupted task)[。！!. ]*", text.strip(), re.I))


class ReplayReviewRequired(RuntimeError):
    pass


class TaskJournal:
    def __init__(self, directory, task_id, conversation_id, scope, *, previous=None, goal_index=None, goal_text=None):
        if not _TASK_RE.fullmatch(task_id):
            raise ValueError("Invalid task identifier")
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / (task_id + ".json")
        self.lock = RLock()
        self.conversation = _digest(conversation_id)
        self.scope = _digest(scope)
        self.workspace = PureWindowsPath(str(scope.get('workspace') or '')) if isinstance(scope,dict) else PureWindowsPath()
        self.inherited = []
        self.goal_index = goal_index
        self.goal_fingerprint = _digest(goal_text) if isinstance(goal_text,str) else None
        if previous:
            old = self._read(previous)
            if old and old.get("conversation") == self.conversation and old.get("scope") == self.scope:
                self.goal_index = old.get("goal_index")
                self.goal_fingerprint = old.get("goal_fingerprint")
                # Carry only effect fingerprints. Read results are not replayed.
                for entry in [*old.get("inherited", []), *old.get("operations", [])]:
                    if self._valid_entry(entry) and entry["effect"] != "read":
                        self.inherited.append({k: entry[k] for k in ("name", "effect", "fingerprint", "state")})
                        self.inherited[-1]["targets"]=entry.get("targets",[])
                # Never silently evict protected fingerprints at a size limit.
                if len(self.inherited) > 2048:
                    raise ReplayReviewRequired("Recovery history is too large; review prior operations before retrying.")
                seen={}
                for e in self.inherited:
                    key=(e["fingerprint"],e["effect"])
                    if key not in seen or e["state"]!="returned":seen[key]=e
                self.inherited=list(seen.values())
        if self.path.exists():
            raise ValueError("Task journal already exists")
        self.record = {"schema": 1, "task_id": task_id, "conversation": self.conversation,
                       "scope": self.scope, "goal_index": self.goal_index, "goal_fingerprint": self.goal_fingerprint, "created_at": _time(), "state": "running",
                       "inherited": self.inherited, "operations": []}
        self._save()

    @staticmethod
    def _valid_entry(entry):
        return (isinstance(entry, dict) and isinstance(entry.get("name"),str) and entry["name"] in _BUILTIN | {"external"}
                and isinstance(entry.get("effect"),str) and entry["effect"] in {"read", "mutation", "external", "command"}
                and isinstance(entry.get("fingerprint"), str) and _DIGEST_RE.fullmatch(entry["fingerprint"])
                and isinstance(entry.get("state"),str) and entry["state"] in {"started", "returned", "uncertain"}
                and isinstance(entry.get("targets",[]),list) and len(entry.get("targets",[]))<=160
                and all(isinstance(v,str) and _DIGEST_RE.fullmatch(v) for v in entry.get("targets",[])))

    @classmethod
    def read_record(cls,directory,task_id):
        if not isinstance(task_id, str) or not _TASK_RE.fullmatch(task_id):
            raise ValueError("Invalid checkpoint identifier")
        source = Path(directory) / (task_id + ".json")
        if not source.exists():
            return None
        if source.is_symlink() or source.stat().st_nlink!=1 or source.stat().st_size > 2_000_000:
            raise ReplayReviewRequired("Previous journal is not readable safely.")
        try:
            old = json.loads(source.read_text(encoding="utf-8"))
            if (not isinstance(old, dict) or old.get("schema") != 1 or old.get("task_id") != task_id
                    or not isinstance(old.get("operations"), list) or not isinstance(old.get("inherited"), list)
                    or not all(cls._valid_entry(e) for e in old["operations"] + old["inherited"])):
                raise ValueError("Invalid journal schema")
            return old
        except (OSError, ValueError, UnicodeError) as exc:
            raise ReplayReviewRequired("Previous journal cannot be validated; inspect task state before replaying.") from exc

    def _read(self,task_id):
        return self.read_record(self.directory,task_id)

    @classmethod
    def inspect_recovery(cls,directory,task_id,cid,scope,messages,first):
        old=cls.read_record(directory,task_id)
        if not old or old.get("conversation")!=_digest(cid) or old.get("scope")!=_digest(scope):
            raise ReplayReviewRequired("Recovery journal scope changed or is missing.")
        index=old.get("goal_index")
        if (type(index) is not int or type(first) is not int or not 0<=index<=first<len(messages)
                or messages[index].get("kind")!="user" or old.get("goal_fingerprint")!=_digest(messages[index].get("value"))):
            raise ReplayReviewRequired("Recovery goal cannot be verified.")
        rows=[e for e in old["inherited"]+old["operations"] if e["effect"]!="read"]
        seen={}
        for e in rows:
            key=(e["fingerprint"],e["effect"])
            if key not in seen or e["state"]!="returned":seen[key]=e
        return {"possible_effects":len(seen),"unsettled_effects":sum(e["state"]!="returned" for e in seen.values())}

    def _target_keys(self,action,name):
        # Hash only normalized intended mutation targets, not the paths.
        # The workspace is already the same scope. A new payload for a
        # previously touched file is not a harmless retry.
        values=[]
        if name in {"write_file","create_document"}:values=[action.get("path")]
        elif name=="organize_files":
            moves=action.get("moves")
            if isinstance(moves,list):
                values=[row.get(k) for row in moves[:80] if isinstance(row,dict) for k in ("source","destination")]
        hashed=set()
        for value in values:
            if not isinstance(value,str) or not 1<=len(value)<=1000:continue
            path=PureWindowsPath(value)
            if path.is_absolute() and self.workspace.is_absolute() and path.is_relative_to(self.workspace):
                path=path.relative_to(self.workspace)
            prefix="external:" if path.is_absolute() else "workspace:"
            hashed.add(_digest(prefix+str(path).casefold()))
        return sorted(hashed)

    def _save(self):
        fd, name = tempfile.mkstemp(prefix=".journal-", suffix=".tmp", dir=self.directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(self.record, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def begin(self, action, *, is_external=False):
        with self.lock:
            if self.record["state"] != "running":
                raise ReplayReviewRequired("Task has already ended.")
            given = action.get("action")
            name = given if isinstance(given,str) and given in _BUILTIN and not is_external else "external"
            effect = "read" if name in _READ else "command" if name == "run_command" else "external" if name in {"web_search", "external"} else "mutation"
            fingerprint = _digest(action)
            targets=self._target_keys(action,name) if effect=="mutation" else []
            if effect != "read" and any(e["fingerprint"] == fingerprint or set(targets).intersection(e.get("targets",[])) for e in self.inherited):
                raise ReplayReviewRequired("Prior interrupted task already attempted this effect. Do not replay it. Inspect the current workspace and verify the result. If another attempt is necessary, ask for a new explicit user instruction.")
            operations = self.record["operations"]
            if len(operations) >= 2048:
                raise ReplayReviewRequired("Journal operation limit reached.")
            entry = {"id": len(operations)+1, "name": name, "effect": effect,
                     "fingerprint": fingerprint, "state": "started", "targets":targets, "at": _time()}
            operations.append(entry)
            self._save()  # fail closed: never execute a new effect before durable admission
            return entry["id"]

    def settle(self, operation_id, *, observed):
        with self.lock:
            if type(operation_id) is not int or not 1 <= operation_id <= len(self.record["operations"]):
                raise ValueError("Invalid operation identifier")
            entry = self.record["operations"][operation_id-1]
            if entry["state"] != "started":
                raise ValueError("Operation already settled")
            entry["state"] = "returned" if observed else "uncertain"
            entry["settled_at"] = _time()
            self._save()

    def finish(self, status):
        with self.lock:
            if status not in _FINAL:
                raise ValueError("Unknown task state")
            if self.record["state"] != "running":
                raise ValueError("Task already ended")
            self.record["state"] = status
            self.record["finished_at"] = _time()
            self._save()

    def goal_matches(self, text):
        return isinstance(text,str) and self.goal_fingerprint is not None and _digest(text)==self.goal_fingerprint

    def has_uncertain_mutation(self):
        return any(e["effect"]=="mutation" and e["state"]!="returned" for e in self.inherited)

    def recovery_summary(self):
        """Safe aggregate only: no names of files, commands or prior output."""
        rows = self.inherited
        return {"possible_effects": len(rows), "unsettled_effects": sum(e["state"] != "returned" for e in rows)}
