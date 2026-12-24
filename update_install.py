"""Explicit verified MSI installation and restart. The independent OS worker
waits for the application process to exit naturally, then installs the selected
release and opens the registry-confirmed version only after success.
"""
from __future__ import annotations
import hashlib,json,os,secrets,shutil,subprocess,sys,tempfile,time
from pathlib import Path
from release_version import version_key,installer_registry_key

def installed_root(version):
    if sys.platform!="win32" or not version_key(version):return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,installer_registry_key(version),0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as key:
            root=Path(winreg.QueryValueEx(key,"InstallFolder")[0]).resolve(strict=True)
        if not root.is_dir() or not (root/"runtime"/"pythonw.exe").is_file() or not (root/"RyoLumeLauncher.pyw").is_file():return None
        return root
    except (OSError,TypeError,ValueError):return None

def can_install(root,version):
    actual=installed_root(version)
    try:return bool(actual and actual==Path(root).resolve(strict=True))
    except (OSError,ValueError):return False

def sha(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def write_json(path,value):
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(value,ensure_ascii=True),encoding="utf8");os.replace(tmp,path)

def build_request(stage, source, digest, version,current,root,pid):
    if not version_key(version) or not version_key(current) or version_key(version)<=version_key(current):raise ValueError("Invalid update version.")
    if type(pid) is not int or pid<=0 or len(digest)!=64:raise ValueError("Invalid update request.")
    if not source.is_file() or sha(source)!=digest:raise ValueError("Installer checksum changed.")
    dest=stage/"payload.msi";shutil.copyfile(source,dest)
    if sha(dest)!=digest:raise ValueError("Staged installer checksum mismatch.")
    request={"nonce":secrets.token_hex(24),"parent":pid,"sha256":digest,"size":dest.stat().st_size,
             "target":version,"current":current,"root":str(Path(root).resolve()),"registry":installer_registry_key(version)}
    write_json(stage/"request.json",request);return request

class PreparedUpdate:
    def __init__(self,stage,request,process):self.stage=stage;self.request=request;self.process=process
    def go(self):write_json(self.stage/"go.json",{"nonce":self.request["nonce"]})
    def cancel(self):
        try:write_json(self.stage/"abort.json",{"nonce":self.request["nonce"]})
        except OSError:pass
        if self.process.poll() is None:self.process.terminate()

def prepare(root,current,version,verified_path,asset,folder):
    if not can_install(root,current):raise RuntimeError("Automatic installation requires the MSI-installed edition. Open the verified installer folder instead.")
    stage=Path(tempfile.mkdtemp(prefix="ryolume-update-",dir=str(folder)))
    request=build_request(stage,Path(verified_path),asset["sha256"],version,current,root,os.getpid())
    script=stage/"install-update-and-restart.ps1"
    shutil.copyfile(Path(root)/"tools"/"windows"/"install-update-and-restart.ps1",script)
    system=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    env={k:os.environ[k] for k in ("SystemRoot","WINDIR","SystemDrive","USERPROFILE","LOCALAPPDATA","APPDATA","TEMP","TMP","PATH","PATHEXT","COMSPEC","HOMEDRIVE","HOMEPATH") if k in os.environ}
    process=subprocess.Popen([str(system),"-NoLogo","-NoProfile","-NonInteractive","-File",str(script),"-RequestPath",str(stage/"request.json")],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),env=env,cwd=str(stage),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    job=PreparedUpdate(stage,request,process)
    deadline=time.monotonic()+9
    while time.monotonic()<deadline:
        if process.poll() is not None:break
        try:
            ready=json.loads((stage/"ready.json").read_text("utf-8-sig"))
            if ready.get("nonce")==request["nonce"] and ready.get("status")=="ready":return job
        except (OSError,ValueError):pass
        time.sleep(.12)
    job.cancel()
    raise RuntimeError("Update worker did not initialize; application was not closed.")
