import base64,io,tempfile,unittest
from pathlib import Path
from PIL import Image
from appearance_assets import normalize_preferences,import_image,read_image,cleanup
from config_store import default_config
class AppearanceTests(unittest.TestCase):
    def image(self,color):
        data=io.BytesIO();Image.new("RGB",(30,15),color).save(data,"PNG")
        return base64.b64encode(data.getvalue()).decode()
    def test_local_image_import_persists_and_hash_validates(self):
        with tempfile.TemporaryDirectory() as d:
            result=import_image(d,self.image("#613E98"))
            self.assertEqual(read_image(d,result["id"]),result["uri"])
            self.assertTrue(result["palette"][0].startswith("#"))
            self.assertEqual(import_image(d,self.image("#613E98"))["id"],result["id"])
            self.assertEqual(read_image(d,"../secret"),"")
            self.assertNotIn(str(d),result["uri"])
            path=Path(d)/"appearance-images"/(result["id"]+".jpg")
            path.write_bytes(b"tampered")
            self.assertEqual(read_image(d,result["id"]),"")
    def test_cleanup_respects_active_images(self):
        with tempfile.TemporaryDirectory() as d:
            a=import_image(d,self.image("#112244"))["id"]
            b=import_image(d,self.image("#22AA44"))["id"]
            cleanup(d,[a]);self.assertTrue(read_image(d,a));self.assertFalse(read_image(d,b))
    def test_preferences_preserve_defaults_and_bound_continuous_material(self):
        d=default_config()["appearance"];self.assertEqual(d["material"],100)
        for n in (0,1,28,50,74,99,100):
            self.assertEqual(normalize_preferences({"material":n})["material"],n)
        self.assertEqual(normalize_preferences({"material":-1})["material"],0)
        self.assertEqual(normalize_preferences({"material":1000})["material"],100)
        self.assertEqual(normalize_preferences({"backgrounds":{"main":"../x"},"nickname":"a\\nb"})["backgrounds"],{})
    def test_solid_default_does_not_reset_existing_glass(self):
        fresh=default_config()["appearance"]
        self.assertEqual((fresh["material"],fresh["native_acrylic"]),(100,False))
        saved=normalize_preferences({"material":27,"native_acrylic":True,"glass_scope":"layered","glass_blur":42,"glass_refraction":68})
        self.assertEqual(tuple(saved[k] for k in ("material","native_acrylic","glass_scope","glass_blur","glass_refraction")),(27,True,"layered",42,68))
        self.assertTrue(normalize_preferences({"material":50,"glass_blur":50})["native_acrylic"])

    def test_glass_settings_adjacent_to_theme_color(self):
        markup=Path(__file__).with_name("desktop_ui.html").read_text("utf8")
        start=markup.index('id="accentChoices"')
        end=markup.index('id="prefFont"',start)
        for name in ("solidDesktop","glassDesktop","pureDesktop","glassScope","materialSlider","nativeAcrylic","glassBlur","glassRefraction","nativeMaterialStatus"):
            self.assertIn('id="'+name+'"',markup[start:end])

    def test_optical_profile_defaults_and_bounds(self):
        self.assertEqual(default_config()["appearance"]["optical_profile"],"auto")
        self.assertEqual(normalize_preferences({"optical_profile":"quality","optical_target":120})["optical_profile"],"quality")
        self.assertEqual(normalize_preferences({"optical_target":120})["optical_target"],120)
        self.assertEqual(normalize_preferences({"optical_target":999})["optical_target"],0)
    def test_glass_scope_defaults_and_values(self):
        self.assertEqual(default_config()["appearance"]["glass_scope"],"layered")
        self.assertEqual(normalize_preferences({"glass_scope":"uniform"})["glass_scope"],"uniform")
        self.assertEqual(normalize_preferences({"glass_scope":"other"})["glass_scope"],"layered")
    def test_font_contrast_defaults_bounds(self):
        self.assertEqual(default_config()["appearance"]["font_contrast"],72)
        for raw,expected in [(-2,0),(30,30),(101,100),("bad",72)]:
            self.assertEqual(normalize_preferences({"font_contrast":raw})["font_contrast"],expected)
    def test_rejects_invalid_file(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Exception):import_image(d,base64.b64encode(b"bad").decode())

    def test_startup_background_encoded_from_private_asset(self):
        from desktop_shell import html_content
        with tempfile.TemporaryDirectory() as d:
            imported=import_image(d,self.image("#5544AA"))
            page=html_content({"backgrounds":{"startup":imported["id"]}},d)
            self.assertIn("url("+imported["uri"]+")",page)
            self.assertNotIn(str(d),page)
            self.assertNotIn(imported["uri"],html_content({},d))
            inherited=html_content({"background_mode":"global","backgrounds":{"global":imported["id"]}},d)
            self.assertIn(imported["uri"],inherited)
            self.assertIn('stroke-width="7.2"',inherited)
