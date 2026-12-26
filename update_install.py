"""Explicit verified MSI installation and restart. The independent OS worker
waits for the application process to exit naturally, then installs the selected
release and opens the registry-confirmed version only after success.
"""
from __future__ import annotations
import hashlib,json,os,re,secrets,shutil,subprocess,sys,tempfile,time,zipfile,stat
from pathlib import Path
from release_version import version_key,installer_registry_key,preview_version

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

def portable_root(root,version,profile,executable=None,launcher=None,workspaces=()):
    """Only recognize a running packaged payload, never a checkout or user-data root."""
    from release_updates import untrusted_path
    try:
        root=Path(root).resolve(strict=True); profile=Path(profile).resolve()
        executable=Path(executable or sys.executable).resolve(strict=True)
        launcher=Path(launcher or sys.argv[0]).resolve(strict=True)
        if not version_key(version) or root==root.parent or untrusted_path(root) or (root/".git").exists():return False
        if profile.is_relative_to(root) or root.is_relative_to(profile):return False
        if any(Path(p).resolve().is_relative_to(root) for p in workspaces if p):return False
        if executable not in (root/"runtime"/"python.exe",root/"runtime"/"pythonw.exe",root/"LumeGlide.exe"):return False
        if executable==root/"LumeGlide.exe" and (not (root/"LumeGlide.launcher.cfg").is_file() or untrusted_path(root/"LumeGlide.launcher.cfg")):return False
        if launcher not in (root/"RyoLumeLauncher.pyw",root/"bootstrap.pyw") and not (launcher.parent==root.parent and re.fullmatch(r"Launch-ChatGPT-Preview-[0-9]+\.pyw",launcher.name)):return False
        required=[root/"runtime"/"pythonw.exe",root/"RyoLumeLauncher.pyw",root/"PUBLIC-MANIFEST.json",root/"version_info.py"]
        if any(not p.is_file() or untrusted_path(p) for p in required):return False
        if not re.search(r'^APP_VERSION\s*=\s*"'+re.escape(version)+r'"\s*$',required[-1].read_text('utf8'),re.M):return False
        workspace=root/"workspace"
        if workspace.exists() and (untrusted_path(workspace) or not workspace.is_dir() or any(workspace.iterdir())):return False
        return True
    except (OSError,ValueError,TypeError):return False


def update_mode(root,current,profile,workspaces=()):
    if can_install(root,current):return "msi"
    if sys.platform=="win32" and portable_root(root,current,profile,workspaces=workspaces):return "portable"
    return "manual"


def extract_portable(source,candidate,version):
    """Stage verified ZIP members only. Windows aliases, ZIP-slip, symlinks,
    oversized archives and duplicate entries fail before the running app exits."""
    from release_updates import untrusted_path
    forbidden=re.compile(r'[<>:"|?*\\\x00-\x1f]')
    reserved=re.compile(r'(?i)^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)')
    seen=set(); files=[];total=0
    with zipfile.ZipFile(source) as z:
        entries=z.infolist()
        if not 1<=len(entries)<=20000:raise ValueError("Invalid portable archive size.")
        for item in entries:
            name=item.filename
            if not name.startswith("RyoLume/") or item.is_dir() or item.flag_bits&1 or stat.S_ISLNK(item.external_attr>>16):raise ValueError("Unsafe portable archive member.")
            parts=name[len("RyoLume/"):].split("/")
            if any(not x or x in (".","..") or x.endswith(("."," ")) or forbidden.search(x) or reserved.match(x) for x in parts):raise ValueError("Invalid portable archive path.")
            rel="/".join(parts);key=rel.casefold()
            if key in seen:raise ValueError("Duplicate portable archive path.")
            seen.add(key);total+=item.file_size
            if total>700*1024*1024:raise ValueError("Portable archive exceeds extraction limit.")
        if any(key not in seen for key in ("runtime/pythonw.exe","ryolumelauncher.pyw","public-manifest.json","version_info.py")):raise ValueError("Portable package is incomplete.")
        if ("lumeglide.exe" in seen)!=("lumeglide.launcher.cfg" in seen):raise ValueError("Incomplete native launcher")
        for item in entries:
            rel=item.filename[len("RyoLume/"):];dest=candidate/rel
            if not dest.resolve().is_relative_to(candidate.resolve()) or untrusted_path(dest):raise ValueError("Unsafe portable destination.")
            dest.parent.mkdir(parents=True,exist_ok=True)
            h=hashlib.sha256()
            with z.open(item) as src,dest.open("xb") as out:
                while chunk:=src.read(1024*1024):out.write(chunk);h.update(chunk)
            files.append({"path":rel,"size":item.file_size,"sha256":h.hexdigest()})
    if not re.search(r'^APP_VERSION\s*=\s*"'+re.escape(version)+r'"\s*$',(candidate/"version_info.py").read_text('utf8'),re.M):raise ValueError("Portable version mismatch.")
    return files


