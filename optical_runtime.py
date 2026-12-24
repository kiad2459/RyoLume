"""Opt-in native optical renderer lifecycle. No capture data passes through Python.
The helper uses the Windows picker or the locally authorised Windows monitor interop; this module controls only its own host window
and preserves its prior display-affinity setting on exit.
"""
from __future__ import annotations
import atexit, ctypes, hashlib, json, os, subprocess, sys, threading, time
from ctypes import wintypes
from pathlib import Path
from optical_consent import valid_monitor_token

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
    """Only this process's own HWND. Retain and verify original protection."""
    def __init__(self,hwnd:int):
        self.hwnd=hwnd;self.old=None
    def _get(self):
        if sys.platform!="win32":return None
        u=ctypes.windll.user32
        u.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        pid=wintypes.DWORD();u.GetWindowThreadProcessId(self.hwnd,ctypes.byref(pid))
        if pid.value!=os.getpid():return None
        u.GetWindowDisplayAffinity.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowDisplayAffinity.restype=wintypes.BOOL
        old=wintypes.DWORD()
        return old.value if u.GetWindowDisplayAffinity(self.hwnd,ctypes.byref(old)) else None
    def _set(self,value):
        if self._get() is None:return False
        u=ctypes.windll.user32
        u.SetWindowDisplayAffinity.argtypes=[wintypes.HWND,wintypes.DWORD]
        u.SetWindowDisplayAffinity.restype=wintypes.BOOL
        return bool(u.SetWindowDisplayAffinity(self.hwnd,value)) and self._get()==value
    def exclude(self):
        if self.old is not None:return False
        old=self._get()
        if old is None:return False
        self.old=old
        return self._set(0x11)
    def can_demo(self):
        # A pre-existing protection is NOT an opt-in to disable it.
        return self.old==0 and self._get()==0x11
    def release_for_demo(self):
        return self.can_demo() and self.restore(keep=True)
    def resume_exclude(self):
        return self.old==0 and self._get()==self.old and self._set(0x11)
    def restore(self,keep=False):
        if self.old is None:return True
        current=self._get()
        # Do not overwrite an unrelated protection changed by someone else.
        ok=current==self.old or current==0x11 and self._set(self.old)
        if ok and not keep:self.old=None
        return bool(ok)

