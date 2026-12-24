import hashlib,json,os,subprocess,tempfile,unittest
from pathlib import Path
from update_install import build_request,sha,can_install
from release_updates import UpdateService,fixture_channels
import io
class UpdateInstallTests(unittest.TestCase):
    def test_request_payload_integrity_and_version(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src=root/"source.msi";src.write_bytes(b"fixture installer bytes, never executed")
            stage=root/"stage";stage.mkdir()
            request=build_request(stage,src,sha(src),"0.4.2.01beta","0.4.2.00beta",root,os.getpid())
            self.assertEqual(request["registry"],"Software\\RyoLume\\Beta0.4")
            self.assertEqual(sha(stage/"payload.msi"),sha(src))
            with self.assertRaises(ValueError):build_request(stage,src,"0"*64,"0.4.2.01beta","0.4.2.00beta",root,os.getpid())
            with self.assertRaises(ValueError):build_request(stage,src,sha(src),"0.4.1","0.4.2.00beta",root,os.getpid())
    def test_only_matching_selected_verified_asset(self):
        with tempfile.TemporaryDirectory() as td:
            service=UpdateService("0.4.2.01beta",td,fetcher=fixture_channels,opener=lambda _:io.BytesIO(b"test"))
            s=service.check(channel="beta");service.download(s["version"],"beta")
            self.assertIsNotNone(service.verified_installer(s["version"],"beta"))
            self.assertIsNone(service.verified_installer(s["version"],"stable"))
            service.downloaded.write_bytes(b"tampered")
            self.assertIsNone(service.verified_installer(s["version"],"beta"))
    @unittest.skipUnless(os.name=="nt","Windows worker check only")
    def test_actual_worker_preflight_never_executes_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);source=root/"src.msi";source.write_bytes(b"synthetic fixture, not an MSI")
            stage=root/"stage";stage.mkdir()
            r=build_request(stage,source,sha(source),"0.4.2.01beta","0.4.2.00beta",root,os.getpid())
            worker=Path(__file__).parent/"tools"/"windows"/"install-update-and-restart.ps1"
            pwsh=Path(os.environ["SystemRoot"])/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
            proc=subprocess.run([str(pwsh),"-NoProfile","-NonInteractive","-File",str(worker),"-RequestPath",str(stage/"request.json"),"-CheckOnly"],capture_output=True,timeout=20)
            self.assertEqual(proc.returncode,0,(proc.stdout,proc.stderr,(stage/"done.json").read_text("utf-8-sig") if (stage/"done.json").exists() else ""))
            ready=json.loads((stage/"ready.json").read_text("utf-8-sig"))
            self.assertEqual(ready,{"status":"ready","nonce":r["nonce"],"checkOnly":True})
            self.assertFalse((stage/"msi.log").exists())
            self.assertFalse((stage/"done.json").exists())
