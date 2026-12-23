"""Workspace-scoped local conversations with atomic JSON persistence."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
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
        for item in m["files"][:32]:
            if (isinstance(item,dict) and re.fullmatch(r"[a-f0-9]{32}",str(item.get("id","")))
                    and re.fullmatch(r"[a-f0-9]{64}",str(item.get("sha256","")))
                    and type(item.get("size")) is int and isinstance(item.get("path"),str)
                    and 1<=len(item["path"])<=400):
                files.append({k:item[k] for k in ("id","path","sha256","size")})
        if files:out["files"]=files
    if isinstance(m.get("status"),str):out["status"]=m["status"][:40]
    return out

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
    }

def _workspace_key(value):
    if not isinstance(value,str) or not value.strip():return ""
    try:return os.path.normcase(os.path.abspath(value))
    except (OSError,ValueError):return value

class ConversationStore:
    def __init__(self,directory):
        self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True)
        self._lock=threading.RLock()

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
            return normalize_conversation(json.loads(p.read_text(encoding="utf-8-sig")))

    def save(self,conv):
        clean=normalize_conversation(conv)
        clean["updated_at"]=utc_now()
        with self._lock:
            p=self._path(clean["id"]);p.parent.mkdir(parents=True,exist_ok=True)
            tmp=p.with_name(p.name+".tmp-"+str(os.getpid())+str(threading.get_ident()))
            tmp.write_text(json.dumps(clean,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
            os.replace(tmp,p)
        return deepcopy(clean)

    def ensure(self,cid,workspace,title="新对话"):
        try:return self.load(cid)
        except FileNotFoundError:
            now=utc_now()
            return self.save({"id":cid,"title":title,"workspace":_workspace_key(workspace),
                              "created_at":now,"updated_at":now,"messages":[],"context_scope":None,
                              "context_from_index":0,"usage":empty_usage()})

    def add_message(self,cid,kind,value,**extra):
        with self._lock:
            conv=self.load(cid)
            msg={"kind":kind,"value":str(value)[:240_000],"ts":utc_now(),**{k:v for k,v in extra.items() if k in {"status","local_only","files"}}}
            conv["messages"].append(msg)
            if kind=="user" and (conv["title"]=="新对话" or not conv["title"]):
                conv["title"]=re.sub(r"\s+"," ",str(value)).strip()[:36] or "新对话"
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

    def merge_usage(self,cid,delta):
        with self._lock:
            conv=self.load(cid);u=conv["usage"];d=_usage(delta)
            had_usage=bool(u.get("model_requests"))
            for k in ("prompt_tokens","completion_tokens","total_tokens","cache_read_tokens","cache_write_tokens","cache_miss_tokens","model_requests","unknown_requests","api_calls","retries","errors","unknown_usage_responses"):
                u[k]=int(u.get(k,0))+int(d.get(k,0))
            u["known"]=bool(d.get("known") and (not had_usage or u.get("known")))
            u["cache_known"]=(d.get("cache_known",False) if not had_usage else bool(u.get("cache_known") and d.get("cache_known")))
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
            for p in self.directory.glob("*.json"):
                try:conv=self.load(p.stem)
                except Exception:continue
                if wanted and _workspace_key(conv["workspace"])!=wanted:continue
                if conv.get("archived",False)!=(archived is True):continue
                if needle:
                    hay=(conv["title"]+"\n"+"\n".join(m.get("value","") for m in conv["messages"])).casefold()
                    if needle not in hay:continue
                rows.append(self.summary(conv))
            rows.sort(key=lambda x:x["updated_at"],reverse=True)
            return rows

    def count(self):
        try:return len([p for p in self.directory.glob("*.json") if ID_RE.fullmatch(p.stem)])
        except OSError:return 0
