"""Opt-in local Windows SAPI recognition, streaming feedback and explicit finish."""
import base64,json,os,subprocess,threading,time,sys
from pathlib import Path
SCRIPT=(Path(__file__).resolve().parent/"voice_worker.ps1").read_text("utf8")
class VoiceSession:
    def __init__(self,spawn=subprocess.Popen):
        self.spawn=spawn;self.lock=threading.RLock();self.proc=None;self.result={"state":"idle"};self.started=0;self.finished_at=0;self.generation=0
    def start(self,language):
        if sys.platform!="win32":return {"error":"Local dictation currently requires Windows SAPI"}
        with self.lock:
            if self.proc and self.proc.poll() is None:return {"error":"Recording already in progress"}
            culture="en-US" if language=="en" else "zh-CN"
            shell=os.path.join(os.environ.get("SystemRoot",r"C:\Windows"),"System32","WindowsPowerShell","v1.0","powershell.exe")
            code=base64.b64encode(SCRIPT.encode("utf-16le")).decode("ascii")
            env={**{k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","TEMP","TMP","PATH","USERPROFILE","APPDATA","LOCALAPPDATA","COMSPEC","PATHEXT"}},"RYO_VOICE_CULTURE":culture}
            proc=self.spawn([shell,"-NoProfile","-NonInteractive","-EncodedCommand",code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            self.proc=proc;self.started=time.monotonic();self.finished_at=0;self.generation+=1;generation=self.generation;self.result={"state":"starting"}
            threading.Thread(target=self._read,args=(proc,generation),daemon=True).start();return {"state":"starting"}
    def _read(self,proc,generation):
        try:
            for raw in iter(proc.stdout.readline,b""):
                if not isinstance(raw,bytes) or len(raw)>65536:break
                try:row=json.loads(raw.decode("utf-8-sig"))
                except (ValueError,UnicodeError):continue
                if not isinstance(row,dict) or row.get("state") not in ("recording","finishing","done","error"):continue
                state=row["state"];text=str(row.get("text",""))[:8000]
                value={"state":state,"text":text} if state=="done" else {"state":state,"error":str(row.get("error") or "Local speech engine unavailable")[:300]} if state=="error" else {"state":state,"text":text,"partial":str(row.get("partial",""))[:8000],"level":max(0,min(100,row.get("level",0))) if type(row.get("level")) is int else 0}
                with self.lock:
                    if generation!=self.generation:break
                    if self.finished_at and state=="recording":value["state"]="finishing"
                    self.result=value
                if state in ("done","error"):break
        finally:
            with self.lock:
                if generation==self.generation and self.result.get("state") not in ("done","error"):
                    self.result={"state":"error","error":"Local speech engine stopped before finalizing"}
    def poll(self):
        with self.lock:
            if self.proc and self.result["state"] in ("starting","recording","finishing"):
                now=time.monotonic()
                if (self.result["state"]=="starting" and now-self.started>15) or now-self.started>100 or self.finished_at and now-self.finished_at>7:
                    self.cancel();self.result={"state":"error","error":"Local speech timed out"}
            return dict(self.result)
    def finish(self):
        with self.lock:
            if not self.proc or self.result["state"] in ("error","done","idle"):return dict(self.result)
            if self.finished_at:return dict(self.result)
            self.finished_at=time.monotonic();self.result["state"]="finishing"
            try:self.proc.stdin.write(b"finish\n");self.proc.stdin.flush()
            except (OSError,ValueError):self.result={"state":"error","error":"Could not finalize local speech"}
            return dict(self.result)
    def cancel(self):
        with self.lock:
            self.generation+=1
            if self.proc:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    try:self.proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(timeout=2)
                self.proc=None
            self.result={"state":"idle"}
