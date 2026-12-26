"""Lease-scoped, user-protected checkpoints for explicitly selected text.

The WebView supplies bytes, not a trusted filesystem path. Never reopen an
attachment by name. Cache only selected ranges, expire them, revalidate the
protected source digest and require an explicit action before another send.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
import zlib

from document_workflow import DocumentJob, compact, fingerprint
from history_store import scope_digest

TTL=24*60*60
MAX_RECORD=64*1024*1024
_JOB=re.compile(r"t-\d+-[0-9a-f]{6}\Z")
_FILE=re.compile(r"[0-9a-f]{64}\.t-\d+-[0-9a-f]{6}\.(source|state)\Z")
EXTRA={"token_budget":("max_total_tokens",2_000_000),"budget_tokens":("max_input",2_000_000),
       "request_budget":("max_model_requests",100),"budget_steps":("step_limit",100),
       "time_budget":("max_seconds",3600),"budget_wall_time":("max_seconds",3600),
       "cost_budget":("max_usd",1000)}


class CannotResume(ValueError):
    def __init__(self,reason):
        self.reason=reason
        super().__init__("文档进度无法核验，请重新选择附件。 / Check the original selection.")


def _protect(data,purpose,decrypt=False):
    """Windows CurrentUser DPAPI, separate purpose for each record, no UI."""
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[("size",wintypes.DWORD),("data",ctypes.POINTER(ctypes.c_ubyte))]
    pt=ctypes.POINTER(Blob)
    crypt=ctypes.WinDLL("crypt32",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes=[pt,ctypes.POINTER(wintypes.LPWSTR) if decrypt else wintypes.LPCWSTR,
                 pt,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,pt]
    fn.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p]
    kernel.LocalFree.restype=ctypes.c_void_p
    src=Blob(len(data),(ctypes.c_ubyte*len(data)).from_buffer_copy(data))
    entropy=Blob(len(purpose),(ctypes.c_ubyte*len(purpose)).from_buffer_copy(purpose))
    dst=Blob()
    if not fn(ctypes.byref(src),None if decrypt else "LumeGlide document",
              ctypes.byref(entropy),None,None,1,ctypes.byref(dst)):
        raise CannotResume("integrity")
    try:
        if not 0<dst.size<=MAX_RECORD:raise CannotResume("integrity")
        return ctypes.string_at(dst.data,dst.size)
    finally:
        kernel.LocalFree(ctypes.cast(dst.data,ctypes.c_void_p))


def _safe(node):
    if node.is_symlink() or (hasattr(node,"is_junction") and node.is_junction()):
        raise CannotResume("integrity")


class DocumentStore:
    def __init__(self,profile,*,clock=time.time):
        self.root=Path(profile).resolve()/"document-checkpoints"
        self.lock=threading.RLock()
        self.clock=clock
        self.durable=os.name=="nt"
        self.volatile={}
        self.generation=0
        self.revoked=set()
        try:self.cleanup()
        except (ValueError,OSError):pass  # A broken optional cache cannot disable chat.

    def _path(self,cid,root,kind):
        if not _JOB.fullmatch(root) or kind not in ("source","state"):raise CannotResume("integrity")
        _safe(self.root)
        node=self.root/(fingerprint(cid)+"."+root+"."+kind)
        _safe(node)
        return node

    def _write(self,cid,root,kind,record):
        node=self._path(cid,root,kind)
        raw=compact(record).encode()
        if len(raw)>MAX_RECORD:raise CannotResume("storage")
        if not self.durable:
            self.volatile[node.name]=raw
            return
        payload=_protect(zlib.compress(raw,1),b"LumeGlide/doc/v1/"+node.name.encode())
        self.root.mkdir(parents=True,exist_ok=True)
        _safe(self.root)
        with tempfile.NamedTemporaryFile(dir=self.root,prefix=".writing-",delete=False) as tmp:
            path=Path(tmp.name)
            try:
                tmp.write(payload)
                tmp.flush()
                os.fsync(tmp.fileno())
            except BaseException:
                tmp.close()
                path.unlink(missing_ok=True)
                raise
        try:os.replace(path,node)
        finally:path.unlink(missing_ok=True)

    def _read(self,cid,root,kind):
        node=self._path(cid,root,kind)
        if not self.durable:
            raw=self.volatile.get(node.name)
            if not raw:raise CannotResume("expired")
        else:
            if not node.is_file():raise CannotResume("expired")
            if not 0<node.stat().st_size<=MAX_RECORD:raise CannotResume("integrity")
            decrypted=_protect(node.read_bytes(),b"LumeGlide/doc/v1/"+node.name.encode(),True)
            decoder=zlib.decompressobj()
            raw=decoder.decompress(decrypted,MAX_RECORD+1)
            if not decoder.eof or decoder.unused_data or len(raw)>MAX_RECORD:raise CannotResume("integrity")
        data=json.loads(raw)
        if data.get("version")!=1 or data.get("cid")!=cid or data.get("root")!=root:
            raise CannotResume("integrity")
        return data

    def cleanup(self,cid=None,root=None,*,revoke=False):
        with self.lock:
            _safe(self.root)
            if revoke:self.generation+=1
            prefix=fingerprint(cid)+"." if cid else ""
            if root:prefix+=root+"."
            if self.root.is_dir():
                for node in self.root.iterdir():
                    if not node.name.startswith(prefix) or not _FILE.fullmatch(node.name):continue
                    _safe(node)
                    if cid or revoke or self.clock()-node.stat().st_mtime>=TTL:
                        node.unlink(missing_ok=True)
            for name in list(self.volatile):
                if name.startswith(prefix) and (revoke or cid):self.volatile.pop(name,None)

    def invalidate(self,cid,root,reason):
        with self.lock:
            self.revoked.add((cid,root))
            self._write(cid,root,"state",{"version":1,"cid":cid,"root":root,"invalid":reason})
            node=self._path(cid,root,"source")
            self.volatile.pop(node.name,None)
            if self.durable:node.unlink(missing_ok=True)

    def replacement(self,cid,root,item):
        """A reselected name with another revision invalidates that saved copy."""
        if not root:return
        with self.lock:
            try:record=self._read(cid,root,"state")
            except (OSError,ValueError,zlib.error):return
            for old in record.get("selected",[]):
                if old["name"].casefold()==item["name"].casefold() and old["revision"]!=item.get("revision"):
                    self.invalidate(cid,root,"changed")
                    return

    def bind(self,cid,root,job,scope,provider,effort,prompt,ledger,*,resume=None,valid=lambda:True):
        """Store the large immutable selection once, then small atomic checkpoints."""
        with self.lock:
            generation=self.generation
            if not valid() or (cid,root) in self.revoked:raise CannotResume("revoked")
            if resume:
                base=resume
            else:
                base={"version":1,"cid":cid,"root":root,"scope":scope_digest(scope),
                      "provider_kind":provider["kind"],"effort":effort,"expires":self.clock()+TTL,
                      "effects":[],"read_only":True,
                      "selected":[{k:s[k] for k in ("name","revision","first","last")}
                                  for doc in job.sources for s in [doc,*doc["aliases"]]]}
                source={**base,"sources":job.sources,"goal":job.goal,"prompt":prompt}
                base["source_hash"]=fingerprint(compact(source))
                self._write(cid,root,"source",source)

        def persist():
            with self.lock:
                if not valid() or generation!=self.generation or (cid,root) in self.revoked:
                    raise CannotResume("revoked")
                self._write(cid,root,"state",{**base,"data":job.state,"budget":ledger.checkpoint(),
                    "summary":job.metrics(),"ticket":secrets.token_hex(16)})
        job.save=persist
        ledger.before_send=persist
        persist()

    def read(self,cid,cp,scope,provider,effort,*,restore=False):
        root=cp["document"]
        with self.lock:
            state=self._read(cid,root,"state")
            if state.get("invalid"):raise CannotResume(state["invalid"])
            if (cid,root) in self.revoked:raise CannotResume("revoked")
            if not 0<state["expires"]-self.clock()<=TTL:raise CannotResume("expired")
            if not (state["read_only"] and not state["effects"] and not cp.get("evidence")):
                raise CannotResume("effects")
            if (scope_digest(scope)!=state["scope"] or cp["scope"]!=state["scope"] or
                    state["provider_kind"]!=provider["kind"] or state["effort"]!=effort):
                raise CannotResume("scope")
            if not restore:return state
            source=self._read(cid,root,"source")
            if state["source_hash"]!=fingerprint(compact(source)):raise CannotResume("changed")
            job=DocumentJob(source["sources"],source["goal"],state=state["data"])
            if job.total:job.verify()
            base={k:v for k,v in state.items() if k not in ("data","budget","ticket","summary")}
            return job,source["prompt"],base,state["budget"]

    def describe(self,cid,cp,scope,provider,effort):
        state=self.read(cid,cp,scope,provider,effort)
        b=state["budget"]
        error=b["exceeded_code"] or state["summary"]["stop_reason"]
        warning=b["uncertain"] or b["unknown_attempts"] or b["pending"]
        limited=b["max_usd"] or b["max_input"] or "max_total_tokens" in b["hard"]
        field,maximum=EXTRA.get(error,("",0))
        if field and field not in b["hard"] and field not in ("max_usd","step_limit","max_input"):
            field=""  # A soft batch timeout needs confirmation to retry, not more spend.
        reason=""
        if state["provider_kind"]=="chatgpt_plan" and error in ("token_budget","cost_budget"):
            reason="provider_output_limit"
        elif warning and limited:reason="usage_unknown"
        elif field and b["granted"]:reason="already_extended"
        elif error=="provider_refusal":reason="provider_refusal"
        elif error=="output_limit" and state["data"].get("output_blocked"):
            from model_capabilities import capabilities_for,effective_output
            meta=(provider.get("model_metadata") or {}).get(scope["model"],{})
            caps=capabilities_for(provider["kind"],scope["model"],meta,provider.get("base_url",""))
            cap=effective_output(provider,caps) or 4096
            if cap<=state["data"]["output_blocked"]["cap"]:reason="output_limit"
        info={"available":True,"document":True,"state":cp["state"],
              "can_resume":not reason,"reason":reason,"ticket":state["ticket"],
              "actual":b["observed_total_tokens"],"estimated":b["estimated_tokens"],
              "dispatched":b["requests_started"],"coverage":state["summary"],
              "stop_reason":error,"durable":self.durable,"interrupted":bool(b["pending"]),
              "limit_field":field,"remaining":b["remaining_tokens"],"extension":None}
        if field and not reason:
            amount=b[field]
            if field in ("max_model_requests","step_limit"):
                pending=state["summary"]["parts"]-state["summary"]["done"]
                amount=max(1,pending+int(state["summary"]["stage"]!="direct"))
            info["extension"]={"field":field,"previous":b[field],"max":maximum,
                               "amount":min(maximum,amount)}
        return info

    def confirm(self,cid,cp,scope,provider,effort,action):
        with self.lock:
            info=self.describe(cid,cp,scope,provider,effort)
            if (not info["can_resume"] or not isinstance(action,dict) or
                    action.get("ticket")!=info["ticket"] or action.get("root")!=cp["document"]):
                raise CannotResume("confirmation")
            extension=None
            if info["extension"]:
                requested=action.get("amount")
                e=info["extension"]
                if (action.get("field")!=e["field"] or type(requested) not in (float,int) or
                        not 0<requested<=e["max"] or not math.isfinite(requested) or
                        (e["field"]!="max_usd" and type(requested) is not int)):
                    raise CannotResume("confirmation")
                extension=(e["field"],requested)
            elif "amount" in action or "field" in action:
                raise CannotResume("confirmation")
            return (*self.read(cid,cp,scope,provider,effort,restore=True),extension)
