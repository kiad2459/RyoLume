"""Opt-in native optical renderer lifecycle. No capture data passes through Python.
The helper uses the Windows picker; this module controls only its own host window
and preserves its prior display-affinity setting on exit.
"""
from __future__ import annotations
import atexit, ctypes, hashlib, json, os, subprocess, sys, threading, time
from ctypes import wintypes
from pathlib import Path

def verified_helper(root:Path)->Path|None:
    # A development launcher can supply a private, hash-manifested local build.
    folder=os.environ.get("RYOLUME_NATIVE_GLASS_DIR")
    try:
        if folder:
            base=Path(folder).resolve()
            expected=os.environ.get("RYOLUME_NATIVE_GLASS_MANIFEST_SHA256","")
        else:
            # Installed application ships the self-contained renderer and a
            # manifest pinned by the release package. Never search PATH.
            root=Path(root).resolve()
            base=root/"native"/"glass-runtime"
            pin=root/"native"/"glass-runtime.sha256"
            if base.is_symlink() or pin.is_symlink() or not pin.is_file():return None
            if base.resolve().parent!=(root/"native").resolve():return None
            expected=pin.read_text("ascii").strip()
        manifest=base/"RYOLUME-GLASS-MANIFEST.json"
        raw=manifest.read_bytes()
        if len(expected)!=64 or hashlib.sha256(raw).hexdigest()!=expected:return None
        rows=json.loads(raw)
        if not isinstance(rows,dict) or not rows:return None
        if {p.name for p in base.iterdir()}!=set(rows)|{manifest.name}:return None
        for name,digest in rows.items():
            if Path(name).name!=name or not isinstance(digest,str) or len(digest)!=64:return None
            p=base/name
            if not p.is_file() or p.is_symlink():return None
            with p.open("rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=digest:return None
        exe=base/"RyoLumeNativeGlass.exe"
        return exe if exe.name in rows else None
    except (OSError,ValueError,TypeError):return None

class DisplayAffinity:
    def __init__(self,hwnd:int):
        self.hwnd=hwnd;self.old=None
    def exclude(self):
        if sys.platform!="win32":return False
        u=ctypes.windll.user32
        u.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        pid=wintypes.DWORD();u.GetWindowThreadProcessId(self.hwnd,ctypes.byref(pid))
        if pid.value!=os.getpid():return False
        u.GetWindowDisplayAffinity.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        u.SetWindowDisplayAffinity.argtypes=[wintypes.HWND,wintypes.DWORD]
        old=wintypes.DWORD()
        if not u.GetWindowDisplayAffinity(self.hwnd,ctypes.byref(old)):return False
        if not u.SetWindowDisplayAffinity(self.hwnd,0x11):return False
        self.old=old.value;return True
    def restore(self):
        if self.old is not None:
            try:ctypes.windll.user32.SetWindowDisplayAffinity(self.hwnd,self.old)
            finally:self.old=None

class OpticalSession:
    def __init__(self,exe:Path,hwnd:int,*,target=0,profile="auto",spawn=subprocess.Popen,affinity=None,before_exclude=None,diagnostics_path=None):
        if type(target) is not int or target not in (0,30,60,120):raise ValueError("Invalid target")
        if profile not in ("auto","performance","quality"):raise ValueError("Invalid optical profile")
        self.exe=exe;self.hwnd=hwnd;self.target=target;self.profile=profile;self._diagnostics_path=Path(diagnostics_path) if diagnostics_path else None;self._spawn=spawn;self.affinity=affinity or DisplayAffinity(hwnd)
        self.before_exclude=before_exclude;self._lock=threading.RLock();self._process=None
        self._state="idle";self._detail="";self._stop=False;self._reader=None
        self._settings=None;self._adapter="";self._metrics="";self._phase="idle"
    def status(self):
        with self._lock:return {"state":self._state,"detail":self._detail,"adapter":self._adapter,"metrics":self._metrics,"phase":self._phase,"profile":self.profile}
    def _record(self,event,detail):
        path=self._diagnostics_path
        if not path or event=="metrics":return
        try:
            if path.is_symlink():return
            line=json.dumps({"time":round(time.time(),3),"event":event,"detail":str(detail)[:250]},ensure_ascii=False)+"\n"
            if path.exists() and path.stat().st_size>120*1024:
                rows=path.read_text("utf8",errors="replace").splitlines()[-200:]
                path.write_text("\n".join(rows)+"\n",encoding="utf8")
            with path.open("a",encoding="utf8") as f:f.write(line)
        except OSError:pass
    def start(self):
        with self._lock:
            if self._process is not None:raise RuntimeError("Optical experiment already running")
            self._stop=False;self._state="selecting";self._phase="selecting";self._detail=""
            try:self._process=self._spawn([str(self.exe),"--host",str(self.hwnd),str(os.getpid()),str(self.target),self.profile],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf8",errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),cwd=str(self.exe.parent))
            except Exception:self._state="failed";self._phase="failed";raise
            self._reader=threading.Thread(target=self._read_events,daemon=True);self._reader.start()
        return self.status()
    def _send(self,message):
        p=self._process
        if p and p.stdin:
            p.stdin.write(json.dumps(message,separators=(",",":"))+"\n");p.stdin.flush()
    def _read_events(self):
        p=self._process
        try:
            for raw in p.stdout:
                try:event=json.loads(raw)
                except (ValueError,TypeError):continue
                if not isinstance(event,dict):continue
                name=event.get("eventName");detail=str(event.get("detail") or "")[:250]
                with self._lock:
                    if self._stop:continue
                    if name in ("selected","active","paused","resumed","quality","error","stopped","adapter","metrics"):self._record(name,detail)
                    if name=="adapter":self._adapter=detail;continue
                    if name=="metrics":self._metrics=detail;continue
                    if name=="selected":
                        if self._state!="selecting":continue
                        if self.before_exclude:self.before_exclude()
                        if not self.affinity.exclude():
                            self._state="failed";self._phase="failed";self._detail="Windows could not temporarily exclude this application. Optical mode stopped.";self._send({"cmd":"stop"});continue
                        self._state="starting";self._phase="starting";self._send({"cmd":"go"})
                        if self._settings:self._send(self._settings)
                    elif name=="active":
                        if self._state=="starting":self._state="active";self._phase="rendering";self._detail=detail
                    elif name in ("paused","resumed","quality") and self._state=="active":
                        self._detail=detail
                        if name!="quality":self._phase="paused" if name=="paused" else "rendering"
                    elif name=="error":self._state="failed";self._phase="failed";self._detail=detail
                    elif name=="stopped" and self._state!="failed":self._state="idle";self._phase="idle";self._detail=detail
            code=p.wait(timeout=3)
            with self._lock:
                if not self._stop and self._state not in ("failed","idle"):
                    self._state="failed";self._detail=f"Native helper exited ({code}) before reaching a confirmed stop.";self._phase="failed";self._record("unexpected_exit",self._detail)
        except Exception as exc:
            with self._lock:self._state="failed";self._phase="failed";self._detail=str(exc)[:250];self._record("reader_error",self._detail)
        finally:
            try:
                if p.poll() is None:p.terminate();p.wait(timeout=3)
            except (OSError,subprocess.TimeoutExpired):pass
            with self._lock:
                self.affinity.restore()
                if self._state not in ("failed","idle"):self._state="idle"
                self._process=None
    def settings(self,strength,blur,background,surfaces=None,aspect=1):
        if type(strength) not in (int,float) or not 0<=strength<=1 or type(blur) not in (int,float) or not 0<=blur<=1 or type(background) is not bool:raise ValueError("Invalid optics settings")
        if surfaces is None:surfaces=[]
        if not isinstance(surfaces,list) or len(surfaces)>8 or type(aspect) not in (int,float) or not .25<=aspect<=8:raise ValueError("Invalid lens geometry")
        for row in surfaces:
            if not isinstance(row,list) or len(row)!=4 or any(type(x) not in (int,float) or not 0<=x<=1 for x in row):raise ValueError("Invalid lens rectangle")
            x,y,w,h=row
            if not 0<w<=.5 or not 0<h<=.5 or x-w<-.001 or y-h<-.001 or x+w>1.001 or y+h>1.001:raise ValueError("Invalid lens bounds")
        with self._lock:
            self._settings={"cmd":"settings","strength":strength,"blur":blur,"background":background,"surfaces":surfaces,"aspect":aspect}
            if self._state in ("active","starting"):
                try:self._send(self._settings)
                except (OSError,ValueError):pass
    def stop(self):
        with self._lock:
            p=self._process
            if not p:self.affinity.restore();return self.status()
            self._stop=True
            try:self._send({"cmd":"stop"})
            except (OSError,ValueError):pass
        try:p.wait(timeout=4)
        except subprocess.TimeoutExpired:p.terminate();p.wait(timeout=3)
        finally:
            with self._lock:self.affinity.restore();self._state="idle";self._phase="idle";self._detail="Stopped";self._process=None;self._record("user_stop","Stopped")
        return self.status()
