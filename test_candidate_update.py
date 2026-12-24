import io
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError

from release_updates import UpdateError, UpdateService, choose_release, fixture_release, version_key

TARGET = "0.4.1.01beta"
FOLLOW = "0.4.1.02beta"


def tagged(version, prefix="v"):
    r = fixture_release()[0]
    r["tag_name"] = prefix + version
    asset = r["assets"][0]
    asset["name"] = asset["name"].replace("999.0.0", version)
    asset["browser_download_url"] = asset["browser_download_url"].replace("/v999.0.0/", "/" + r["tag_name"] + "/").replace("999.0.0", version)
    return r


class CandidateVersionTests(unittest.TestCase):
    def test_version_order_legacy_and_extended(self):
        sequence = ["0.4.0-preview.1", "0.4.1-beta.3", "0.4.1", "0.4.1.5.00beta",
                    "0.4.1.5.00release","0.4.1.1.01beat","0.4.1.1.01release","V" + TARGET,
                    "0.4.1.01rc","0.4.1.01release",FOLLOW,"0.4.2","1.0.0"]
        keys = list(map(version_key, sequence))
        self.assertNotIn(None, keys)
        self.assertEqual(sorted(set(keys)), keys)
        self.assertEqual(version_key("v" + TARGET), version_key("V" + TARGET))
        for tag in ["1.1.1.1", "0.4.1.1.1beat", "0.4.1.1.01Beta/xx", "0.4.1.1.01release ", "1.2.３", "1.1.1%00"]:
            self.assertIsNone(version_key(tag))

    def test_stable_and_provisional_channel(self):
        stable = choose_release([tagged(FOLLOW),tagged(TARGET,"V"),tagged("0.4.1")],"0.4.1",False)
        self.assertEqual(stable["status"],"current")
        result = choose_release([tagged(TARGET,"V")],"0.4.1")
        self.assertEqual(result["version"],TARGET)
        self.assertTrue(result["prerelease"])
        self.assertEqual(result["asset"]["size"],4)
        result = choose_release([tagged(FOLLOW),tagged(TARGET)],TARGET)
        self.assertEqual(result["version"],FOLLOW)
        self.assertTrue(result["prerelease"])
        self.assertEqual(choose_release([tagged(TARGET)],FOLLOW)["status"],"current")

    def test_installer_sequence_is_independent_and_strict(self):
        from release_version import installer_version
        self.assertEqual(installer_version("0.4.1"), "0.4.2")
        self.assertEqual(installer_version(TARGET), "0.4.3")
        self.assertEqual(installer_version(FOLLOW),"0.4.4")
        self.assertEqual(installer_version("0.4.1.03beta"),"0.4.5")
        self.assertEqual(installer_version("0.4.1.04beta"),"0.4.6")
        self.assertEqual(installer_version("0.4.1.05beta"),"0.4.7")
        self.assertEqual(installer_version("0.4.1.06beta"),"0.4.8")
        self.assertEqual(installer_version("0.4.1.07beta"),"0.4.9")
        self.assertEqual(installer_version("0.4.2.00beta"),"0.4.10")
        self.assertEqual(installer_version("0.4.2.01beta"),"0.4.11")
        self.assertEqual(installer_version("0.4.2.02beta"),"0.4.12")
        self.assertEqual(installer_version("0.4.2.03beta"),"0.4.13")
        self.assertEqual(installer_version("0.4.2.04beta"),"0.4.14")
        self.assertEqual(installer_version("0.4.2.05beta"),"0.4.15")
        self.assertEqual(installer_version("0.4.2.06beta"),"0.4.16")
        self.assertEqual(installer_version("0.4.2.07beta"),"0.4.17")
        self.assertEqual(installer_version("0.4.2.08beta"),"0.4.18")
        with self.assertRaises(ValueError):
            installer_version("0.4.2.09beta")
        with self.assertRaises(ValueError):
            installer_version("0.4.1.08beta")

    def test_stable_and_beta_installer_and_profile_identity_differ(self):
        from release_version import installer_family,installer_registry_key,installer_version
        from platform_adapter import Platform
        from unittest.mock import patch
        self.assertEqual(installer_family("0.4.1"),installer_family("0.4.1.00release"))
        self.assertNotEqual(installer_family("0.4.1.00release"),installer_family(TARGET))
        self.assertNotEqual(installer_registry_key("0.4.1"),installer_registry_key(TARGET))
        self.assertEqual(installer_version("0.4.1.00release"),"0.4.3")
        with patch.dict("os.environ",{"PLUME_DATA_DIR":""}):
            self.assertNotEqual(Platform("win32").profile(),Platform("win32").profile(beta=True))
            self.assertEqual(Platform("win32").profile(beta=True).name,"RyoLumeBeta")
    def test_reject_conflicting_duplicate_artifacts(self):
        release = tagged(TARGET)
        release["assets"].append(dict(release["assets"][0],digest="sha256:"+"0"*64))
        self.assertIsNone(choose_release([release],"0.4.1")["asset"])

    def test_recheck_downloaded_file_and_never_remove_a_replacement(self):
        with tempfile.TemporaryDirectory() as d:
            s = UpdateService("0.4.1",d,fixture_release,lambda _:io.BytesIO(b"test"))
            s.check()
            s.download("999.0.0")
            self.assertEqual(Path(d),s.verified_folder())
            changed = s.downloaded
            changed.write_bytes(b"data")
            self.assertIsNone(s.verified_folder())
            self.assertEqual(changed.read_bytes(),b"data")
            with self.assertRaises(UpdateError):s.download("999.0.0")

    def test_interrupted_download_is_clean_and_can_resume_by_user(self):
        with tempfile.TemporaryDirectory() as d:
            started=threading.Event()
            resume=threading.Event()
            class Slow(io.BytesIO):
                def read1(self,n):
                    started.set()
                    resume.wait(4)
                    return super().read(n)
            s=UpdateService("0.4.1",d,fixture_release,lambda _:Slow(b"test"))
            s.check()
            errors=[]
            def run():
                try:s.download("999.0.0")
                except UpdateError as exc:errors.append(str(exc))
            writer=threading.Thread(target=run)
            writer.start()
            try:
                self.assertTrue(started.wait(3))
                self.assertTrue(s.cancel())
            finally:
                resume.set()
                writer.join(5)
            self.assertTrue(errors)
            self.assertEqual(list(Path(d).iterdir()),[])
            self.assertFalse(s.cancel())
            self.assertTrue(s.download("999.0.0")["ok"])

    def test_response_snapshot_is_not_mutable(self):
        with tempfile.TemporaryDirectory() as d:
            s=UpdateService("0.4.1",d,fixture_release,lambda _:io.BytesIO(b"test"))
            returned=s.check()
            returned["asset"]["name"]="../renamed.msi"
            self.assertNotEqual(s.check()["asset"]["name"],"../renamed.msi")

    def test_windows_adapters_fail_closed_off_platform(self):
        from platform_adapter import Platform
        for system in ("linux","darwin","unknown"):
            p=Platform(system)
            self.assertFalse(p.supports_installer)
            self.assertFalse(p.supports_powershell)
            with self.assertRaises(OSError):p.shell_command("Write-Output hi",Path("."))
            with self.assertRaises(OSError):p.open_local(Path("README.md"))

    def test_github_rate_limit_suppresses_manual_retries_until_reset(self):
        attempts=[]
        def limited():
            attempts.append(1)
            raise HTTPError("https://api.github.com",403,"limit",{"Retry-After":"120"},None)
        clock=[100]
        s=UpdateService("0.4.1",".",limited,clock=lambda:clock[0])
        self.assertEqual(s.check()["reason"],"rate_limit")
        clock[0]+=60
        s.check(True)
        self.assertEqual(len(attempts),1)
        clock[0]+=61
        s.check(True)
        self.assertEqual(len(attempts),2)
