"""Protected local profiles and loopback OAuth callback for the plan prototype."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from threading import RLock, Event, Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ctypes
from ctypes import wintypes
import json
import os
import queue
import tempfile
import uuid
import webbrowser

from chatgpt_plan import Attempt, PlanError, PlanSession, PlanProtocol, new_host_id
from config_store import public_plan_label


class _Blob(ctypes.Structure):
    _fields_=[("size",wintypes.DWORD),("data",ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(raw, unseal=False):
    if os.name!="nt":raise PlanError("Protected local ChatGPT profile storage currently supports Windows only")
    if not isinstance(raw,bytes) or not raw or len(raw)>1_000_000:
        raise PlanError("Invalid protected profile size")
    crypt=ctypes.WinDLL("crypt32",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    blob_type=ctypes.POINTER(_Blob)
    crypt.CryptProtectData.argtypes=[blob_type,wintypes.LPCWSTR,blob_type,ctypes.c_void_p,
        ctypes.c_void_p,wintypes.DWORD,blob_type]
    crypt.CryptProtectData.restype=wintypes.BOOL
    crypt.CryptUnprotectData.argtypes=[blob_type,ctypes.POINTER(wintypes.LPWSTR),blob_type,ctypes.c_void_p,
        ctypes.c_void_p,wintypes.DWORD,blob_type]
    crypt.CryptUnprotectData.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    buf=(ctypes.c_ubyte*len(raw)).from_buffer_copy(raw)
    source=_Blob(len(raw),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)));target=_Blob()
    fn=crypt.CryptUnprotectData if unseal else crypt.CryptProtectData
    if not fn(ctypes.byref(source),None if unseal else "RyoLume ChatGPT Plan",None,None,None,1,ctypes.byref(target)):
        raise PlanError("Cannot access encrypted Windows profile storage")
    try:return ctypes.string_at(target.data,target.size)
    finally:kernel.LocalFree(ctypes.cast(target.data,ctypes.c_void_p))


class Vault:
    """One atomically updated DPAPI encrypted file for app-owned account mappings."""
    def __init__(self,path,seal=lambda b:_dpapi(b),unseal=lambda b:_dpapi(b,True)):
        self.path=Path(path)
        self.seal=seal;self.unseal=unseal;self.lock=RLock()

    def _read(self):
        if not self.path.exists():return {"host_id":new_host_id(),"profiles":{}}
        try:
            data=json.loads(self.unseal(self.path.read_bytes()))
            if not isinstance(data,dict) or not isinstance(data.get("profiles"),dict) or not isinstance(data.get("host_id"),str):
                raise ValueError()
            return data
        except Exception:raise PlanError("Protected ChatGPT profile cannot be read; existing data preserved") from None

    def _write(self,data):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        ciphertext=self.seal(json.dumps(data,separators=(",",":"),ensure_ascii=False).encode("utf8"))
        pending=None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent,prefix=".ryo-plan-",suffix=".pending",delete=False) as f:
                pending=Path(f.name);f.write(ciphertext);f.flush();os.fsync(f.fileno())
            os.replace(pending,self.path)
            pending=None
        finally:
            if pending is not None:pending.unlink(missing_ok=True)

    def host_id(self):
        with self.lock:
            data=self._read()
            if not self.path.exists():self._write(data)
            return data["host_id"]

    def registrations(self):
        with self.lock:
            return [{"id":pid,"label":public_plan_label(pid),"connected":bool(row.get("session"))}
                    for pid,row in self._read()["profiles"].items()]

    def get(self,pid):
        with self.lock:
            entry=self._read()["profiles"].get(pid)
            if not entry:raise PlanError("Unknown ChatGPT registration")
            return dict(client_id=entry["client_id"],subject=entry["subject"],
                        session=PlanSession(**entry["session"]) if entry.get("session") else None)

    def save(self,session,pid=None):
        with self.lock:
            data=self._read();profiles=data["profiles"]
            if pid is None:
                pid=next((k for k,r in profiles.items() if r["client_id"]==session.client_id and r["subject"]==session.subject),uuid.uuid4().hex)
            if pid in profiles and (profiles[pid]["client_id"],profiles[pid]["subject"])!=(session.client_id,session.subject):
                raise PlanError("Account registration mismatch")
            profiles[pid]=dict(client_id=session.client_id,subject=session.subject,email=session.email,session=asdict(session))
            self._write(data)
            return pid

    def clear_session(self,pid):
        with self.lock:
            data=self._read()
            if pid in data["profiles"]:
                data["profiles"][pid]["session"]=None
                self._write(data)


class LoginListener:
    """Only one loopback port; URLs and authorization codes never logged."""
    def __init__(self,host_id,client_id="dynamic_agent_client",subject=""):
        self.received=queue.Queue(maxsize=1)
        self.finished=Event()
        owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                if len(self.path)>12000:
                    self.send_error(400);return
                try:owner.attempt.accept(self.path)
                except PlanError as exc:
                    if str(exc)=="Authorization declined or failed" and not owner.finished.is_set():
                        try:owner.received.put_nowait(self.path)
                        except queue.Full:pass
                        owner.finished.set()
                    self.reply(400,"Authorization was not completed. Return to RyoLume.")
                    return
                if owner.finished.is_set():
                    self.reply(409,"Sign-in already handled. Return to RyoLume.")
                    return
                try:owner.received.put_nowait(self.path)
                except queue.Full:
                    self.reply(409,"Sign-in already handled.");return
                owner.finished.set()
                self.reply(200,"Authorization received. You may return to RyoLume.")
            def reply(self,status,text):
                body=("<!doctype html><meta charset=utf-8><title>RyoLume</title><p>"+text+"</p>").encode("utf8")
                self.send_response(status)
                self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Cache-Control","no-store")
                self.send_header("Referrer-Policy","no-referrer")
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.server.daemon_threads=True
        self.attempt=Attempt.create(host_id,self.server.server_port,client_id,subject)
        self.thread=Thread(target=self.server.serve_forever,kwargs={"poll_interval":.05},daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join(1)

    def __enter__(self):return self
    def __exit__(self,*args):self.close()

    def wait(self,timeout=180,cancelled=lambda:False):
        import time
        end=time.monotonic()+timeout
        while not cancelled() and time.monotonic()<end:
            try:return self.received.get(timeout=min(.2,max(0,end-time.monotonic())))
            except queue.Empty:pass
        raise PlanError("ChatGPT sign-in cancelled or timed out")


class PlanAccounts:
    """Explicit caller controls sign-in. No credentials returned to UI code."""
    def __init__(self,vault,client_factory,open_browser=webbrowser.open,clock=None):
        self.vault=vault;self.factory=client_factory;self.browser=open_browser
        self.clock=clock;self.lock=RLock();self._cancel_login=Event()

    def protocol(self,client):
        return PlanProtocol(client) if self.clock is None else PlanProtocol(client,self.clock)

    def login(self,pid=None,timeout=180):
        # Call only after the local user chooses Continue with ChatGPT.
        self._cancel_login.clear()
        old=self.vault.get(pid) if pid else None
        with LoginListener(self.vault.host_id(),old["client_id"] if old else "dynamic_agent_client",
                           old["subject"] if old else "") as listener:
            if not self.browser(listener.attempt.login_url()):raise PlanError("Could not open the system browser")
            callback=listener.wait(timeout,self._cancel_login.is_set)
            if self._cancel_login.is_set():raise PlanError("ChatGPT sign-in cancelled")
            with self.factory() as http:
                session=self.protocol(http).exchange(listener.attempt,callback)
            return self.vault.save(session,pid)

    def cancel_login(self):
        self._cancel_login.set()

    def session(self,pid):
        # Renewal and rotating refresh-token update are serialized per runtime.
        import time
        with self.lock:
            old=self.vault.get(pid)["session"]
            if old is None:raise PlanError("Sign in with ChatGPT first")
            if old.expires_at-(self.clock or time.time)()<90:
                with self.factory() as http:
                    new=self.protocol(http).refresh(old)
                self.vault.save(new,pid)
                return new
            return old

    def models(self,pid):
        session=self.session(pid)
        with self.factory() as http:return self.protocol(http).models(session)

    def logout(self,pid):
        with self.lock:
            row=self.vault.get(pid);confirmed=False
            try:
                if row["session"]:
                    with self.factory() as http:self.protocol(http).revoke(row["session"])
                confirmed=True
            finally:self.vault.clear_session(pid)
            return confirmed