def build_portable_request(stage,source,digest,target,current,root,pid,profile,launcher=None):
    if not version_key(target) or not version_key(current) or version_key(target)<=version_key(current) or preview_version(version_key(target))!=preview_version(version_key(current)):raise ValueError("Invalid portable update version.")
    if type(pid) is not int or pid<=0 or len(digest)!=64 or not source.is_file() or sha(source)!=digest:raise ValueError("Portable ZIP checksum changed.")
    root=Path(root).resolve(strict=True); profile=Path(profile).resolve()
    if root.is_relative_to(profile) or profile.is_relative_to(root):raise ValueError("Profile must not be inside the application.")
    nonce=secrets.token_hex(24);candidate=root.parent/(".ryolume-staged-"+nonce);backup=root.parent/(root.name+".backup-"+nonce)
    candidate.mkdir(exist_ok=False)
    # Staging is separate; failed staging is retained for diagnostics, never
    # touches the original application or user profile.
    files=extract_portable(source,candidate,target)
    if sha(source)!=digest:raise ValueError("Portable ZIP changed during extraction.")
    launch=Path(launcher or sys.argv[0]).resolve(strict=True)
    if launch.parent==root:launch=root/"RyoLumeLauncher.pyw"
    elif launch.parent!=root.parent or not re.fullmatch(r"Launch-ChatGPT-Preview-[0-9]+\.pyw",launch.name):raise ValueError("Unsupported portable launcher.")
    write_json(stage/"files.json",files)
    request={"nonce":nonce,"parent":pid,"sha256":digest,"size":source.stat().st_size,"target":target,"current":current,"root":str(root),"profile":str(profile),"source":str(source.resolve()),"candidate":str(candidate),"backup":str(backup),"launcher":str(launch)}
    write_json(stage/"request.json",request);return request


def sha(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def write_json(path,value):
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(value,ensure_ascii=True),encoding="utf8");os.replace(tmp,path)

def build_request(stage, source, digest, version,current,root,pid):
    if (not version_key(version) or not version_key(current) or version_key(version)<=version_key(current)
            or preview_version(version_key(version))!=preview_version(version_key(current))):raise ValueError("Invalid in-family update version.")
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

def prepare(root,current,version,verified_path,asset,folder,*,profile=None,workspaces=()):
    mode=update_mode(root,current,profile,workspaces) if profile is not None else ("msi" if can_install(root,current) else "manual")
    name=asset.get("name","")
    portable=mode=="portable" and name.endswith("-portable.zip")
    if not portable and not (mode=="msi" and name.endswith(".msi")):
        raise RuntimeError("This edition cannot safely update automatically. Open the verified installer folder instead.")
    stage=Path(tempfile.mkdtemp(prefix="ryolume-update-",dir=str(folder)))
    script_name="install-portable-and-restart.ps1" if portable else "install-update-and-restart.ps1"
    request=(build_portable_request(stage,Path(verified_path),asset["sha256"],version,current,root,os.getpid(),profile) if portable else build_request(stage,Path(verified_path),asset["sha256"],version,current,root,os.getpid()))
    script=stage/script_name
    shutil.copyfile(Path(root)/"tools"/"windows"/script_name,script)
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
