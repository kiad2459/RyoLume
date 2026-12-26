"""Old MSI and portable layouts exercised with private, synthetic directories only."""
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from beta_profile import seed_beta
from config_store import ConfigStore,default_config
from history_store import ConversationStore


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.local=Path(temp.name).resolve()
        self.old=self.local/"RyoLume"
        self.beta=self.local/"RyoLumeBeta"
        self.old.mkdir()
        self.ws=self.local/"test-workspace"
        self.ws.mkdir()
        self.settings=self.old/"settings.json"

    def old_profile(self,channel="stable"):
        from signature_assets import store_signature
        state=default_config()
        state.update(workspaces=[str(self.ws)],last_workspace=str(self.ws),update_channel=channel)
        signature=store_signature(self.old,{"viewbox":[0,0,100,60],"stroke":4,"paths":["M4 48 Q20 3 48 40 L92 18","M3 55 H96"]})
        state["appearance"].update(material=63,theme="dark",glass_scope="uniform",signature_id=signature["id"])
        state["appearance"]["accent_color"]="#DC79A4"
        # A real .01 profile has no signature_flow setting yet.
        state["appearance"].pop("signature_flow",None)
        self.settings.write_text(json.dumps(state),encoding="utf8")
        store=ConversationStore(self.old/"conversations")
        store.ensure("synthetic",str(self.ws))
        store.add_message("synthetic","user","unit-test-only")
        for extra in ("remote_grants.json","chatgpt-plan.enc","extensions.json","mock.key"):
            (self.old/extra).write_bytes(b"never-import")
        db=sqlite3.connect(self.old/"memory.sqlite3")
        db.execute("CREATE TABLE notes(v TEXT)")
        db.execute("INSERT INTO notes VALUES('local')")
        db.commit();db.close()
        return signature["id"]

    def test_blank_or_existing_beta_does_not_read_common_settings(self):
        deny=lambda:self.fail("Unexpected setup choice")
        self.assertEqual(seed_beta(self.local,deny),"fresh")
        self.old_profile()
        self.beta.mkdir()
        current=self.beta/"settings.json"
        current.write_bytes(b"preserve")
        with patch("beta_profile._stamp",side_effect=AssertionError):
            self.assertEqual(seed_beta(self.local,deny),"existing")
        self.assertEqual(current.read_bytes(),b"preserve")

    def test_cancel_and_decline_read_no_profile_bytes(self):
        self.settings.write_bytes(b"unreadable")
        with patch.object(Path,"open",side_effect=AssertionError):
            for decision in ("cancel","fresh"):
                self.assertEqual(seed_beta(self.local,lambda:decision),decision)
                self.assertFalse(self.beta.exists())

    def test_opt_in_preserves_settings_chat_assets_and_memory_not_authorizations(self):
        from signature_assets import read_signature
        sid=self.old_profile("beta")
        before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.old.rglob("*") if p.is_file()}
        self.assertEqual(seed_beta(self.local,lambda:"import"),"import")
        cfg=ConfigStore(self.beta/"settings.json").load()
        self.assertEqual((Path(cfg["last_workspace"]),cfg["update_channel"]),(self.ws,"beta"))
        self.assertTrue(Path(cfg["last_workspace"]).samefile(self.ws))
        self.assertEqual(cfg["appearance"]["material"],63)
        self.assertEqual(cfg["appearance"]["accent_color"],"#DC79A4")
        self.assertIs(cfg["appearance"]["signature_flow"],True)
        self.assertEqual(cfg["appearance"]["glass_scope"],"uniform")
        self.assertEqual(cfg["appearance"]["signature_id"],sid)
        self.assertIsNotNone(read_signature(self.beta,sid))
        chat=ConversationStore(self.beta/"conversations").load("synthetic")
        self.assertEqual(chat["messages"][-1]["value"],"unit-test-only")
        db=sqlite3.connect(self.beta/"memory.sqlite3")
        self.assertEqual(db.execute("SELECT * FROM notes").fetchone(),("local",))
        db.close()
        for p in ("remote_grants.json","chatgpt-plan.enc","extensions.json","mock.key"):
            self.assertFalse((self.beta/p).exists())
        self.assertEqual(before,{p:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.old.rglob("*") if p.is_file()})
        self.assertEqual(seed_beta(self.local,lambda:self.fail("repeated")),"existing")

    def test_invalid_or_live_profile_cannot_leave_a_partial_copy(self):
        sid=self.old_profile()
        wal=self.old/"memory.sqlite3-wal"
        wal.write_bytes(b"busy")
        with self.assertRaises(ValueError):seed_beta(self.local,lambda:"import")
        wal.unlink()
        (self.old/"appearance-signatures"/(sid+".json")).write_bytes(b"altered")
        with self.assertRaises(ValueError):seed_beta(self.local,lambda:"import")
        self.settings.write_text(json.dumps(dict(schema_version=999)))
        with self.assertRaises(ValueError):seed_beta(self.local,lambda:"import")
        self.assertFalse(self.beta.exists())
        self.assertFalse(list(self.local.glob(".ryolume-import-*")))

    def test_hardlink_and_new_destination_fail_closed(self):
        self.old_profile()
        twin=self.local/"other"
        twin.hardlink_to(self.settings)
        with self.assertRaises(ValueError):seed_beta(self.local,lambda:"import")
        twin.unlink()
        def concurrent():
            self.beta.mkdir()
            (self.beta/"settings.json").write_bytes(b"winner")
            return "import"
        with self.assertRaises(ValueError):seed_beta(self.local,concurrent)
        self.assertEqual((self.beta/"settings.json").read_bytes(),b"winner")

    def test_built_launcher_separates_the_installed_profiles(self):
        from tools.windows.build_preview import package_launcher
        launcher=b"root = Path(__file__).resolve().parent\nsys.dont_write_bytecode = True\nos.environ['PLUME_DATA_DIR'] = str(Path(os.environ['LOCALAPPDATA']) / 'RyoLume')\n"
        for version,name in [("0.4.1","RyoLume"),("0.4.2.02beta","RyoLumeBeta")]:
            from types import SimpleNamespace
            env=dict(LOCALAPPDATA=str(self.local),PLUME_DATA_DIR=str(self.old))
            exec(package_launcher(launcher,version),dict(Path=Path,__file__=str(self.local/"fixture-launcher.pyw"),sys=SimpleNamespace(),os=SimpleNamespace(environ=env)))
            self.assertEqual(Path(env["PLUME_DATA_DIR"]),self.local/name)
            self.assertEqual("RYOLUME_PACKAGED_BETA" in env,name=="RyoLumeBeta")

    def test_legacy_bootstrap_delegates_only_once_to_native_host(self):
        from tools.windows.build_preview import package_launcher
        from types import SimpleNamespace
        launcher=b"root = Path(__file__).resolve().parent\nsys.dont_write_bytecode = True\nos.environ['PLUME_DATA_DIR'] = str(Path(os.environ['LOCALAPPDATA']) / 'RyoLume')\n"
        native=self.local/"LumeGlide.exe";native.touch()
        env=dict(LOCALAPPDATA=str(self.local))
        script=str(self.local/"fixture-launcher.pyw")
        old=SimpleNamespace(executable=str(self.local/"pythonw.exe"),argv=[script,"--self-check"])
        with patch("subprocess.call",return_value=19) as start:
            with self.assertRaises(SystemExit) as result:
                exec(package_launcher(launcher,"0.4.3.12beta"),dict(Path=Path,__file__=script,sys=old,os=SimpleNamespace(environ=env)))
            self.assertEqual(result.exception.code,19)
            start.assert_called_once_with([str(native),"--self-check"],cwd=str(self.local))
        host=SimpleNamespace(executable=str(native),argv=[script,"--self-check"])
        with patch("subprocess.call") as start:
            exec(package_launcher(launcher,"0.4.3.12beta"),dict(Path=Path,__file__=script,sys=host,os=SimpleNamespace(environ=env)))
            start.assert_not_called()
        self.assertEqual(Path(env["PLUME_DATA_DIR"]),self.beta)

    def test_sdk_namespace_requires_pinned_upstream_bytes(self):
        from tools.windows import build_preview
        import zipfile
        sdk=".deps/openai/types/conversations/conversation.py"
        data=b"class Conversation: pass"
        runtime=self.local/"runtime.zip"
        with zipfile.ZipFile(runtime,"x") as z:z.writestr("RyoLume/"+sdk,data)
        stage=self.local/"stage"
        (stage/sdk).parent.mkdir(parents=True)
        (stage/sdk).write_bytes(data)
        def verify(*files):build_preview.check_private_entries(files,stage,runtime)
        with self.assertRaises(ValueError):verify(sdk)
        with patch.object(build_preview,"BASE_SHA",build_preview.hashfile(runtime)):
            verify(sdk)
            for name in ["conversations/chat.json","Conversations/db.py",".deps/openai/types/conversations/x.json",
                         "CUSTOM-THEME.JSON","backup/memory.sqlite3","appearance-signatures/example.json"]:
                with self.subTest(name=name),self.assertRaises(ValueError):verify(sdk,name)
            (stage/sdk).write_bytes(b"not upstream")
            with self.assertRaises(ValueError):verify(sdk)
