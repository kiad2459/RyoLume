"""Brand migration owns only exact application identity and verified shortcuts."""
from pathlib import Path
import hashlib, os, subprocess, sys, tempfile, unittest, uuid, xml.etree.ElementTree as ET
from release_version import installer_family, installer_display_family, installer_registry_key

ROOT=Path(__file__).resolve().parent
from version_info import APP_VERSION as VERSION

class BrandMigrationTests(unittest.TestCase):
    def test_msi_source_retains_install_identity_but_migrates_shortcuts(self):
        with tempfile.TemporaryDirectory(prefix="brand-wix-fixture-") as tmp:
            base=Path(tmp);payload=base/"payload"
            for f in ("runtime/pythonw.exe","RyoLumeLauncher.pyw","LumeGlide.exe","LumeGlide.launcher.cfg","assets/branding/ryolume/plume.ico","assets/branding/ryolume/desktop-wordmark.ico"):
                path=payload/f;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b"fixture")
            dist=payload/".deps"/"langchain-1.0.dist-info";dist.mkdir(parents=True)
            (dist/"METADATA").write_text("Metadata-Version: 2.1\nName: langchain\nVersion: 1.0\n",encoding="utf8")
            subprocess.run([sys.executable,"-B",str(ROOT/"tools/windows/wix_source.py"),tmp,VERSION],check=True,capture_output=True,timeout=45)
            xml=ET.parse(base/"RyoLumeSetup.wxs");ns={"w":"http://wixtoolset.org/schemas/v4/wxs"}
            lookup=lambda tag:xml.find(tag,ns)
            family="RyoLume 0.4 Beta";visible="LumeGlide 0.4 Beta"
            self.assertEqual(installer_family(VERSION),family)
            self.assertEqual(installer_display_family(VERSION),visible)
            self.assertEqual(installer_registry_key(VERSION),r"Software\RyoLume\Beta0.4")
            seed=uuid.uuid5(uuid.UUID("6f16383e-a5c7-4c8a-bf71-6cd9c7d55639"),family)
            old=lambda name:"{"+str(uuid.uuid5(seed,name)).upper()+"}"
            pkg=lookup("w:Package")
            self.assertEqual(pkg.get("UpgradeCode"),old(family+"-Upgrade"))
            self.assertEqual(pkg.get("Name"),"LumeGlide v"+VERSION)
            self.assertEqual(lookup(".//w:MajorUpgrade").get("Schedule"),"afterInstallInitialize")
            self.assertEqual(lookup(".//w:Directory[@Id='INSTALLFOLDER']").get("Name"),family)
            self.assertEqual(lookup(".//w:Directory[@Id='RyoMenu']").get("Name"),visible)
            shortcuts=lookup(".//w:Component[@Id='Shortcuts']")
            self.assertEqual(shortcuts.get("Guid"),old("shortcuts-lumeglide"))
            self.assertNotEqual(shortcuts.get("Guid"),old("shortcuts"))
            native_file=lookup(".//w:File[@Source='"+str(payload/"LumeGlide.exe")+"']")
            if native_file is None:
                native_file=next(f for f in xml.findall(".//w:File",ns) if f.get("Source","").endswith("LumeGlide.exe"))
            for item in shortcuts.findall("w:Shortcut",ns):
                self.assertEqual(item.get("Target"),"[#"+native_file.get("Id")+"]")
                self.assertIsNone(item.get("Arguments"))
                self.assertEqual(item.get("Name"),visible)
                self.assertEqual(item.get("Description"),"LumeGlide v"+VERSION)
            self.assertEqual(len(shortcuts.findall("w:Shortcut",ns)),2)
            self.assertEqual(len(xml.findall(".//w:RemoveFile",ns)),0)
            self.assertEqual(shortcuts.find("w:RegistryValue",ns).get("Key"),installer_registry_key(VERSION))
            self.assertNotEqual(installer_family("0.4.1"),family)

    @unittest.skipUnless(sys.platform=="win32","Windows portable startup guard")
    def test_portable_migration_only_after_ui_ready(self):
        from unittest.mock import Mock, patch
        from brand_shortcuts import migrate_after_ready
        window=Mock();window.events.loaded.wait.return_value=True
        window.evaluate_js.return_value=False
        with patch("update_install.can_install",return_value=False),patch("update_install.portable_root",return_value=True),patch("brand_shortcuts.subprocess.run") as launch:
            self.assertFalse(migrate_after_ready(window,ROOT,VERSION,ROOT.parent/"fixture-profile",timeout=.01))
            launch.assert_not_called()
            window.evaluate_js.return_value=True;launch.return_value.returncode=0
            self.assertTrue(migrate_after_ready(window,ROOT,VERSION,ROOT.parent/"fixture-profile",timeout=1))
            launch.assert_called_once()
            args=launch.call_args.args[0]
            self.assertEqual(args[-4:],["-Root",str(ROOT),"-Version",VERSION])
        with patch("update_install.can_install",return_value=True),patch("brand_shortcuts.subprocess.run") as launch:
            self.assertFalse(migrate_after_ready(window,ROOT,VERSION,ROOT.parent/"fixture-profile"))
            launch.assert_not_called()

    @unittest.skipUnless(sys.platform=="win32","Windows native shortcut fixture")
    def test_portable_real_lnk_migration_no_override_and_idempotent(self):
        ps=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32/WindowsPowerShell/v1.0/powershell.exe"
        with tempfile.TemporaryDirectory(prefix="brand-lnk-fixture-") as tmp:
            base=Path(tmp);app=base/"portable";desktop=base/"desktop";programs=base/"programs"
            for folder in (app,desktop,programs):folder.mkdir()
            (programs/"RyoLume 0.4 Beta").mkdir()
            (programs/"RyoLume 0.4 Beta"/"other.txt").write_text("untouched")
            for name in ("runtime/pythonw.exe","runtime/python.exe","RyoLumeLauncher.pyw","bootstrap.pyw","PUBLIC-MANIFEST.json","Start RyoLume.cmd","version_info.py"):
                f=app/name;f.parent.mkdir(exist_ok=True,parents=True);f.write_text('APP_VERSION="'+VERSION+'"\n' if name=="version_info.py" else "fixture",encoding="utf8")
            create=base/"create.ps1"
            create.write_text(r'''param([string]$Root,[string]$Desk,[string]$Programs)
$s=New-Object -ComObject WScript.Shell
function Make($name,$target,$argsText){$l=$s.CreateShortcut($name);$l.TargetPath=$target;$l.Arguments=$argsText;$l.Description='custom metadata not altered';$l.Save()}
$p=Join-Path $Root 'runtime\pythonw.exe';$arg='-I -B "'+(Join-Path $Root 'RyoLumeLauncher.pyw')+'"'
Make (Join-Path $Desk 'RyoLume Beta.lnk') $p $arg
Make (Join-Path $Desk 'RyoLume.lnk') $p $arg
Make (Join-Path $Desk 'LumeGlide.lnk') $p $arg
Make (Join-Path $Desk 'My RyoLume.lnk') $p $arg
Make (Join-Path $Desk 'RyoLume 0.4 Beta.lnk') $p ($arg+' --custom')
Make (Join-Path $Programs 'RyoLume Beta.lnk') (Join-Path $Root 'Start RyoLume.cmd') ''
Make (Join-Path $Programs 'RyoLume.lnk') (Join-Path $Desk 'missing.exe') ''
Make (Join-Path $Programs 'RyoLume 0.4 Beta\RyoLume 0.4 Beta.lnk') $p $arg
''',encoding="ascii")
            run=lambda p,*args:subprocess.run([str(ps),"-NoProfile","-NonInteractive","-File",str(p),*map(str,args)],check=True,capture_output=True,timeout=25)
            run(create,"-Root",app,"-Desk",desktop,"-Programs",programs)
            paths=lambda:{str(p.relative_to(base)):hashlib.sha256(p.read_bytes()).hexdigest() for folder in (desktop,programs) for p in folder.rglob("*.lnk")}
            before=paths()
            script=ROOT/"tools/windows/migrate-brand-shortcuts.ps1"
            run(script,"-Root",app,"-Version",VERSION,"-Desktop",desktop,"-Programs",programs)
            actual=paths();mapping={str(Path(a)):str(Path(b)) for a,b in [("desktop/RyoLume Beta.lnk","desktop/LumeGlide Beta.lnk"),("programs/RyoLume Beta.lnk","programs/LumeGlide Beta.lnk"),("programs/RyoLume 0.4 Beta/RyoLume 0.4 Beta.lnk","programs/LumeGlide 0.4 Beta/LumeGlide 0.4 Beta.lnk")]}
            self.assertEqual(actual,{mapping.get(k,k):v for k,v in before.items()})
            self.assertEqual((programs/"RyoLume 0.4 Beta"/"other.txt").read_text(),"untouched")
            run(script,"-Root",app,"-Version",VERSION,"-Desktop",desktop,"-Programs",programs)
            self.assertEqual(actual,paths())

if __name__=="__main__":unittest.main()