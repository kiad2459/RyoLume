"""Build a local, versioned, side-by-side preview. No setup, upload or signing.

Use python tools/windows/build_preview.py --help. Staging reads Git-tracked
source and only the runtime portion of the hash-pinned Alpha 2 portable ZIP.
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
from release_version import installer_family,is_beta_build,installer_display_family

BASE_SHA="b5e5dde5fa87d09060a21db623cef63d6f3623362b348385c7a42a843e9b27a8"
FAMILY=installer_family(APP_VERSION)
DISPLAY_FAMILY=installer_display_family(APP_VERSION)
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


def frozen_head():
    assert not git("status","--porcelain","--untracked-files=all").strip(),"Commit and test the exact source first"
    return git("rev-parse","HEAD").decode().strip()


def check_runtime(view,codex):
    assert view["metrics"].get("official_cli","").startswith("PASS"),"Missing verified official app-server"
    assert view["metrics"].get("cli_digest")==codex["digest"],"Codex binary changed during acceptance"
    for key in ("codex_default_route_without_confirmation","codex_default_no_text_fallback",
                "codex_probe_offline_and_private","codex_no_false_persistent_or_ultra","codex_uses_runtime_once",
                "codex_ticket_consumed_and_usage","codex_no_credential_in_data"):
        assert view["checks"].get(key,{}).get("ok"),key


def require_tests(report):
    commit=frozen_head()
    assert (report/"commit.txt").read_text("utf-8-sig").strip()==commit,"Tested commit does not match HEAD"
    txt=(report/"units.txt").read_text("utf-8-sig")
    tests=re.search(r"Ran (\d+) tests",txt)
    assert tests and int(tests[1])>=278 and txt.rstrip().endswith("OK")
    for k,n,key in [("webview",278,"checks"),("e2e",5,"tasks"),("protocol",3,"scenarios")]:
        v=json.loads((report/(k+".json")).read_text("utf8"))
        assert v["status"]=="PASS" and len(v[key])>=n,k
    view=json.loads((report/"webview.json").read_text("utf8"))
    assert view["metrics"]["initial"]["version"]==APP_VERSION
    cases=json.loads((report/"field.json").read_text("utf8"))
    assert cases["version"]==APP_VERSION and len(cases["tasks"])==10
    assert {x["id"] for x in cases["tasks"]}==set(range(1,11))
    assert all(x["status"]=="PASS" for x in cases["tasks"]), "Candidate desktop task coverage is incomplete"
    for name in ("optical_real_helper_idle_stop","workspace_centered_on_menu","workspace_expands_below_titlebar",
                 "workspace_escape_restores_focus","video_static_frame_extraction","cancelled_video_is_detached",
                 "signature_original_rail_only","signature_flow_optional","workbook_on_disk","local_read_no_api",
                 "model_thinking_vector_activity_in_chat","effort_expand_above_without_shifting_controls","effort_level_text_does_not_jump_controls","workspace_label_change_no_layout_jump","workspace_long_name_truncates_without_title_movement"):
        assert view["checks"][name]["ok"],name
    pair=json.loads((report/"comparison.json").read_text("utf8"))
    assert pair["versions"][-1]==APP_VERSION and pair["status"]=="PASS" and not pair["regressions"]
    assert pair["total"]["after"]["n"]==pair["total"]["after"]["complete"]>=60
    codex=json.loads((report/"codex.json").read_text("utf8"))
    assert codex["provider"]=="loopback only" and codex["live_subscription"]=="NOT_RUN"
    from codex_transport import WINDOWS_RUNTIMES
    assert codex.get("digest") in WINDOWS_RUNTIMES and WINDOWS_RUNTIMES[codex["digest"]]==codex.get("runtime")
    check_runtime(view,codex)
    assert {item["scenario"] for item in codex["checks"] if item["status"]=="PASS"}>={
        "chat","tool","denied","outside","budget","token_limit","cancel","limit","drop","empty","fast"}
    print("Frozen HEAD",commit,flush=True)
    print("Test gate",tests[1],len(view["checks"]),"source files inspected",len(source_files()),flush=True)
    return len(view["checks"])


def package_launcher(data,version):
    old=b" / 'RyoLume')"
    if data.count(old)!=1:raise ValueError("Unexpected runtime launcher")
    if is_beta_build(version):
        data=data.replace(old,b" / 'RyoLumeBeta')\nos.environ['RYOLUME_PACKAGED_BETA'] = '1'")
    data=data.replace(b'sys.dont_write_bytecode = True',b'sys.dont_write_bytecode = True\nos.environ["PYTHONDONTWRITEBYTECODE"] = "1"')
    # Compatibility with already-installed shortcuts and legacy update workers.
    # When invoked through the old interpreter, wait for the branded native host;
    # the old worker's startup check must not mistake delegation for failure.
    marker=b"root = Path(__file__).resolve().parent"
    assert data.count(marker)==1
    return data.replace(marker,marker+b'\n_native = root / "LumeGlide.exe"\nif _native.is_file() and Path(sys.executable).resolve() != _native.resolve():\n    import subprocess\n    raise SystemExit(subprocess.call([str(_native), *sys.argv[1:]], cwd=str(root)))')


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
                data=b'@echo off\r\nsetlocal\r\nstart "" "%~dp0LumeGlide.exe"\r\n'
            if rel=="RyoLumeLauncher.pyw":
                data=package_launcher(data,APP_VERSION)
            if rel=="FIRST-RUN.txt":
                text=data.decode("utf8").replace("RyoLume v0.3.0-alpha.2","LumeGlide v"+APP_VERSION).replace("RyoLume (Alpha)",DISPLAY_FAMILY)
                text=text.replace("RyoLume Alpha",DISPLAY_FAMILY).replace("早期 Alpha","开发预览版")
                if is_beta_build(APP_VERSION):
                    text=text.replace(r"%LOCALAPPDATA%\RyoLume.",r"%LOCALAPPDATA%\RyoLumeBeta.")
                    text+="\n首次遇到旧版共用资料，请先退出旧版，再选择是否复制到独立 Beta 目录。可取消。密钥、登录凭证和权限授权不复制。\n"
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


def check_private_entries(entries,stage,runtime):
    # The pinned SDK has two source-code packages called conversations.
    # Verify those exact upstream files byte-for-byte. No chat exports qualify.
    excluded={"appearance-images","appearance-signatures","personal-workspace","custom-theme.json",
              "remote_grants.json","chatgpt-plan.enc","conversations","settings.json","memory.sqlite3"}
    if not runtime or hashfile(runtime)!=BASE_SHA:raise ValueError("Expected pinned --runtime for source verification")
    with zipfile.ZipFile(runtime) as original:
        for item in entries:
            if not (excluded&set(item.replace("\\","/").lower().split("/"))):continue
            trusted=re.fullmatch(r"\.deps/openai/(?:types|resources)/conversations/(?:[A-Za-z0-9_]+\.py|api\.md)",item)
            if not trusted or original.read("RyoLume/"+item)!=(stage/item).read_bytes():
                raise ValueError("Unexpected profile entry in package: "+item)


def build(base,wix,runtime):
    stage=base/"payload"
    files=source_files()
    source_manifest(files)
    head=frozen_head()
    if is_beta_build(APP_VERSION):
        launcher=(stage/"RyoLumeLauncher.pyw").read_bytes()
        assert b" / 'RyoLumeBeta')" in launcher and b"RYOLUME_PACKAGED_BETA" in launcher
    assert not (stage/"custom-theme.json").exists(),"Installer cannot contain personal themes"
    for name in files:
        p=ROOT/name
        dst=stage/name
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,dst)
        assert hashfile(p)==hashfile(dst)
    from build_launcher import build_launcher_exe,write_launcher_config
    build_launcher_exe(stage/"LumeGlide.exe")
    write_launcher_config(stage/"LumeGlide.launcher.cfg",entry_script="RyoLumeLauncher.pyw",runtime_dir="runtime")
    from stage_optical_runtime import stage_optical_runtime
    optical_files=stage_optical_runtime(ROOT,base,stage)
    subprocess.run([sys.executable,str(Path(__file__).with_name("wix_source.py")),str(base),APP_VERSION],check=True,cwd=base)
    entries=(base/"package-filelist.txt").read_text("utf8").splitlines()
    approved=set(files)|set(optical_files)|{"FIRST-RUN.txt","Start RyoLume.cmd","bundled-dependencies.txt","RyoLumeLauncher.pyw","LumeGlide.exe","LumeGlide.launcher.cfg"}
    assert {n for n in entries if not n.startswith(("runtime/",".deps/"))}==approved
    check_private_entries(entries,stage,runtime)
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
    assert head==frozen_head()
    (base/"commit.txt").write_text(head+"\n",encoding="ascii")
    for p in (msi,portable):
        (base/(p.name+".sha256")).write_text(hashfile(p)+"  "+p.name+"\n",encoding="ascii")
        print(p.name,p.stat().st_size,hashfile(p),flush=True)


def verify(base,expected,reports):
    msi=base/(PRODUCT+".msi")
    assert (base/"commit.txt").read_text("ascii").strip()==frozen_head()
    for path in (msi,base/(PRODUCT+"-portable.zip")):
        assert (base/(path.name+".sha256")).read_text("ascii").strip()==hashfile(path)+"  "+path.name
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
    r=subprocess.run([str(root/"LumeGlide.exe"),"--self-check"],cwd=root,env=env,
                     timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
    v=json.loads((check/"webview.json").read_text(encoding="utf8"))
    print("packaged WebView2",r.returncode,v["status"],len(v["checks"]),str(v.get("error",""))[:140])
    assert r.returncode==0 and v["status"]=="PASS" and len(v["checks"])>=expected
    assert v["checks"].get("optical_real_helper_idle_stop",{}).get("ok"),"Installer omitted or failed the native optical helper"
    assert v["metrics"]["initial"]["version"]==APP_VERSION
    check_runtime(v,json.loads((reports/"codex.json").read_text("utf8")))
    for name in ("workspace_centered_on_menu","workspace_expands_below_titlebar","signature_original_rail_only",
                 "video_static_frame_extraction","workbook_on_disk","grouped_results_inert_code_and_moves"):
        assert v["checks"][name]["ok"],name


if __name__=="__main__":
    if not __debug__:raise SystemExit("Build checks require an interpreter without -O")
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base",type=Path,required=True,help="New private output directory, outside the repository")
    cli.add_argument("--runtime",type=Path,help="Pinned Windows x64 Alpha 2 portable archive")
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
        build(base,args.wix.resolve(),args.runtime)
    if args.step in ("verify","all"):
        verify(base,expected,args.reports)
