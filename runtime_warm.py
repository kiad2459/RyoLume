"""Opt-in, local-only warming of imports used by the tool execution path.

No model instance, credential, network call, user file, or tool is touched.
The work is idempotent, daemonized and only runs after explicit user opt-in.
"""
from __future__ import annotations

import importlib
import threading
import time

MODULES=("langchain_openai","langchain.agents","langgraph.errors","langsmith")

class RuntimeWarmup:
    def __init__(self,load=importlib.import_module,clock=time.monotonic):
        self.load=load;self.clock=clock;self.lock=threading.Lock()
        self.state="idle";self.started=None;self.elapsed_ms=None;self.thread=None
    def snapshot(self):
        with self.lock:
            elapsed=(round((self.clock()-self.started)*1000) if self.state=="preparing" and self.started is not None else self.elapsed_ms)
            return {"state":self.state,"elapsed_ms":elapsed,"local_only":True}
    def start(self):
        with self.lock:
            if self.state in ("preparing","ready"):return False
            self.state="preparing";self.started=self.clock();self.elapsed_ms=None
            self.thread=threading.Thread(target=self._run,name="ryolume-tool-import-warmup",daemon=True)
            try:self.thread.start()
            except RuntimeError:
                self.state="failed";return False
        return True
    def _run(self):
        try:
            # Lower the priority of just this Windows worker, not the GUI,
            # application or user's machine. Best effort; no privilege needed.
            import sys
            if sys.platform=="win32":
                try:
                    import ctypes
                    from ctypes import wintypes as w
                    k=ctypes.WinDLL("kernel32",use_last_error=True)
                    k.GetCurrentThread.restype=w.HANDLE
                    k.SetThreadPriority.argtypes=[w.HANDLE,ctypes.c_int]
                    k.SetThreadPriority(k.GetCurrentThread(),-1)
                except Exception:pass
            for name in MODULES:self.load(name)
            state="ready"
        except Exception:
            # A warmup failure never prevents normal execution; it is retried
            # on demand. Do not leak import exception paths or account values.
            state="failed"
        with self.lock:
            self.elapsed_ms=round((self.clock()-self.started)*1000)
            self.state=state
