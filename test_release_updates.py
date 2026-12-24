import hashlib,io,tempfile,unittest,json,copy
from unittest.mock import patch
from urllib.error import HTTPError
from pathlib import Path
from release_updates import UpdateService,UpdateError,choose_release,fixture_release,fixture_channels,version_key,fetch_releases,API,FEED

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
    def test_legacy_seven_cannot_offer_an_alias_as_a_full_update(self):
        from release_updates import choose_release,is_legacy_bridge
        alias={"tag_name":"v0.4.2-beta.7","prerelease":True,"draft":False,
               "body":"<!-- ryolume-legacy-bridge: v0.4.2.00beta -->","assets":[]}
        real=dict(alias,tag_name="v0.4.2.00beta",body="Public beta")
        self.assertTrue(is_legacy_bridge(alias))
        self.assertEqual(choose_release([alias],"0.4.1",True,True)["status"],"current")
        self.assertEqual(choose_release([alias,real],"0.4.1",True,True)["version"],"0.4.2.00beta")
        self.assertEqual(choose_release([alias,real],"0.4.2.02beta",True,True)["status"],"current")
        self.assertFalse(is_legacy_bridge(dict(alias,body="Release")))
        self.assertFalse(is_legacy_bridge(dict(alias,tag_name="v0.4.2-beta.8")))
        self.assertFalse(is_legacy_bridge(dict(alias,prerelease=False)))

    def test_legacy_migration_alias_does_not_repeat_update(self):
        real=fixture_channels()[1]
        old_tag=real["tag_name"]
        real["tag_name"]="v0.4.1.02beta"
        asset=real["assets"][0]
        asset["name"]="RyoLume-v0.4.1.02beta-Windows-x64.msi"
        asset["browser_download_url"]=asset["browser_download_url"].replace(old_tag,real["tag_name"])
        alias=copy.deepcopy(real)
        alias["tag_name"]="v0.4.2-beta.2"
        alias["body"]="<!-- ryolume-legacy-bridge: v0.4.1.02beta -->"
        self.assertEqual(choose_release([alias,real],"0.4.1",True,True)["version"],"0.4.1.02beta")
        self.assertEqual(choose_release([alias,real],"0.4.1.02beta")["status"],"current")
        alias["body"]="Real release"
        self.assertEqual(choose_release([alias,real],"0.4.1.02beta")["version"],"0.4.2-beta.2")

    def test_anonymous_rate_limit_falls_back_to_public_release_feed(self):
        calls=[]
        def opener(url):
            calls.append(url)
            if url==API:raise HTTPError(API,403,"rate limited",{"X-RateLimit-Remaining":"0"},None)
            self.assertEqual(url,FEED)
            return io.BytesIO(json.dumps(fixture_channels()).encode())
        with patch("release_updates.open_public",side_effect=opener):
            releases=fetch_releases()
        self.assertCountEqual(calls,[API,FEED])
        self.assertEqual(choose_release(releases,"0.4.1",True,True)["version"],"999.0.0.01beta")

    def test_cross_source_latest_for_very_old_and_recent_beta(self):
        old=fixture_channels()
        live=copy.deepcopy(old)
        def retag(r,version):
            oldtag=r["tag_name"];tag="v"+version;r["tag_name"]=tag
            for asset in r["assets"]:
                asset["name"]=asset["name"].replace(oldtag,tag)
                asset["browser_download_url"]=asset["browser_download_url"].replace(oldtag,tag)
        retag(old[1],"0.4.1.05beta")
        retag(live[1],"0.4.1.06beta")
        with patch("release_updates._read_release_list",side_effect=lambda url:live if url==API else old):
            combined=fetch_releases()
        for cur in ("0.0.1","0.4.1","0.4.1.05beta"):
            selected=choose_release(combined,cur,True,True)
            self.assertEqual(selected["version"],"0.4.1.06beta")
        # A fresh raw mirror may contain a newer release than a cached API list.
        with patch("release_updates._read_release_list",side_effect=lambda url:old if url==API else live):
            self.assertEqual(choose_release(fetch_releases(),"0.4.1",True,True)["version"],"0.4.1.06beta")

    def test_both_public_sources_fail_preserves_rate_limit(self):
        def opener(url):
            if url==API:raise HTTPError(API,403,"rate limited",{"X-RateLimit-Remaining":"0"},None)
            raise OSError("offline")
        with patch("release_updates.open_public",side_effect=opener):
            with self.assertRaises(HTTPError):fetch_releases()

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
            self.assertEqual(service.progress(),{"active":False,"received":4,"total":4})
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
