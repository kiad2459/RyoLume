import copy, json, tempfile, time, unittest
from pathlib import Path
from config_store import (CONFIG_VERSION, ConfigError, ConfigStore, default_config,
                          normalize_config, normalize_provider)

class ConfigStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
    def test_plan_email_label_is_migrated_to_nonidentifying_account_code(self):
        import tempfile,json
        from pathlib import Path
        from config_store import ConfigStore,default_config
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"settings.json";cfg=default_config()
            pid="plan-"+"a"*32
            cfg["providers"]=[dict(id=pid,name="ChatGPT · fixture@example.test",kind="chatgpt_plan",base_url="https://api.openai.com/v1",credential_mode="none",models=["model-a"],selected_model="model-a")]
            cfg["selected_provider"]=pid
            p.write_text(json.dumps(cfg),encoding="utf-8")
            out=ConfigStore(p).load()
            self.assertEqual(out["selected_provider"],pid)
            self.assertEqual(out["providers"][0]["name"],"ChatGPT · Account AAAAAAAA")
            self.assertNotIn("fixture@example.test",p.read_text("utf-8"))

    def test_favorites_roundtrip_and_removed_models(self):
        store=ConfigStore(self.root/"settings.json")
        cfg=default_config()
        cfg["providers"]=[dict(id="p-a",name="Local",kind="ollama",base_url="http://127.0.0.1:11434/v1",credential_mode="none",models=["a","b"],selected_model="a")]
        cfg["favorite_models"]=[["p-a","b"],["p-a","b"],["p-a","unknown"],["missing","b"],{"invalid":True}]
        store.save(cfg)
        saved=store.load()
        self.assertEqual(saved["favorite_models"],[["p-a","b"]])
        saved["providers"][0]["models"]=["a"]
        store.save(saved)
        self.assertEqual(store.load()["favorite_models"],[])

    def test_accent_color_roundtrip_and_invalid_input(self):
        store=ConfigStore(self.root/"settings.json")
        cfg=store.load();self.assertEqual(cfg["appearance"]["accent_color"],"#6B5BA8")
        cfg["appearance"]["accent_color"]="#147d7f"
        store.save(cfg);self.assertEqual(store.load()["appearance"]["accent_color"],"#147D7F")
        cfg["appearance"]["accent_color"]="red;position:fixed"
        store.save(cfg);self.assertEqual(store.load()["appearance"]["accent_color"],"#6B5BA8")

    def test_defaults_and_roundtrip(self):
        s=ConfigStore(self.root/"settings.json")
        cfg=s.load();self.assertEqual(cfg["schema_version"],CONFIG_VERSION)
        self.assertEqual([p["kind"] for p in cfg["providers"]],[])
        cfg["appearance"]={"theme":"dark","font_size":18,"density":"comfortable","sidebar_visible":True}
        saved=s.save(cfg);again=s.load()
        self.assertEqual(again["appearance"],saved["appearance"])
    def test_default_personal_workspace_is_not_profile_root(self):
        from desktop_shell import Bridge
        from credential_store import InMemoryCredentialStore
        profile=self.root/"new-profile"
        bridge=Bridge(profile,credential_backend=InMemoryCredentialStore())
        self.assertEqual(bridge.initial()["config"]["workspaces"],[])
        bridge.ensure_personal_workspace()
        initial=bridge.initial()
        self.assertEqual(len(initial["config"]["workspaces"]),1)
        path=Path(initial["workspace"])
        self.assertEqual(path.resolve().parent,profile.resolve())
        self.assertEqual(path.name,"personal-workspace")
        bridge.ensure_personal_workspace()
        self.assertEqual(len(bridge.initial()["config"]["workspaces"]),1)
    def test_release_notice_per_version_persists(self):
        from desktop_shell import Bridge
        from credential_store import InMemoryCredentialStore
        from unittest.mock import patch
        profile=self.root/"profile"
        bridge=Bridge(profile,credential_backend=InMemoryCredentialStore())
        version=bridge.initial()["app_version"]
        self.assertEqual(bridge.release_notice()["version"],version)
        self.assertTrue(bridge.dismiss_release_notice()["ok"])
        other=Bridge(profile,credential_backend=InMemoryCredentialStore())
        self.assertIsNone(other.release_notice())
        with patch("desktop_shell.APP_VERSION","999.0.0"):
            self.assertEqual(other.release_notice()["version"],"999.0.0")
    def test_update_channel_defaults_persists_and_validates(self):
        s=ConfigStore(self.root/"settings.json")
        self.assertEqual(s.load()["update_channel"],"stable")
        c=s.load();c["update_channel"]="beta";s.save(c)
        self.assertEqual(s.load()["update_channel"],"beta")
        self.assertEqual(normalize_config({"update_channel":["beta"]})["update_channel"],"stable")
    def test_v01_legacy_migration_sanitizes_and_drops_secret(self):
        workspace=self.root/"project";workspace.mkdir()
        raw={"base":"http://127.0.0.1:11434/v1","model":"local-test","key":"SUPER_SECRET","api_key":"ALSO_SECRET",
             "workspace":str(workspace),"mode":"只读规划","remote":True}
        cfg=normalize_config(raw)
        self.assertEqual(cfg["schema_version"],CONFIG_VERSION)
        self.assertEqual(cfg["providers"][0]["kind"],"ollama")
        self.assertEqual(cfg["providers"][0]["selected_model"],"local-test")
        self.assertEqual(cfg["permissions"]["default_mode"],"只读规划")
        self.assertIn(str(workspace).lower(),cfg["workspaces"])
        self.assertNotIn("SUPER_SECRET",json.dumps(cfg,ensure_ascii=False))
        self.assertNotIn("ALSO_SECRET",json.dumps(cfg,ensure_ascii=False))
    def test_grouped_v1_defaults_and_bounds(self):
        raw={"general":{"startup":"resume_last","max_tool_calls":999},
             "appearance":{"theme":"dark","font_size":99},
             "permissions":{"default_mode":"unknown"}}
        cfg=normalize_config(raw)
        self.assertEqual(cfg["schema_version"],2)
        self.assertEqual(cfg["general"]["startup"],"resume_last")
        self.assertEqual(cfg["general"]["max_tool_calls"],30)
        self.assertEqual(cfg["appearance"],{"theme":"dark","font_size":18,"density":"comfortable","sidebar_visible":True,"accent_color":"#6B5BA8","signature_id":"","signature_startup":True,"signature_sidebar":True,"signature_animate":True,"signature_flow":True,"background_mode":"default","backgrounds":{},"material":50,"native_acrylic":True,"glass_scope":"layered","optical_profile":"auto","optical_target":0,"font_contrast":72,"background_shade":25,"glass_blur":50,"glass_refraction":70,"background_rendering":False,"background_fit":"cover","background_x":50,"background_y":50,"nickname":""})
        self.assertEqual(cfg["permissions"]["default_mode"],"严格确认")
        self.assertEqual(len(cfg["providers"]),0)
    def test_new_language_density_and_sidebar_fields_are_validated(self):
        cfg=normalize_config({"general":{"language":"en"},"appearance":{"theme":"light","font_size":15,"density":"compact","sidebar_visible":False}})
        self.assertEqual(cfg["general"]["language"],"en")
        self.assertEqual(cfg["appearance"]["density"],"compact");self.assertFalse(cfg["appearance"]["sidebar_visible"])
        bad=normalize_config({"general":{"language":"xx-INVALID"},"appearance":{"density":"tiny","sidebar_visible":"no"}})
        self.assertEqual(bad["general"]["language"],"zh-CN");self.assertEqual(bad["appearance"]["density"],"comfortable");self.assertTrue(bad["appearance"]["sidebar_visible"])
        legacy=normalize_config({"schema_version":2,"general":{"startup":"new_chat"},"appearance":{"theme":"dark"}})
        self.assertEqual(legacy["general"]["language"],"zh-CN");self.assertEqual(legacy["appearance"]["density"],"comfortable");self.assertTrue(legacy["appearance"]["sidebar_visible"])
    def test_corrupt_json_is_preserved_and_defaults_return(self):
        path=self.root/"settings.json";raw=b"{not valid json"
        path.write_bytes(raw);s=ConfigStore(path);cfg=s.load()
        self.assertEqual(cfg["schema_version"],2);self.assertTrue(s.load_warning)
        backups=list(self.root.glob("settings.invalid-*.json"))
        self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),raw)
    def test_future_schema_is_not_rewritten_or_interpreted(self):
        path=self.root/"settings.json"
        raw={"schema_version":999,"providers":[{"id":"future","kind":"custom","base_url":"https://example.com/v1"}]}
        path.write_text(json.dumps(raw),encoding="utf-8");s=ConfigStore(path);cfg=s.load()
        self.assertEqual(cfg["schema_version"],2);self.assertTrue(s.load_warning)
        self.assertTrue(any(p.name.startswith("settings.invalid-") for p in self.root.iterdir()))
        self.assertNotIn("future",[p["id"] for p in cfg["providers"]])
    def test_provider_validation_and_secret_field_filter(self):
        rec=normalize_provider({"id":"valid-id","kind":"custom","name":"My API","base_url":"https://example.com/v1/",
                                "credential_mode":"windows","api_key":"SHOULD_NOT_APPEAR","key":"ALSO_NOT",
                                "max_output_tokens":999999,"request_timeout":1})
        self.assertEqual(rec["base_url"],"https://example.com/v1")
        self.assertNotIn("api_key",rec);self.assertNotIn("key",rec)
        self.assertEqual(rec["max_output_tokens"],65536);self.assertEqual(rec["request_timeout"],5)
        with self.assertRaises(ConfigError):normalize_provider({"kind":"custom","base_url":"http://example.com/v1"})
        with self.assertRaises(ConfigError):normalize_provider({"kind":"custom","base_url":"file:///tmp"})
        with self.assertRaises(ConfigError):normalize_provider({"kind":"unknown","base_url":"https://example.com"})
    def test_reset_restores_defaults(self):
        s=ConfigStore(self.root/"settings.json");cfg=default_config();cfg["appearance"]["font_size"]=17;s.save(cfg)
        self.assertEqual(s.reset()["appearance"]["font_size"],16)
        self.assertEqual(s.load(),default_config())

if __name__=="__main__":unittest.main(verbosity=2)
