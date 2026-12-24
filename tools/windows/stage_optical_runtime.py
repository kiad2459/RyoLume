"""Build and stage the optional capture renderer; no live capture in build tests."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
import os

def sha(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()

def stage_optical_runtime(root,base,stage):
    root,base,stage=map(Path,(root,base,stage))
    project=root/"native/glass/RyoLumeNativeGlass.csproj"
    output=base/"optical-publish"
    assert not output.exists(),"Use a fresh optical build directory"
    dotnet=shutil.which("dotnet")
    if not dotnet:raise RuntimeError("Build requires the .NET 10 SDK; end users do not.")
    subprocess.run([dotnet,"publish",str(project),"-c","Release","-r","win-x64","--self-contained","true",
                    "-p:PublishSingleFile=true","-p:EnableCompressionInSingleFile=true",
                    "-p:IncludeNativeLibrariesForSelfExtract=true","-p:DebugType=None","-p:DebugSymbols=false",
                    "-o",str(output),"--nologo"],check=True,timeout=300)
    exe=output/"RyoLumeNativeGlass.exe"
    assert exe.is_file() and {x.name for x in output.iterdir()}=={exe.name}
    # Keep dependencies and native runtime self-contained: no hidden install or download.
    for flag,success in (("--self-check-idle","idle_verified"),("--self-check-adapter","adapter_verified"),("--self-check-shader","shader_verified"),("--self-check-consent","consent_verified"),("--self-check-demo-policy","recording_demo_policy_verified"),("--self-check-demo","recording_demo_verified")):
        run=subprocess.run([str(exe),flag],capture_output=True,text=True,encoding="utf8",timeout=60,check=True)
        assert any(json.loads(line).get("eventName")==success for line in run.stdout.splitlines()),(flag,run.stdout)
    target=stage/"native/glass-runtime"
    assert not target.exists()
    target.mkdir(parents=True)
    shutil.copy2(exe,target/exe.name)
    # Preserve runtime licenses and dependency metadata from the exact resolved NuGet packages.
    assets=json.loads((project.parent/"obj/project.assets.json").read_text("utf8"))
    folders=[Path(p) for p in assets.get("packageFolders",{})]
    notices=[]
    mit=(root/"LICENSE").read_text("utf8").split("Permission is hereby granted",1)[1]
    for key,entry in sorted(assets.get("libraries",{}).items()):
        if entry.get("type")!="package":continue
        package=next((p/entry["path"] for p in folders if (p/entry["path"]).is_dir()),None)
        if not package:raise RuntimeError("Missing NuGet license metadata: "+key)
        nuspec=next(package.glob("*.nuspec"))
        xml=ET.parse(nuspec).getroot()
        def val(tag):
            n=next((x for x in xml.iter() if x.tag.split("}")[-1]==tag),None)
            return (n.text or "") if n is not None else ""
        notices.append(f"{key}\n{val('copyright')}\nLicense: {val('license')} {val('licenseUrl')}\n{val('projectUrl')}\n")
        if val("license")=="MIT" and val("copyright"):
            notices.append("MIT License\n"+val("copyright")+"\n\nPermission is hereby granted"+mit+"\n")
        for f in package.iterdir():
            if f.is_file() and (f.name.lower().startswith("license") or f.name.lower().startswith("third-party")):
                notices.append(f"{key} / {f.name}\n"+f.read_text("utf-8-sig",errors="replace")+"\n")
    sdk=Path(dotnet).resolve().parent
    for name in ("LICENSE.txt","ThirdPartyNotices.txt"):
        f=sdk/name
        assert f.is_file(),name
        notices.append(".NET SDK / "+name+"\n"+f.read_text("utf-8-sig",errors="replace"))
    (target/"OPTICAL-DEPENDENCY-NOTICES.txt").write_text("\n".join(notices),encoding="utf8")
    manifest=target/"RYOLUME-GLASS-MANIFEST.json"
    manifest.write_text(json.dumps({p.name:sha(p) for p in sorted(target.iterdir())},indent=2),encoding="utf8")
    pin=stage/"native/glass-runtime.sha256"
    pin.write_text(sha(manifest)+"\n",encoding="ascii")
    return [p.relative_to(stage).as_posix() for p in [*target.iterdir(),pin]]
