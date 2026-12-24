import base64,io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from signature_assets import parse_signature,store_signature,read_signature,trace_raster_signature,import_theme
from config_store import ConfigStore
from desktop_shell import Bridge,html_content
from credential_store import InMemoryCredentialStore
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><g fill="none" stroke="#E889AD" stroke-width="4"><path d="M4 48 Q20 3 48 40 L92 18"/></g></svg>'
def fixture_theme():
    return {"format":"ryolume-theme-v1","name":"Private test theme","accent_color":"#E889AD","signature":parse_signature(SVG)}
class SignatureTests(unittest.TestCase):
    def test_safe_vector_and_rejected_active_content(self):
        self.assertEqual(len(parse_signature(SVG)["paths"]),1)
        for bad in [b'<svg viewBox="0 0 20 20"><script>1</script></svg>',b'<svg viewBox="0 0 20 20"><path d="M1 2L3 4" onclick="evil()"/></svg>',b'<svg viewBox="0 0 20 20"><image href="https://example.invalid"/></svg>',b'<svg viewBox="0 0 0 20"><path d="M1 2L3 4"/></svg>']:
            with self.assertRaises(Exception):parse_signature(bad)
    def test_raster_trace(self):
        im=Image.new("RGB",(200,110),"white");d=ImageDraw.Draw(im);d.line([(15,80),(45,25),(80,78),(115,30),(173,65)],fill="black",width=7)
        b=io.BytesIO();im.save(b,"PNG");r=trace_raster_signature(b.getvalue());self.assertTrue(1<=len(r["paths"])<=128);self.assertGreater(r["stroke"],1)
    def test_theme_persists_across_unbundled_upgrade(self):
        with tempfile.TemporaryDirectory() as td:
            theme=fixture_theme()
            with patch("signature_assets.bundled_theme",return_value=theme):
                b=Bridge(data_dir=td,credential_backend=InMemoryCredentialStore())
            cfg=b._config_store.load();ident=cfg["appearance"]["signature_id"]
            self.assertEqual(cfg["appearance"]["accent_color"],"#E889AD")
            from version_info import APP_VERSION
            self.assertEqual(cfg["update_channel"],"beta" if APP_VERSION.endswith("beta") else "stable")
            self.assertEqual(read_signature(td,ident),theme["signature"])
            content=html_content(cfg["appearance"],td)
            self.assertIn('aria-label="RyoLume personal signature"',content);self.assertIn("M4 48 Q20 3 48 40 L92 18",content)
            self.assertIn('class="titlebar-brand">RyoLume',content)
            with patch("signature_assets.bundled_theme",return_value=None):
                nextb=Bridge(data_dir=td,credential_backend=InMemoryCredentialStore())
            self.assertEqual(nextb._config["appearance"]["signature_id"],ident)
            self.assertEqual(nextb._config["appearance"]["accent_color"],"#E889AD")
    def test_existing_profile_not_overwritten_by_bundled_theme(self):
        with tempfile.TemporaryDirectory() as td:
            store=ConfigStore(Path(td)/"settings.json");cfg=store.load();cfg["appearance"]["accent_color"]="#2446A8";store.save(cfg)
            with patch("signature_assets.bundled_theme",return_value=fixture_theme()):
                b=Bridge(data_dir=td,credential_backend=InMemoryCredentialStore())
            self.assertEqual(b._config["appearance"]["accent_color"],"#2446A8")
            self.assertEqual(b._config["appearance"]["signature_id"],"")
    def test_explicit_one_time_private_theme_applied_once(self):
        with tempfile.TemporaryDirectory() as td:
            profile=Path(td)/"profile";preset=Path(td)/"theme.json";preset.write_text(json.dumps(fixture_theme()),encoding="utf8")
            store=ConfigStore(profile/"settings.json");cfg=store.load();cfg["appearance"]["nickname"]="keep me";store.save(cfg)
            with patch.dict(os.environ,{"RYOLUME_PERSONAL_THEME_ONCE":str(preset)}):
                b=Bridge(data_dir=profile,credential_backend=InMemoryCredentialStore());self.assertEqual(b._config["appearance"]["nickname"],"keep me")
                cfg=b._config_store.load();self.assertEqual(cfg["appearance"]["accent_color"],"#E889AD");cfg["appearance"]["accent_color"]="#2446A8";b._config_store.save(cfg)
                other=Bridge(data_dir=profile,credential_backend=InMemoryCredentialStore());self.assertEqual(other._config["appearance"]["accent_color"],"#2446A8")

    def test_isolated_selfcheck_skips_private_seed(self):
        with tempfile.TemporaryDirectory() as td:
            with patch("signature_assets.bundled_theme",return_value=fixture_theme()):
                b=Bridge(data_dir=td,credential_backend=InMemoryCredentialStore(),seed_bundle=False)
            self.assertEqual(b._config["appearance"]["signature_id"],"")
