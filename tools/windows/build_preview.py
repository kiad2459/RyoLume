"""Build a local, versioned, side-by-side preview. No setup, upload or signing.

Use python tools/windows/build_preview.py --help. Staging reads Git-tracked
source and only the runtime portion of the hash-pinned public Beta portable ZIP.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from version_info import APP_VERSION
from release_version import installer_family,is_beta_build

BASE_SHA="9ba31be8a1a9ab471193dc5e483b77402c366dd460a7fbc7714b31090e9e7842"
FAMILY=installer_family(APP_VERSION)
PRODUCT="RyoLume-v"+APP_VERSION+"-Windows-x64"


def hashfile(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT)


def source_files():
    files=git("ls-files","-z").decode().strip("\0").split("\0")
    for name in files:
        p=ROOT/name
        assert p.is_file() and p.resolve().is_relative_to(ROOT) and not p.is_symlink(),name
        assert not {".deps",".ui-deps",".git","workspace","conversations","tasks","audit","command_logs","__pycache__"} & set(p.parts),name
        assert not name.lower().endswith((".sqlite3",".db",".key",".pfx",".pem",".log",".lnk",
                                         "settings.json","remote_grants.json",".env","credentials.json")),name
        if p.suffix.lower() not in {".png",".ico",".woff2"}:
            actual=p.read_text("utf-8-sig")
            sensitive=(r"sk-[A-Za-z0-9_-]{27,}|gh[pousr]_[A-Za-z0-9]{32,}|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----|"
                       r"(?i:users[\\/][^\\/\s]+[\\/]appdata[\\/]local[\\/])")
            assert not re.search(sensitive,actual),f"Review possible sensitive data in {name}"
    return files


def require_tests(report):
    txt=(report/"units.txt").read_text("utf-8-sig")
    tests=re.search(r"Ran (\d+) tests",txt)
    assert tests and int(tests[1])>=182 and txt.rstrip().endswith("OK")
    for k,n,key in [("webview",147,"checks"),("e2e",5,"tasks"),("protocol",3,"scenarios")]:
        v=json.loads((report/(k+".json")).read_text("utf8"))
        assert v["status"]=="PASS" and len(v[key])>=n,k
    view=json.loads((report/"webview.json").read_text("utf8"))
    assert view["metrics"]["initial"]["version"]==APP_VERSION
    cases=json.loads((report/"field.json").read_text("utf8"))
    assert cases["version"]==APP_VERSION and len(cases["tasks"])==10
    assert all(x["status"]!="FAIL" for x in cases["tasks"])
    print("Test gate",tests[1],len(view["checks"]),"source files inspected",len(source_files()),flush=True)
    return len(view["checks"])


def prepare(runtime,stage):
    assert hashfile(runtime)==BASE_SHA,"Unexpected runtime package"
    assert not stage.exists(),"Use an empty stage"
    stage.mkdir(parents=True)
    with zipfile.ZipFile(runtime) as z:
        for name in z.namelist():
            assert name.startswith("RyoLume/")
            rel=name[8:]
            if not rel.startswith((".deps/","runtime/")) and rel not in ("Start RyoLume.cmd","RyoLumeLauncher.pyw","FIRST-RUN.txt"):
                continue
            p=stage/rel
            assert p.resolve().is_relative_to(stage.resolve())
            p.parent.mkdir(parents=True,exist_ok=True)
            data=z.read(name)
            if rel=="Start RyoLume.cmd":
                data=data.replace(b' -I ',b' -I -B ')
            if rel=="RyoLumeLauncher.pyw":
                data=data.replace(b'sys.dont_write_bytecode = True',b'sys.dont_write_bytecode = True\nos.environ["PYTHONDONTWRITEBYTECODE"] = "1"')
            if rel=="FIRST-RUN.txt":
                text=data.decode("utf8").replace("0.3.0-alpha.2",APP_VERSION).replace("RyoLume (Alpha)",FAMILY)
                text=text.replace("RyoLume Alpha",FAMILY).replace("早期 Alpha","开发预览版")
                text+="\nSee vendor/README.md for local Markdown and math rendering licenses.\n"
                text+=("Beta 使用独立安装目录与用户配置，不自动迁移正式版数据。\n" if is_beta_build(APP_VERSION) else "正式更新沿用原有用户配置，请在安装前退出旧版。\n")
                data=text.encode("utf8")
            p.write_bytes(data)


def source_manifest(files):
    manifest=[]
    for name in sorted(set(files)-{"PUBLIC-MANIFEST.json"},key=str.casefold):
        p=ROOT/name
        manifest.append(dict(path=name,sha256=hashfile(p),bytes=p.stat().st_size))
    (ROOT/"PUBLIC-MANIFEST.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")


def build(base,wix):
    stage=base/"payload"
    files=source_files()
    source_manifest(files)
    assert not git("diff","--name-only","--",".",":(exclude)PUBLIC-MANIFEST.json").strip(),"Stage the reviewed source first"
    for name in files:
        p=ROOT/name
        dst=stage/name
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,dst)
        assert hashfile(p)==hashfile(dst)
    subprocess.run([sys.executable,str(Path(__file__).with_name("wix_source.py")),str(base),APP_VERSION],check=True,cwd=base)
    entries=(base/"package-filelist.txt").read_text("utf8").splitlines()
    approved=set(files)|{"FIRST-RUN.txt","Start RyoLume.cmd","bundled-dependencies.txt","RyoLumeLauncher.pyw"}
    assert {n for n in entries if not n.startswith(("runtime/",".deps/"))}==approved
    msi=base/(PRODUCT+".msi")
    portable=base/(PRODUCT+"-portable.zip")
    assert not msi.exists() and not portable.exists(),"Use a new build directory"
    subprocess.run([str(wix),"build","-arch","x64","-ext","WixToolset.UI.wixext","-culture","zh-CN","-o",
                    str(msi),"RyoLumeSetup.wxs"],cwd=base,check=True)
    with zipfile.ZipFile(portable,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for rel in entries:z.write(stage/rel,"RyoLume/"+rel)
    with zipfile.ZipFile(portable) as z:
        assert z.testzip() is None
        for rel in entries:assert z.read("RyoLume/"+rel)==(stage/rel).read_bytes()
    for p in (msi,portable):
        (base/(p.name+".sha256")).write_text(hashfile(p)+"  "+p.name+"\n",encoding="ascii")
        print(p.name,p.stat().st_size,hashfile(p),flush=True)


def verify(base,expected):
    msi=base/(PRODUCT+".msi")
    extract=base/"admin-image"
    extract.mkdir(exist_ok=True)
    assert not any(extract.iterdir()),'Use an empty extraction directory'
    # Windows Installer administrative extraction only; no product registration.
    # msiexec parses PROPERTY="value with spaces", while list2cmdline would
    # quote the whole PROPERTY=value as a single argument (exit 1639).
    installer=Path(os.environ["SystemRoot"])/"System32/msiexec.exe"
    args=(subprocess.list2cmdline([str(installer),"/a",str(msi),"/qn","/norestart"])+
          " TARGETDIR="+subprocess.list2cmdline([str(extract)])+" "+
          subprocess.list2cmdline(["/L*v",str(base/"msi-extraction.log")]))
    subprocess.run(args,executable=str(installer),shell=False,creationflags=subprocess.CREATE_NO_WINDOW,timeout=360,check=True)
    launchers=list(extract.rglob("RyoLumeLauncher.pyw"))
    assert len(launchers)==1
    root=launchers[0].parent
    entries=(base/"package-filelist.txt").read_text("utf8").splitlines()
    for name in entries:
        assert (root/name).read_bytes()==(base/"payload"/name).read_bytes(),name
    print("Matched MSI bytes for",len(entries),"files",flush=True)
    check=base/"installed-check"
    check.mkdir(exist_ok=False)
    env={**os.environ,"PLUME_WEBVIEW_REPORT":str(check/"webview.json"),"PYTHONUTF8":"1","PYTHONPATH":""}
    r=subprocess.run([str(root/"runtime/python.exe"),"-I","-B",str(launchers[0]),"--self-check"],cwd=root,env=env,
                     timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
    v=json.loads((check/"webview.json").read_text(encoding="utf8"))
    print("packaged WebView2",r.returncode,v["status"],len(v["checks"]),str(v.get("error",""))[:140])
    assert r.returncode==0 and v["status"]=="PASS" and len(v["checks"])==expected
    assert v["metrics"]["initial"]["version"]==APP_VERSION


if __name__=="__main__":
    if not __debug__:raise SystemExit("Build checks require an interpreter without -O")
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base",type=Path,required=True,help="New private output directory, outside the repository")
    cli.add_argument("--runtime",type=Path,help="Pinned Windows x64 public Beta portable archive")
    cli.add_argument("--wix",type=Path,help="WiX 5 CLI, with WixToolset.UI.wixext available")
    cli.add_argument("--wheelhouse",type=Path,help="Verified document runtime wheels")
    cli.add_argument("--reports",type=Path,required=True,help="Local test logs")
    cli.add_argument("--step",choices=("prepare","build","verify","all"),default="all")
    args=cli.parse_args()
    base=args.base.resolve()
    assert not base.is_relative_to(ROOT)
    if args.step in ("prepare","all"):
        if not args.wheelhouse:cli.error("--wheelhouse is required for staging document dependencies")
        from stage_document_deps import unpack
        unpack(args.wheelhouse)
        prepare(args.runtime,base/"payload")
        unpack(args.wheelhouse,base/"payload"/".deps")
    if args.step in ("build","all","verify"):
        expected=require_tests(args.reports)
    if args.step in ("build","all"):
        build(base,args.wix.resolve())
    if args.step in ("verify","all"):
        verify(base,expected)
