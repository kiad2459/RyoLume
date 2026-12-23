"""Local Windows SAPI dictation; no model provider, files or network."""
import base64,json,os,subprocess,threading,time,sys
SCRIPT=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
try {
 $culture=$env:RYO_VOICE_CULTURE
 $info=[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object {$_.Culture.Name -eq $culture} | Select-Object -First 1
 if(!$info){throw 'Local speech engine for this language is not installed'}
 $engine=New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
 try {
   $engine.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
   $engine.InitialSilenceTimeout=[TimeSpan]::FromSeconds(12)
   $engine.BabbleTimeout=[TimeSpan]::FromSeconds(10)
   $engine.SetInputToDefaultAudioDevice()
   $r=$engine.Recognize([TimeSpan]::FromSeconds(25))
   if($r){@{text=$r.Text;confidence=$r.Confidence}|ConvertTo-Json -Compress} else { @{text=''}|ConvertTo-Json -Compress }
 } finally {$engine.Dispose()}
} catch { @{error=$_.Exception.Message}|ConvertTo-Json -Compress }
"""
class VoiceSession:
    def __init__(self,spawn=subprocess.Popen):
        self.spawn=spawn;self.lock=threading.RLock();self.proc=None;self.result={"state":"idle"};self.started=0
    def start(self,language):
        if sys.platform!="win32":return {"error":"Local dictation currently requires Windows SAPI"}
        with self.lock:
            if self.proc and self.proc.poll() is None:return {"error":"Recording already in progress"}
            culture="en-US" if language=="en" else "zh-CN"
            shell=os.path.join(os.environ.get("SystemRoot",r"C:\Windows"),"System32","WindowsPowerShell","v1.0","powershell.exe")
            code=base64.b64encode(SCRIPT.encode("utf-16le")).decode("ascii")
            self.proc=self.spawn([shell,"-NoProfile","-NonInteractive","-EncodedCommand",code],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**{k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","TEMP","TMP","PATH","USERPROFILE","APPDATA","LOCALAPPDATA","COMSPEC","PATHEXT"}}, "RYO_VOICE_CULTURE":culture},creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            self.started=time.monotonic();self.result={"state":"recording"};return dict(self.result)
    def poll(self):
        with self.lock:
            if not self.proc:return dict(self.result)
            if self.proc.poll() is None:
                if time.monotonic()-self.started<40:return {"state":"recording"}
                self.cancel();self.result={"state":"error","error":"Local speech timed out"};return dict(self.result)
            out,err=self.proc.communicate();self.proc=None
            try:
                row=json.loads(out.decode("utf-8-sig"));txt=row.get("text","")
                self.result={"state":"error","error":str(row["error"])[:300]} if row.get("error") else {"state":"done","text":str(txt)[:8000]}
            except Exception:self.result={"state":"error","error":"Local speech engine unavailable"}
            return dict(self.result)
    def cancel(self):
        with self.lock:
            if self.proc:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    try:self.proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait(timeout=2)
                self.proc=None
            self.result={"state":"idle"}
