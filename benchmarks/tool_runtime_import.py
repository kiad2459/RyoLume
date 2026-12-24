"""Offline measurement of first tool-engine imports; no provider call or telemetry."""
import argparse
import ctypes
import importlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

STAGES=("agent_engine","langchain_openai","langchain.agents","langgraph.errors","langsmith")

def rss_bytes():
    if sys.platform=="win32":
        from ctypes import wintypes as w
        class Counters(ctypes.Structure):
            _fields_=[("cb",w.DWORD),("PageFaultCount",w.DWORD)]+[(n,ctypes.c_size_t) for n in
             ("PeakWorkingSetSize","WorkingSetSize","QuotaPeakPagedPoolUsage","QuotaPagedPoolUsage",
              "QuotaPeakNonPagedPoolUsage","QuotaNonPagedPoolUsage","PagefileUsage","PeakPagefileUsage")]
        k=ctypes.WinDLL("kernel32");k.GetCurrentProcess.restype=w.HANDLE
        p=ctypes.WinDLL("psapi");p.GetProcessMemoryInfo.argtypes=[w.HANDLE,ctypes.POINTER(Counters),w.DWORD]
        c=Counters();c.cb=ctypes.sizeof(c)
        if p.GetProcessMemoryInfo(k.GetCurrentProcess(),ctypes.byref(c),c.cb):return c.WorkingSetSize
    return None

def child():
    before=rss_bytes();metrics=[]
    for module in STAGES:
        t=time.perf_counter();importlib.import_module(module)
        metrics.append({"module":module,"ms":round((time.perf_counter()-t)*1000,1),"rss":rss_bytes()})
    warm=time.perf_counter()
    for m in STAGES:importlib.import_module(m)
    return {"before_rss":before,"stages":metrics,"warm_import_ms":round((time.perf_counter()-warm)*1000,3)}

def run():
    p=argparse.ArgumentParser()
    p.add_argument("--child",action="store_true");p.add_argument("--out",type=Path)
    p.add_argument("--runs",type=int,default=2);args=p.parse_args()
    if args.child:print(json.dumps(child()));return
    results=[]
    for _ in range(max(1,min(5,args.runs))):
        env=dict(os.environ,LANGSMITH_TRACING="false",LANGCHAIN_TRACING_V2="false")
        r=subprocess.run([sys.executable,"-B",__file__,"--child"],capture_output=True,text=True,timeout=180,env=env,check=True)
        results.append(json.loads(r.stdout.strip()))
    report={"status":"PASS","mode":"standalone offline import timing; not end-to-end task latency","runs":results}
    if args.out:args.out.write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report,ensure_ascii=True))
if __name__=="__main__":run()
