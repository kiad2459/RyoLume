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