class OpticalSession:
    def __init__(self,exe:Path,hwnd:int,*,target=0,profile="auto",spawn=subprocess.Popen,affinity=None,before_exclude=None,diagnostics_path=None,mode="picker",monitor_token=None,on_authorized=None,on_failure=None):
        if type(target) is not int or target not in (0,30,60,120):raise ValueError("Invalid target")
        if profile not in ("auto","performance","quality"):raise ValueError("Invalid optical profile")
        if mode not in ("picker","remember","restore") or (mode=="restore" and not valid_monitor_token(monitor_token)) or (mode!="restore" and monitor_token is not None):raise ValueError("Invalid optical consent route")
        self.mode=mode;self._monitor_token=monitor_token;self._selection_token=None;self._authorised=False;self._on_authorized=on_authorized;self._on_failure=on_failure;self._consent_error=""
        self.exe=exe;self.hwnd=hwnd;self.target=target;self.profile=profile;self._diagnostics_path=Path(diagnostics_path) if diagnostics_path else None;self._spawn=spawn;self.affinity=affinity or DisplayAffinity(hwnd)
        self.before_exclude=before_exclude;self._lock=threading.RLock();self._process=None
        self._state="idle";self._detail="";self._stop=False;self._reader=None
        self._settings=None;self._adapter="";self._metrics="";self._phase="idle";self._demo_state="live";self._demo_ready=False;self._demo_timer=None
    def status(self):
        with self._lock:return {"state":self._state,"detail":self._detail,"adapter":self._adapter,"metrics":self._metrics,"phase":self._phase,"profile":self.profile,"mode":self.mode,"consent_error":self._consent_error,"demo_state":self._demo_state,"demo_available":self._demo_ready and self._state=="active" and (self._demo_state=="demo" or self._demo_state=="live" and bool(getattr(self.affinity,"can_demo",lambda:False)()))}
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
    def _failed(self,detail):
        self._cancel_demo_timer();self._demo_ready=False;self._demo_state="failed"
        self._state="failed";self._phase="failed";self._detail=str(detail)[:250]
        if self._on_failure is not None:
            try:self._on_failure()
            except Exception as exc:self._consent_error=str(exc)[:250]
    def _cancel_demo_timer(self):
        if self._demo_timer is not None:self._demo_timer.cancel();self._demo_timer=None
    def _watch_demo(self):
        self._cancel_demo_timer()
        self._demo_timer=threading.Timer(12,self._demo_timeout);self._demo_timer.daemon=True;self._demo_timer.start()
    def _demo_timeout(self):
        # No host release on timeout; if the helper does not stop, wait for
        # confirmed process exit before restoring the host affinity.
        with self._lock:
            if self._demo_state not in ("freezing","awaiting_host","resuming"):return
            self._failed("Recording demo transition timed out; stopped without starting capture.")
            p=self._process
            try:self._send({"cmd":"stop"})
            except (OSError,ValueError):pass
        if p:
            try:p.wait(timeout=4)
            except (OSError,subprocess.TimeoutExpired):
                try:p.terminate();p.wait(timeout=3)
                except (OSError,subprocess.TimeoutExpired):pass
    def _demo_error(self,detail):
        self._failed(detail)
        try:self._send({"cmd":"stop"})
        except (OSError,ValueError):pass
    def demo(self,enabled):
        if type(enabled) is not bool:return {"error":"Invalid recording demo request."}
        with self._lock:
            if self._state!="active":return {"error":"Enable live desktop glass and wait for its first frame."}
            try:
                if enabled:
                    if self._demo_state!="live" or not self._demo_ready or not getattr(self.affinity,"can_demo",lambda:False)():
                        return {"error":"Recording demo requires a verified rendered frame and an originally recordable window."}
                    self._demo_state="freezing";self._phase="demo_freezing"
                    self._watch_demo();self._send({"cmd":"demo_freeze"})
                else:
                    if self._demo_state!="demo":return {"error":"Recording demo is not active."}
                    # Resume is impossible until the host has re-excluded its
                    # own verified window. Native then checks exclusion/identity.
                    if not self.affinity.resume_exclude():
                        self._demo_error("Could not restore host capture exclusion. Live capture was not restarted.")
                        return {"error":self._detail}
                    self._demo_state="resuming";self._phase="demo_resuming"
                    self._watch_demo();self._send({"cmd":"demo_resume"})
                return self.status()
            except (OSError,ValueError) as exc:
                self._demo_error("Recording demo could not switch safely: "+str(exc))
                return {"error":self._detail}
    def start(self):
        with self._lock:
            if self._process is not None:raise RuntimeError("Optical experiment already running")
            self._stop=False;self._state="selecting";self._phase="selecting";self._detail="";self._demo_state="live";self._demo_ready=False
            argv=[str(self.exe),"--host",str(self.hwnd),str(os.getpid()),str(self.target),self.profile]
            if self.mode!="picker":argv.append(self.mode)
            if self.mode=="restore":argv.append(self._monitor_token)
            try:self._process=self._spawn(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf8",errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),cwd=str(self.exe.parent))
            except Exception as exc:self._failed(exc);raise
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
                    if name in ("selected","active","paused","resumed","quality","error","stopped","adapter","metrics","demo_frozen","demo_active","demo_resumed","demo_unavailable"):self._record(name,detail)
                    if name=="adapter":self._adapter=detail;continue
                    if name=="metrics":self._metrics=detail;continue
                    if name=="selected":
                        if self._state!="selecting":continue
                        token=event.get("monitorToken")
                        if self.mode!="picker" and (not valid_monitor_token(token) or self.mode=="restore" and token!=self._monitor_token):
                            self._failed("The native helper did not verify the previously authorised display.");self._send({"cmd":"stop"});continue
                        self._selection_token=token if self.mode!="picker" else None
                        if self.before_exclude:self.before_exclude()
                        if not self.affinity.exclude():
                            self._failed("Windows could not temporarily exclude this application. Optical mode stopped.");self._send({"cmd":"stop"});continue
                        self._state="starting";self._phase="starting";self._send({"cmd":"go"})
                        if self._settings:self._send(self._settings)
                    elif name=="active":
                        if self._state=="starting":self._state="active";self._phase="rendering";self._detail=detail
                    elif name=="authorized":
                        # A native confirmation plus actual StartCapture success,
                        # not an arbitrary browser/config flag or mere picker selection.
                        token=event.get("monitorToken")
                        if self.mode=="remember" and self._state=="active" and not self._authorised and valid_monitor_token(token) and token==self._selection_token and self._on_authorized:
                            self._authorised=True
                            try:self._on_authorized(token)
                            except Exception as exc:self._consent_error="Could not save monitor consent: "+str(exc)[:190]
                    elif name=="demo_ready" and self._state=="active":self._demo_ready=True
                    elif name=="demo_unavailable" and self._state=="active":
                        self._demo_ready=False
                        if self._demo_state=="freezing":
                            self._cancel_demo_timer();self._demo_state="live";self._phase="rendering";self._detail=detail
                    elif name=="demo_frozen" and self._state=="active":
                        # Native acknowledges capture session AND frame pool
                        # disposed, callback gated, own backing release verified.
                        # Only now may the host release its original affinity.
                        if self._demo_state!="freezing" or not all(event.get(k) is True for k in ("captureStopped","poolDisposed","frameFrozen","previewRestored")) or not self.affinity.release_for_demo():
                            self._demo_error("Recording preview could not safely release host exclusion.")
                            continue
                        self._demo_state="awaiting_host";self._send({"cmd":"demo_visible"})
                    elif name=="demo_active" and self._state=="active":
                        if self._demo_state!="awaiting_host" or event.get("captureStopped") is not True or event.get("windowsRestored") is not True:
                            self._demo_error("Unexpected recording demo acknowledgement.")
                            continue
                        self._cancel_demo_timer();self._demo_state="demo";self._phase="demo";self._detail=detail
                    elif name=="demo_resumed" and self._state=="active":
                        if self._demo_state!="resuming" or not all(event.get(k) is True for k in ("hostExcluded","previewExcluded","sameDisplay","poolReady")):
                            self._demo_error("Unexpected live capture restart acknowledgement.")
                            continue
                        self._cancel_demo_timer();self._demo_state="live";self._phase="rendering";self._detail=detail
                    elif name in ("paused","resumed","quality") and self._state=="active" and self._demo_state=="live":
                        self._detail=detail
                        if name!="quality":self._phase="paused" if name=="paused" else "rendering"
                    elif name=="error":self._failed(detail)
                    elif name=="stopped" and self._state!="failed":self._cancel_demo_timer();self._state="idle";self._phase="idle";self._detail=detail;self._demo_state="live";self._demo_ready=False
            code=p.wait(timeout=3)
            with self._lock:
                if not self._stop and self._state not in ("failed","idle"):
                    self._failed(f"Native helper exited ({code}) before reaching a confirmed stop.");self._record("unexpected_exit",self._detail)
        except Exception as exc:
            with self._lock:self._failed(exc);self._record("reader_error",self._detail)
        finally:
            try:
                if p.poll() is None:p.terminate();p.wait(timeout=3)
            except (OSError,subprocess.TimeoutExpired):pass
            with self._lock:
                self._cancel_demo_timer()
                if p.poll() is not None:
                    if self.affinity.restore() is False:self._failed("Could not restore original window protection.")
                    if self._state not in ("failed","idle"):self._state="idle"
                    self._process=None
                else:
                    self._failed("Native helper did not exit; host protection was deliberately retained.")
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
            self._cancel_demo_timer();self._demo_ready=False
            if not p:
                if self.affinity.restore() is False:self._failed("Could not restore original window protection.")
                return self.status()
            self._stop=True
            try:self._send({"cmd":"stop"})
            except (OSError,ValueError):pass
        try:p.wait(timeout=4)
        except (OSError,subprocess.TimeoutExpired):
            try:p.terminate();p.wait(timeout=3)
            except (OSError,subprocess.TimeoutExpired):pass
        with self._lock:
            # Never release host exclusion while the helper may still capture.
            if p.poll() is None:
                self._failed("Native helper did not exit; host protection was deliberately retained.")
            elif self.affinity.restore() is False:
                self._failed("Could not restore original window protection.");self._process=None
            else:
                self._state="idle";self._phase="idle";self._detail="Stopped";self._demo_state="live";self._process=None;self._record("user_stop","Stopped")
        return self.status()
