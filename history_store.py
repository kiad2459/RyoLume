"""Workspace-scoped local conversations with atomic JSON persistence."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import re
import threading
import uuid

ID_RE=re.compile(r"^[A-Za-z0-9_-]{1,80}$")
MESSAGE_KINDS={"user","agent","tool","info","retry","event"}

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def empty_usage():
    return {"known":False,"prompt_tokens":0,"completion_tokens":0,"total_tokens":0,
            "cache_read_tokens":0,"cache_write_tokens":0,"cache_miss_tokens":0,"cache_known":False,
            "model_requests":0,"unknown_requests":0,"api_calls":0,"retries":0,"errors":0,"unknown_usage_responses":0}

def _usage(raw):
    out=empty_usage()
    if not isinstance(raw,dict):return out
    out["known"]=bool(raw.get("known"))
    for k in ("prompt_tokens","completion_tokens","total_tokens","cache_read_tokens","cache_write_tokens","cache_miss_tokens","model_requests","unknown_requests","api_calls","retries","errors","unknown_usage_responses"):
        v=raw.get(k,0)
        if isinstance(v,int) and v>=0:out[k]=v
    out["cache_known"]=bool(raw.get("cache_known"))
    return out

def _clean_message(m):
    if not isinstance(m,dict) or m.get("kind") not in MESSAGE_KINDS:return None
    value=str(m.get("value",""))[:240_000]
    out={"kind":m["kind"],"value":value,"ts":str(m.get("ts") or utc_now())[:40]}
    if m.get("local_only") is True:out["local_only"]=True
    if m.get("kind")=="agent" and isinstance(m.get("files"),list):
        files=[]
        for item in m["files"][:1024]:
            if (isinstance(item,dict) and re.fullmatch(r"[a-f0-9]{32}",str(item.get("id","")))
                    and re.fullmatch(r"[a-f0-9]{64}",str(item.get("sha256","")))
                    and type(item.get("size")) is int and isinstance(item.get("path"),str)
                    and 1<=len(item["path"])<=400):
                receipt={k:item[k] for k in ("id","path","sha256","size")}
                if "kind" in item:
                    if item["kind"] not in ("text","moved"):continue
                    receipt["kind"]=item["kind"]
                files.append(receipt)
        if files:out["files"]=files
    if isinstance(m.get("status"),str):out["status"]=m["status"][:40]
    return out

CHECKPOINT_STATES={"running","paused","budget_exceeded","failed","cancelled"}


def _checkpoint(value,messages):
    if not isinstance(value,dict):return None
    first=value.get("first")
    if (type(first) is not int or not 0<=first<len(messages) or messages[first]["kind"]!="user"
            or not re.fullmatch(r"t-\d+-[0-9a-f]{6}",str(value.get("task_id","")))
            or value.get("state") not in CHECKPOINT_STATES
            or not re.fullmatch(r"[0-9a-f]{64}",str(value.get("scope","")))):
        return None
    return dict(task_id=value["task_id"],first=first,scope=value["scope"],
                state=value["state"],can_draft=value.get("can_draft") is True)


def scope_digest(scope):
    return hashlib.sha256(json.dumps(scope,sort_keys=True,ensure_ascii=False).encode("utf8")).hexdigest()


def normalize_conversation(raw):
    if not isinstance(raw,dict) or not isinstance(raw.get("id"),str) or not ID_RE.fullmatch(raw["id"]):
        raise ValueError("会话文件无效")
    messages=[]
    if isinstance(raw.get("messages"),list):
        for m in raw["messages"]:
            c=_clean_message(m)
            if c:messages.append(c)
    scope=raw.get("context_scope") if isinstance(raw.get("context_scope"),dict) else None
    clean_scope=None
    if scope:
        clean_scope={"mode":str(scope.get("mode","")),"model":str(scope.get("model",""))[:240],"workspace":str(scope.get("workspace",""))[:1000],
                     "provider_id":str(scope.get("provider_id",""))[:80],
                     "base_url":str(scope.get("base_url",""))[:500]}
    idx=raw.get("context_from_index",0)
    return {
        "id":raw["id"],"title":str(raw.get("title") or "新对话")[:120],
        "workspace":str(raw.get("workspace") or "")[:1000],
        "created_at":str(raw.get("created_at") or utc_now())[:40],
        "updated_at":str(raw.get("updated_at") or raw.get("created_at") or utc_now())[:40],
        "messages":messages,"archived":raw.get("archived") is True,"context_scope":clean_scope,
        "context_from_index":idx if isinstance(idx,int) and idx>=0 else 0,
        "usage":_usage(raw.get("usage")),
        "checkpoint":_checkpoint(raw.get("checkpoint"),messages),
    }

def _workspace_key(value):
    if not isinstance(value,str) or not value.strip():return ""
    try:return os.path.normcase(os.path.abspath(value))
    except (OSError,ValueError):return value

class ConversationStore:
    def __init__(self,directory):
        self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True)
        self._lock=threading.RLock()
        self._summaries={}  # UI index only. Model context always loads the archive.

    def _path(self,cid):
        if not isinstance(cid,str) or not ID_RE.fullmatch(cid):raise ValueError("会话 ID 无效")
        p=(self.directory/(cid+".json")).resolve()
        if p.parent!=self.directory.resolve():raise ValueError("会话路径越界")
        return p

    def exists(self,cid):
        try:return self._path(cid).is_file()
        except ValueError:return False

    def load(self,cid):
        with self._lock:
            p=self._path(cid)
            if not p.is_file():raise FileNotFoundError("会话不存在")
            clean=normalize_conversation(json.loads(p.read_text(encoding="utf-8-sig")))
            if clean["id"]!=cid:raise ValueError("会话 ID 与文件名不一致")
            return clean

    def save(self,conv):
        clean=normalize_conversation(conv)
        clean["updated_at"]=utc_now()
        with self._lock:
            p=self._path(clean["id"]);p.parent.mkdir(parents=True,exist_ok=True)
            tmp=p.with_name(p.name+".tmp-"+str(os.getpid())+str(threading.get_ident()))
            try:
                tmp.write_text(json.dumps(clean,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8",newline="\n")
                os.replace(tmp,p)
                self._summaries.pop(clean["id"],None)
            finally:
                tmp.unlink(missing_ok=True)
        return clean  # normalize_conversation constructs a fresh, detached record.

    def ensure(self,cid,workspace,title="新对话"):
        try:return self.load(cid)
        except FileNotFoundError:
            now=utc_now()
            return self.save({"id":cid,"title":title,"workspace":_workspace_key(workspace),
                              "created_at":now,"updated_at":now,"messages":[],"context_scope":None,
                              "context_from_index":0,"usage":empty_usage()})

    @staticmethod
    def _append(conv,kind,value,**extra):
        msg={"kind":kind,"value":str(value)[:240_000],"ts":utc_now(),
             **{k:extra[k] for k in ("status","local_only","files") if k in extra}}
        conv["messages"].append(msg)
        if kind=="user" and (conv["title"]=="新对话" or not conv["title"]):
            conv["title"]=re.sub(r"\s+"," ",str(value)).strip()[:36] or "新对话"

    def add_message(self,cid,kind,value,**extra):
        with self._lock:
            conv=self.load(cid)
            if (conv.get("checkpoint") or {}).get("state")=="running":
                extra["local_only"]=True
            self._append(conv,kind,value,**extra)
            return self.save(conv)

    def begin_turn(self,conv,task_id,value,scope,*,can_draft=False):
        """One atomic write. A crash leaves this turn isolated from model history."""
        with self._lock:
            conv=dict(conv,messages=list(conv["messages"]))
            conv["checkpoint"]=dict(task_id=task_id,first=len(conv["messages"]),
                scope=scope_digest(scope),state="running",can_draft=bool(can_draft))
            self._append(conv,"user",value,local_only=True)
            return self.save(conv)

    def finish_turn(self,cid,task_id,text,status,scope,start,*,private,files,usage):
        """Commit reply, evidence visibility, checkpoint and reported usage together."""
        with self._lock:
            conv=self.load(cid)
            cp=conv.get("checkpoint")
            if (not cp or cp["task_id"]!=task_id or cp["state"]!="running"
                    or cp["scope"]!=scope_digest(scope)):
                raise ValueError("Task checkpoint changed")
            public_turn=bool(scope and status=="complete" and not private)
            self._append(conv,"agent",text,status=status,local_only=not public_turn,files=files)
            if public_turn:
                if not 0<=start<=cp["first"]:raise ValueError("Invalid context boundary")
                conv["context_scope"]=scope
                conv["context_from_index"]=start
                for m in conv["messages"][cp["first"]:]:
                    if (m["kind"] in ("user","agent") or
                            (m["kind"]=="info" and m["value"].startswith("Evidence · "))):
                        m.pop("local_only",None)
            if status=="complete":conv["checkpoint"]=None
            else:
                cp["state"]=status
                if private:cp["can_draft"]=False
            if usage is not None:self._accumulate(conv,usage)
            return self.save(conv)

    def rename(self,cid,title):
        with self._lock:
            conv=self.load(cid)
            clean=re.sub(r"[\r\n\t]+"," ",str(title or "")).strip()[:80]
            if not clean:raise ValueError("会话标题不能为空")
            conv["title"]=clean;return self.save(conv)

    def delete(self,cid):
        with self._lock:
            p=self._path(cid)
            self._summaries.pop(cid,None)
            if p.exists():p.unlink();return True
            return False

    def retain_previous_context(self,cid,limit,scope,prior_start):
        """Keep a failed, stopped or manual turn on disk, out of future requests."""
        with self._lock:
            conv=self.load(cid)
            if not 0<=limit<=len(conv["messages"]):raise ValueError("Invalid context boundary")
            for message in conv["messages"][limit:]:
                message["local_only"]=True
            conv["context_scope"]=scope
            conv["context_from_index"]=prior_start
            return self.save(conv)

    def update_context(self,cid,scope,context_from_index):
        with self._lock:
            conv=self.load(cid);conv["context_scope"]=scope;conv["context_from_index"]=max(0,int(context_from_index))
            return self.save(conv)

    @staticmethod
    def _accumulate(conv,delta):
        u=conv["usage"];d=_usage(delta)
        had_usage=bool(u.get("model_requests"))
        for k in ("prompt_tokens","completion_tokens","total_tokens","cache_read_tokens","cache_write_tokens","cache_miss_tokens","model_requests","unknown_requests","api_calls","retries","errors","unknown_usage_responses"):
            u[k]=int(u.get(k,0))+int(d.get(k,0))
        u["known"]=bool(d.get("known") and (not had_usage or u.get("known")))
        u["cache_known"]=(d.get("cache_known",False) if not had_usage else bool(u.get("cache_known") and d.get("cache_known")))

    def merge_usage(self,cid,delta):
        with self._lock:
            conv=self.load(cid)
            self._accumulate(conv,delta)
            return self.save(conv)

    def summary(self,conv):
        messages=conv.get("messages",[])
        preview=""
        for m in reversed(messages):
            if m.get("kind")=="user":preview=m.get("value","");break
        return {"id":conv["id"],"title":conv["title"],"workspace":conv["workspace"],
                "created_at":conv["created_at"],"updated_at":conv["updated_at"],
                "message_count":len(messages),"preview":preview[:100],"usage":conv["usage"],"archived":conv.get("archived",False)}

    def set_archived(self,cid,archived):
        with self._lock:
            conv=self.load(cid)
            conv["archived"]=archived is True
            return self.save(conv)

    def list_summaries(self,workspace=None,query="",archived=False):
        with self._lock:
            rows=[];needle=str(query or "").strip().casefold();wanted=_workspace_key(workspace) if workspace else ""
            paths=list(self.directory.glob("*.json"))
            active={p.stem for p in paths}
            for cid in self._summaries.keys()-active:self._summaries.pop(cid,None)
            for p in paths:
                try:
                    if not ID_RE.fullmatch(p.stem) or p.is_symlink():continue
                    st=p.stat()
                    stamp=(st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
                    cached=self._summaries.get(p.stem)
                    conv=None
                    if cached and cached[0]==stamp:
                        summary=cached[1]
                    else:
                        conv=self.load(p.stem)
                        summary=self.summary(conv)
                        if len(self._summaries)>=1024:self._summaries.pop(next(iter(self._summaries)))
                        self._summaries[p.stem]=(stamp,summary)
                    if wanted and _workspace_key(summary["workspace"])!=wanted:continue
                    if summary.get("archived",False)!=(archived is True):continue
                    if needle:
                        conv=conv or self.load(p.stem)
                        if (needle not in conv["title"].casefold() and
                                not any(needle in m["value"].casefold() for m in conv["messages"])):continue
                    rows.append(deepcopy(summary))
                except (ValueError,KeyError,TypeError,OSError,UnicodeError):continue
            rows.sort(key=lambda x:x["updated_at"],reverse=True)
            return rows

    def count(self):
        try:return len([p for p in self.directory.glob("*.json") if ID_RE.fullmatch(p.stem)])
        except OSError:return 0
