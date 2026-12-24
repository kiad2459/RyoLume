"""Per-profile Windows-protected consent. No capture data or device path is stored."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import tempfile
import threading

_TOKEN = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)


def valid_monitor_token(value):
    return isinstance(value, str) and _TOKEN.fullmatch(value) is not None


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _protect(raw, decrypt=False):
    """DPAPI bound to this Windows user and purpose; no interactive prompts."""
    if os.name != "nt" or not isinstance(raw, bytes) or not 0 < len(raw) <= 4096:
        raise ValueError("Invalid local optical consent storage.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pt = ctypes.POINTER(_Blob)
    crypt.CryptProtectData.argtypes = [pt, wintypes.LPCWSTR, pt, ctypes.c_void_p,
                                      ctypes.c_void_p, wintypes.DWORD, pt]
    crypt.CryptProtectData.restype = wintypes.BOOL
    crypt.CryptUnprotectData.argtypes = [pt, ctypes.POINTER(wintypes.LPWSTR), pt,
                                        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, pt]
    crypt.CryptUnprotectData.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    purpose = b"LumeGlide:optical-consent:v1"
    entropy = (ctypes.c_ubyte * len(purpose)).from_buffer_copy(purpose)
    src = _Blob(len(raw), buf)
    extra = _Blob(len(purpose), entropy)
    dst = _Blob()
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not fn(ctypes.byref(src), None if decrypt else "LumeGlide Optical Consent",
              ctypes.byref(extra), None, None, 1, ctypes.byref(dst)):
        raise ValueError("Cannot access protected optical consent.")
    try:
        if not 0 < dst.size <= 4096:
            raise ValueError("Invalid local optical consent storage.")
        return ctypes.string_at(dst.data, dst.size)
    finally:
        kernel.LocalFree(ctypes.cast(dst.data, ctypes.c_void_p))


class OpticalConsentStore:
    """Dedicated local file, outside normal config/theme import and exports.

    A record can be created only by the native helper's explicit authorisation
    event after StartCapture returns; automatic restoration is separately opt-in.
    The token is a hash of a monitor interface identity and full-screen geometry.
    """

    def __init__(self, path, *, seal=lambda b: _protect(b),
                 unseal=lambda b: _protect(b, True)):
        self.path = Path(path)
        self._seal, self._unseal = seal, unseal
        self._lock = threading.RLock()
        self._blocked = False

    def _read(self):
        if self._blocked:
            return None
        if not self.path.exists() and not self.path.is_symlink():
            return None
        try:
            if self.path.is_symlink() or not self.path.is_file() or self.path.stat().st_size > 4096:
                raise ValueError()
            data = json.loads(self._unseal(self.path.read_bytes()))
            if not isinstance(data, dict) or set(data) != {"schema", "monitor", "auto"}:
                raise ValueError()
            if type(data["schema"]) is not int or data["schema"] != 1:
                raise ValueError()
            if not valid_monitor_token(data["monitor"]) or type(data["auto"]) is not bool:
                raise ValueError()
            return data
        except Exception:
            # A missing, damaged, copied, or unsupported record never grants access.
            return None

    def read(self):
        with self._lock:
            grant = self._read()
            return dict(grant) if grant else None

    def status(self):
        grant = self.read()
        return {"remembered": bool(grant), "auto_restore": bool(grant and grant["auto"])}

    def _persist(self, record):
        if self.path.is_symlink():
            raise ValueError("Unsafe optical consent path.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record,separators=(",", ":")).encode("utf8")
        encrypted = self._seal(data)
        if not isinstance(encrypted, bytes) or not 0 < len(encrypted) <= 4096:
            raise ValueError("Invalid protected optical consent.")
        pending = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=".optical-",
                                             suffix=".pending", delete=False) as f:
                pending = Path(f.name)
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            os.replace(pending, self.path)
            pending = None
            self._blocked = False
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)

    def _write(self, token, auto):
        if not valid_monitor_token(token) or type(auto) is not bool:
            raise ValueError("Invalid optical consent.")
        self._persist({"schema":1,"monitor":token,"auto":auto})

    def remember(self, token):
        """New explicit authorisation never enables automatic startup by itself."""
        with self._lock:
            self._write(token, False)
            return self.status()

    def set_auto(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Invalid automatic restoration preference.")
        with self._lock:
            current = self._read()
            if current is None:
                if enabled:
                    raise ValueError("Authorise one monitor first.")
                return self.status()
            if current["auto"]!=enabled:self._write(current["monitor"], enabled)
            return self.status()

    def forget(self):
        with self._lock:
            # Stop using this record in this process even if filesystem deletion fails.
            self._blocked = True
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                # In case unlink is denied but atomic replacement is allowed,
                # a protected non-grant tombstone also revokes across restarts.
                try:self._persist({"schema":1,"revoked":True});self._blocked=True
                except Exception:
                    raise ValueError("Could not remove the saved permission; automatic restoration is blocked for this session. Check local storage before restarting.") from None
            return self.status()
