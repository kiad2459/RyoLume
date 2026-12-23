import hashlib,io,tempfile,unittest
from pathlib import Path
from release_updates import UpdateService,UpdateError,choose_release,fixture_release,fixture_channels,version_key

class ReleaseUpdatesTests(unittest.TestCase):
    def test_semver(self):
        self.assertLess(version_key("0.4.0-preview.1"),version_key("0.4.0"))
        self.assertLess(version_key("0.4.1"),version_key("0.4.10"))
        self.assertLess(version_key("0.4.1-alpha.2"),version_key("0.4.1-alpha.10"))
        self.assertIsNone(version_key("0.4.1/../../private"))
    def test_drafts_and_untrusted_asset(self):
        r=fixture_release();r[0]["draft"]=True
        self.assertEqual(choose_release(r,"0.4.1")["status"],"current")
        r=fixture_release();r[0]["assets"][0]["browser_download_url"]="https://evil.example/update.msi"
        self.assertIsNone(choose_release(r,"0.4.1")["asset"])
    def test_preview_channel_and_missing_digest(self):
        r=fixture_release();r[0]["prerelease"]=True
        self.assertEqual(choose_release(r,"0.4.1",False)["status"],"current")
        r[0]["assets"][0]["digest"]=None
        self.assertIsNone(choose_release(r,"0.4.1")["asset"]["sha256"])
    def test_check_cache(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            service=UpdateService("0.4.1",d,lambda:(calls.append(1),fixture_release())[1])
            self.assertEqual(service.check()["version"],"999.0.0")
            service.check();service.check(True)
            self.assertEqual(len(calls),1)
    def test_channel_switch_cached_metadata_and_download_guard(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            service=UpdateService("0.4.1",d,lambda:(calls.append(1),fixture_channels())[1],lambda _:io.BytesIO(b"test"))
            result=service.check()
            self.assertEqual(result["version"],"999.0.0")
            self.assertEqual(result["channels"]["stable"]["version"],"999.0.0")
            self.assertEqual(result["channels"]["beta"]["version"],"999.0.0.01beta")
            self.assertEqual(service.check(channel="beta")["version"],"999.0.0.01beta")
            self.assertEqual(len(calls),1)
            with self.assertRaises(UpdateError):service.download("999.0.0.01beta")
            self.assertEqual(service.check(channel="stable")["version"],"999.0.0")
            with self.assertRaises(UpdateError):service.download("999.0.0.01beta","beta")
            self.assertFalse(list(Path(d).iterdir()))
    def test_beta_selection_does_not_fall_back_to_stable(self):
        with tempfile.TemporaryDirectory() as d:
            service=UpdateService("0.4.1",d,fixture_release)
            s=service.check(channel="beta")
            self.assertEqual(s["status"],"current")
            self.assertEqual(s["channels"]["stable"]["version"],"999.0.0")
    def test_real_verified_file_and_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            service=UpdateService("0.4.1",d,fixture_release,lambda _:io.BytesIO(b"test"))
            service.check();result=service.download("999.0.0")
            self.assertEqual((Path(d)/result["name"]).read_bytes(),b"test")
            self.assertEqual(service.download("999.0.0"),result)
    def test_mismatch_cleanup_and_wrong_version(self):
        with tempfile.TemporaryDirectory() as d:
            service=UpdateService("0.4.1",d,fixture_release,lambda _:io.BytesIO(b"evil"))
            service.check()
            with self.assertRaises(UpdateError):service.download("0.4.2")
            with self.assertRaises(UpdateError):service.download("999.0.0")
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_no_auto_download_and_network_failure(self):
        with tempfile.TemporaryDirectory() as d:
            def fail():raise OSError("offline")
            service=UpdateService("0.4.1",d,fail)
            self.assertEqual(service.check()["status"],"error")
            self.assertEqual(list(Path(d).iterdir()),[])
