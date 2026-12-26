import base64,hashlib,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image,PngImagePlugin
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from desktop_companion import CompanionHost,_avatar_bytes
from companion_pack import encode,decode,MAX_PACK

def image(color,metadata=False):
    out=io.BytesIO();pic=Image.new("RGBA",(32,40),color)
    info=PngImagePlugin.PngInfo()
    if metadata:info.add_text("private_note","NEVER EXPORT THIS")
    pic.save(out,"PNG",pnginfo=info)
    return out.getvalue()

def b64(raw):return base64.b64encode(raw).decode("ascii")

class PackTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.b=Bridge(self.root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        self.h=self.b._ensure_companion()
        self.old_color=(21,22,23,120)
        self.assertTrue(self.h.set_avatar(b64(image(self.old_color)))["ok"])
        self.old=self.h.prefs.copy()

    def test_round_trip_is_image_only_and_preserves_other_prefs(self):
        self.h.prefs.update(x=111,y=222,topmost=False,locked=True);self.h.save()
        for i,role in enumerate(("idle","thinking","receiving","working","complete","error")):
            self.assertTrue(self.h.set_state_avatar(role,b64(image((i,31,80,127))))["ok"])
        pack=self.h.export_pack_bytes()
        data=json.loads(pack)
        self.assertEqual(set(data),{"format","version","images"})
        self.assertEqual(len(data["images"]),7)
        other=Bridge(self.root/"other",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        target=other._ensure_companion();target.prefs.update(x=9,y=14,locked=False,topmost=True);target.save()
        self.assertEqual(target.import_pack(b64(pack))["count"],7)
        self.assertEqual((target.prefs["x"],target.prefs["y"],target.prefs["locked"],target.prefs["topmost"]),(9,14,False,True))
        for role,ident in target.prefs["state_avatars"].items():
            self.assertEqual(ident,self.h.prefs["state_avatars"][role])
        reopened=CompanionHost(other,Path(__file__).parent)
        self.assertEqual(reopened.prefs,target.prefs)

    def test_corrupt_pack_or_extra_fields_keeps_active_assets(self):
        raw=encode({"idle":image((7,8,9,10))})
        data=json.loads(raw)
        data["images"]["idle"]["sha256"]="0"*64
        bad=[json.dumps(data).encode("utf8"),b"{}",b"not json",b"x"*(MAX_PACK+1),
             raw.replace(b'"version":1',b'"version":1,"version":1'),raw.replace(b'"version":1',b'"version":true'),
             raw.replace(b'"idle"',b'"../evil"'),raw.replace(b'"format"',b'"profile"')]
        for value in bad:
            before=self.h.prefs_file.read_bytes()
            self.assertFalse(self.h.import_pack(b64(value))["ok"])
            self.assertEqual(self.h.prefs_file.read_bytes(),before)
            self.assertEqual(self.h.prefs["avatar"],self.old["avatar"])

    def test_strip_metadata_and_check_alpha(self):
        pack=encode({"idle":image((7,8,9,10),metadata=True)})
        self.assertTrue(self.h.import_pack(b64(pack))["ok"])
        raw=base64.b64decode(self.h.avatar(self.h.prefs["state_avatars"]["idle"]).split(",")[1])
        self.assertNotIn(b"NEVER EXPORT THIS",raw)
        with Image.open(io.BytesIO(raw)) as pic:self.assertEqual(pic.getpixel((0,0)),(7,8,9,10))

    def test_atomic_preference_failure_keeps_old_mapping(self):
        from desktop_companion import _atomic
        before=self.h.prefs_file.read_bytes()
        def fail_prefs(path,data):
            if path==self.h.prefs_file:raise OSError("synthetic failure")
            return _atomic(path,data)
        with patch("desktop_companion._atomic",side_effect=fail_prefs):
            self.assertFalse(self.h.import_pack(b64(encode({"idle":image((7,8,9,10))})))["ok"])
        self.assertEqual(self.h.prefs_file.read_bytes(),before)
        self.assertEqual(self.h.prefs["avatar"],self.old["avatar"])

    def test_export_explicit_dialog_no_overwrite(self):
        f=self.root/"my.lumecompanion";self.h.window=MagicMock()
        self.h.window.create_file_dialog.return_value=(str(f),)
        self.assertTrue(self.h.export_pack()["ok"])
        data=f.read_bytes();self.assertEqual(set(json.loads(data)["images"]),{"default"})
        self.assertFalse(self.h.export_pack()["ok"]);self.assertEqual(f.read_bytes(),data)
        self.h.window.create_file_dialog.return_value=None
        self.assertTrue(self.h.export_pack()["cancelled"])

    def test_tampered_local_asset_no_export(self):
        f=self.h.directory/(self.h.prefs["avatar"]+".png")
        f.write_bytes(b"tampered")
        with self.assertRaises(ValueError):self.h.export_pack_bytes()


    def test_manually_injected_metadata_is_removed_on_export(self):
        raw=image((1,3,5,7),metadata=True)
        ident=hashlib.sha256(raw).hexdigest()
        (self.h.directory/(ident+".png")).write_bytes(raw)
        self.h.prefs["avatar"]=ident;self.h.save()
        data=json.loads(self.h.export_pack_bytes())
        exported=base64.b64decode(data["images"]["default"]["png"])
        self.assertNotIn(b"NEVER EXPORT THIS",exported)
        with Image.open(io.BytesIO(exported)) as pic:self.assertEqual(pic.getpixel((0,0)),(1,3,5,7))
