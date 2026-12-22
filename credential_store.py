"""Plume credential boundary: Windows Credential Manager or process-only memory.

Only the opaque provider id is persisted in settings. API keys are never accepted
from or returned by settings export methods in this module.
"""
from __future__ import annotations

import ctypes
import os
import re
import threading

ERROR_NOT_FOUND=1168
CRED_TYPE_GENERIC=1
CRED_PERSIST_LOCAL_MACHINE=2
_ID_RE=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

class CredentialError(RuntimeError):
    pass

class InMemoryCredentialStore:
    """Explicit non-persistent backend used by tests and non-Windows previews."""
    name="process-memory"
    available=True
    def __init__(self):
        self._data={};self._lock=threading.RLock()
    def get(self,target):
        with self._lock:return self._data.get(target)
    def set(self,target,secret):
        with self._lock:self._data[target]=str(secret)
    def delete(self,target):
        with self._lock:self._data.pop(target,None)

class WindowsCredentialStore:
    """Generic Windows Credential Manager entries under a Plume-only prefix."""
    name="Windows Credential Manager"
    available=(os.name=="nt")
    def __init__(self,prefix="Plume/api/"):
        self.prefix=prefix
        self._api=None
        if not self.available:
            raise CredentialError("Windows 凭据管理器仅可在 Windows 上使用")

    def _load_api(self):
        if self._api is not None:return self._api
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_=[("dwLowDateTime",wintypes.DWORD),("dwHighDateTime",wintypes.DWORD)]
        class CREDENTIALW(ctypes.Structure):
            _fields_=[
                ("Flags",wintypes.DWORD),("Type",wintypes.DWORD),
                ("TargetName",wintypes.LPWSTR),("Comment",wintypes.LPWSTR),
                ("LastWritten",FILETIME),("CredentialBlobSize",wintypes.DWORD),
                ("CredentialBlob",ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist",wintypes.DWORD),("AttributeCount",wintypes.DWORD),
                ("Attributes",ctypes.c_void_p),("TargetAlias",wintypes.LPWSTR),
                ("UserName",wintypes.LPWSTR),
            ]
        api=ctypes.WinDLL("advapi32",use_last_error=True)
        api.CredWriteW.argtypes=[ctypes.POINTER(CREDENTIALW),wintypes.DWORD]
        api.CredWriteW.restype=wintypes.BOOL
        api.CredReadW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
        api.CredReadW.restype=wintypes.BOOL
        api.CredDeleteW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD]
        api.CredDeleteW.restype=wintypes.BOOL
        api.CredFree.argtypes=[ctypes.c_void_p]
        api.CredFree.restype=None
        self._api=(api,CREDENTIALW)
        return self._api

    def _target(self,target):
        if not isinstance(target,str) or not target or len(target)>400:
            raise CredentialError("无效的凭据目标")
        return target if target.startswith(self.prefix) else self.prefix+target

    def set(self,target,secret):
        secret=str(secret)
        if not secret:raise CredentialError("API Key 不能为空")
        raw=secret.encode("utf-8")
        if len(raw)>2400:raise CredentialError("API Key 超过 Windows 凭据大小限制")
        api,CREDENTIALW=self._load_api()
        buf=(ctypes.c_ubyte*len(raw)).from_buffer_copy(raw)
        cred=CREDENTIALW()
        cred.Type=CRED_TYPE_GENERIC
        cred.TargetName=self._target(target)
        cred.Comment="Plume provider credential"
        cred.CredentialBlobSize=len(raw)
        cred.CredentialBlob=ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist=CRED_PERSIST_LOCAL_MACHINE
        cred.UserName="Plume"
        if not api.CredWriteW(ctypes.byref(cred),0):
            err=ctypes.get_last_error();raise CredentialError("无法写入 Windows 凭据管理器："+str(ctypes.WinError(err)))

    def get(self,target):
        api,CREDENTIALW=self._load_api()
        ptr=ctypes.POINTER(CREDENTIALW)()
        if not api.CredReadW(self._target(target),CRED_TYPE_GENERIC,0,ctypes.byref(ptr)):
            err=ctypes.get_last_error()
            if err==ERROR_NOT_FOUND:return None
            raise CredentialError("无法读取 Windows 凭据管理器："+str(ctypes.WinError(err)))
        try:
            cred=ptr.contents
            raw=ctypes.string_at(cred.CredentialBlob,cred.CredentialBlobSize) if cred.CredentialBlobSize else b""
            return raw.decode("utf-8")
        finally:api.CredFree(ptr)

    def delete(self,target):
        api,_=self._load_api()
        if not api.CredDeleteW(self._target(target),CRED_TYPE_GENERIC,0):
            err=ctypes.get_last_error()
            if err==ERROR_NOT_FOUND:return
            raise CredentialError("无法删除 Windows 凭据管理器条目："+str(ctypes.WinError(err)))

class CredentialManager:
    def __init__(self,backend=None):
        if backend is None:
            backend=WindowsCredentialStore() if os.name=="nt" else InMemoryCredentialStore()
        self.backend=backend;self._session={};self._lock=threading.RLock()
    @property
    def backend_name(self):return getattr(self.backend,"name",type(self.backend).__name__)
    def _pid(self,provider_id):
        if not isinstance(provider_id,str) or not _ID_RE.fullmatch(provider_id):raise CredentialError("无效的供应商标识")
        return provider_id
    def _target(self,provider_id):return self._pid(provider_id)
    def has_secret(self,provider_id,mode):
        pid=self._pid(provider_id)
        if mode=="none":return False
        if mode=="session":return bool(self._session.get(pid))
        return bool(self.backend.get(self._target(pid)))
    def get(self,provider_id,mode):
        pid=self._pid(provider_id)
        if mode=="none":return ""
        if mode=="session":return self._session.get(pid,"")
        if mode=="windows":return self.backend.get(self._target(pid)) or ""
        raise CredentialError("未知密钥保存方式")
    def put(self,provider_id,mode,secret):
        pid=self._pid(provider_id);secret=str(secret or "").strip()
        if not secret:raise CredentialError("API Key 不能为空")
        with self._lock:
            if mode=="windows":
                self.backend.set(self._target(pid),secret);self._session.pop(pid,None)
            elif mode=="session":
                # Do not leave a previously persisted key behind after opting into session-only mode.
                if self.backend.get(self._target(pid)) is not None:self.backend.delete(self._target(pid))
                self._session[pid]=secret
            elif mode=="none":raise CredentialError("此供应商设置为不使用 API Key")
            else:raise CredentialError("未知密钥保存方式")
    def delete(self,provider_id):
        pid=self._pid(provider_id)
        with self._lock:
            self._session.pop(pid,None)
            self.backend.delete(self._target(pid))
    def status(self,provider_id,mode):
        try:return {"stored":self.has_secret(provider_id,mode),"mode":mode}
        except Exception as exc:return {"stored":False,"mode":mode,"error":str(exc)}
