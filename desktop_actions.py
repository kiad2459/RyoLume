"""Bounded, explicit Windows desktop operations; no screenshot or window text.

Only visible top-level application exe basenames are returned. No window titles,
PIDs, command lines, file paths, clipboard or UI contents leave this module.
"""
from __future__ import annotations
from collections import Counter
import ctypes
from ctypes import wintypes as W
from pathlib import PureWindowsPath
import re
import sys

_APP=re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,79}\.exe", re.I)


def _apis():
    if sys.platform!="win32":raise OSError("Desktop inspection is supported on Windows only.")
    u=ctypes.WinDLL("user32",use_last_error=True)
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    d=ctypes.WinDLL("dwmapi",use_last_error=True)
    callback=ctypes.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    u.EnumWindows.argtypes=[callback,W.LPARAM];u.EnumWindows.restype=W.BOOL
    u.IsWindowVisible.argtypes=[W.HWND];u.IsWindowVisible.restype=W.BOOL
    u.GetWindowTextLengthW.argtypes=[W.HWND];u.GetWindowTextLengthW.restype=ctypes.c_int
    u.GetWindowThreadProcessId.argtypes=[W.HWND,ctypes.POINTER(W.DWORD)];u.GetWindowThreadProcessId.restype=W.DWORD
    u.GetForegroundWindow.argtypes=[];u.GetForegroundWindow.restype=W.HWND
    u.IsWindow.argtypes=[W.HWND];u.IsWindow.restype=W.BOOL
    u.IsIconic.argtypes=[W.HWND];u.IsIconic.restype=W.BOOL
    u.ShowWindow.argtypes=[W.HWND,ctypes.c_int];u.ShowWindow.restype=W.BOOL
    u.SetForegroundWindow.argtypes=[W.HWND];u.SetForegroundWindow.restype=W.BOOL
    k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
    k.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,ctypes.POINTER(W.DWORD)];k.QueryFullProcessImageNameW.restype=W.BOOL
    k.CloseHandle.argtypes=[W.HANDLE];k.CloseHandle.restype=W.BOOL
    d.DwmGetWindowAttribute.argtypes=[W.HWND,W.DWORD,ctypes.c_void_p,W.DWORD];d.DwmGetWindowAttribute.restype=ctypes.c_long
    return u,k,d,callback


def _image_name(k,pid):
    handle=k.OpenProcess(0x1000,False,pid) # PROCESS_QUERY_LIMITED_INFORMATION only
    if not handle:return None
    try:
        buffer=ctypes.create_unicode_buffer(32768);size=W.DWORD(len(buffer))
        if not k.QueryFullProcessImageNameW(handle,0,buffer,ctypes.byref(size)):return None
        name=PureWindowsPath(buffer.value).name
        return name if _APP.fullmatch(name) else None
    finally:k.CloseHandle(handle)


def _visible_windows(*,only_pid=None,limit=256):
    """Internal handles for revalidation; never serialized to user or model."""
    u,k,d,callback=_apis();rows=[];resolved={};examined=0
    @callback
    def visit(hwnd,unused):
        nonlocal examined
        examined+=1
        if examined>4096 or len(rows)>=limit:return False
        if not u.IsWindowVisible(hwnd) or u.GetWindowTextLengthW(hwnd)<=0:return True
        cloaked=W.DWORD()
        if d.DwmGetWindowAttribute(hwnd,14,ctypes.byref(cloaked),ctypes.sizeof(cloaked))==0 and cloaked.value:return True
        pid=W.DWORD();u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        if not pid.value or only_pid is not None and pid.value!=only_pid:return True
        if pid.value not in resolved:resolved[pid.value]=_image_name(k,pid.value)
        name=resolved[pid.value]
        if name:rows.append((int(hwnd),pid.value,name))
        return True
    u.EnumWindows(visit,0)
    return rows


def list_open_applications():
    rows=_visible_windows();names=Counter(name.casefold() for _,_,name in rows)
    text=["Windows visible applications (executable names only; no window titles):"]
    if not names:text.append("No readable top-level application windows were found.")
    else:text.extend(f"{name}: {count} visible window(s)" for name,count in sorted(names.items()))
    if len(rows)>=256:text.append("Results truncated at 256 windows.")
    return "\n".join(text)


def foreground_application():
    u,k,_,_=_apis();hwnd=u.GetForegroundWindow()
    if not hwnd:return "No foreground window reported by Windows."
    pid=W.DWORD();u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid));name=_image_name(k,pid.value)
    return "Foreground application: "+name if name else "Foreground application name is not accessible; nothing was disclosed."


def focus_application(name):
    """Focus one exact, explicitly requested executable; no launch/typing/close."""
    if not isinstance(name,str) or not _APP.fullmatch(name):raise ValueError("Use an executable basename such as notepad.exe; no paths or arguments.")
    matches=[row for row in _visible_windows() if row[2].casefold()==name.casefold()]
    if len(matches)!=1:raise ValueError("The application has no single unambiguous visible window. No desktop action was taken.")
    hwnd,expected_pid,_=matches[0];u,k,_,_=_apis();pid=W.DWORD()
    if not u.IsWindow(hwnd):raise ValueError("Window disappeared; no action taken.")
    u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
    if pid.value!=expected_pid or (_image_name(k,pid.value) or "").casefold()!=name.casefold():raise ValueError("Window ownership changed; no action taken.")
    if u.IsIconic(hwnd):u.ShowWindow(hwnd,9) # restore, only named target
    u.SetForegroundWindow(hwnd)
    if u.GetForegroundWindow()!=hwnd:raise OSError("Windows did not allow foreground activation; focus was not verified.")
    return "Verified foreground application: "+name
