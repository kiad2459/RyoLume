import hashlib,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from config_store import provider_key_page
from optical_runtime import verified_helper
from desktop_shell import Bridge,html_content
from credential_store import InMemoryCredentialStore

class AppearanceDeltaTests(unittest.TestCase):
    def test_persistence_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            b=Bridge(tmp,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
            result=b.save_preferences({"appearance":{"theme":"dark","material":0,"glass_blur":100,"glass_refraction":100,"glass_scope":"uniform","native_acrylic":False,"optical_target":60}})
            self.assertTrue(result["ok"])
            again=Bridge(tmp,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
            ap=again._config["appearance"]
            self.assertEqual([ap[x] for x in ("theme","material","glass_blur","glass_refraction","glass_scope","native_acrylic","optical_target")],["dark",0,100,100,"uniform",False,60])
            html=html_content(ap,tmp)
            self.assertIn('data-theme="dark" data-initial-accent=',html)
            self.assertIn('--startup-alpha:0.0;',html)
            self.assertNotIn('__INITIAL_RESOLVED_THEME__',html)
    def test_native_glass_reapplies_on_force_and_rejects_stale(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            b=Bridge(tmp,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
            b._window=SimpleNamespace(native=SimpleNamespace(Handle=SimpleNamespace(ToInt64=lambda:123)))
            with patch("desktop_shell.sys.platform","win32"),patch("native_glass.apply_native_material",return_value={"mode":"acrylic"}) as apply:
                self.assertEqual(b.native_glass_preview("default",0,50,True,1,False),{"mode":"acrylic"})
                self.assertEqual(b.native_glass_preview("default",0,50,True,2,False),{"mode":"acrylic"})
                self.assertEqual(apply.call_count,1)
                self.assertEqual(b.native_glass_preview("default",0,90,True,3,False,True),{"mode":"acrylic"})
                self.assertEqual(apply.call_count,2)
                self.assertEqual(b.native_glass_preview("default",0,0,False,2,False,True),{"mode":"stale"})
                self.assertEqual(apply.call_count,2)
    def test_key_route_allowlist(self):
        self.assertEqual(provider_key_page("deepseek","https://api.deepseek.com/v1"),"https://platform.deepseek.com/api_keys")
        self.assertEqual(provider_key_page("kimi","https://api.moonshot.cn/v1"),"https://platform.kimi.com/console/api-keys")
        self.assertEqual(provider_key_page("openai_compatible","https://api.openai.com/v1"),"https://platform.openai.com/api-keys")
        for endpoint in ("https://api.deepseek.com.evil.test","https://api.deepseek.com@evil.test","http://api.deepseek.com","https://api.deepseek.com:1234","file:///foo"):
            self.assertEqual(provider_key_page("deepseek",endpoint),"")
        self.assertEqual(provider_key_page("ollama","https://api.deepseek.com"),"")
        with tempfile.TemporaryDirectory() as tmp:
            b=Bridge(tmp,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
            with patch("webbrowser.open",return_value=True) as op:
                self.assertFalse(b.open_provider_key_page("deepseek","https://evil.test")["ok"]);op.assert_not_called()
                self.assertTrue(b.open_provider_key_page("deepseek","https://api.deepseek.com")["ok"])
                op.assert_called_once_with("https://platform.deepseek.com/api_keys")
    def test_installed_helper_manifest_no_env(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{},clear=True):
            root=Path(tmp);d=root/"native"/"glass-runtime";d.mkdir(parents=True)
            exe=d/"RyoLumeNativeGlass.exe";exe.write_bytes(b"fixture")
            manifest=d/"RYOLUME-GLASS-MANIFEST.json";manifest.write_text(json.dumps({exe.name:hashlib.sha256(exe.read_bytes()).hexdigest()}))
            pin=d.parent/"glass-runtime.sha256";pin.write_text(hashlib.sha256(manifest.read_bytes()).hexdigest())
            self.assertEqual(verified_helper(root),exe.resolve())
            exe.write_bytes(b"changed");self.assertIsNone(verified_helper(root))
