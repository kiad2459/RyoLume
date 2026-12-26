import base64,io,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from desktop_companion import CompanionHost,CompanionAPI,normalize,_drop_payload

class CompanionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.bridge=Bridge(data_dir=self.root/"profile",credential_backend=InMemoryCredentialStore())
        self.workspace=self.root/"work";self.workspace.mkdir();self.bridge.add_workspace(str(self.workspace))
        self.cid=self.bridge.create_conversation(str(self.workspace))["conversation"]["id"]
        self.host=self.bridge._ensure_companion()
        self.host.visible=True # fixture emulates an explicitly opened child
        self.assertTrue(self.host.set_context(1,self.cid,str(self.workspace),True))
    def test_milestone_keeps_same_beta_installer_identity(self):
        from release_version import installer_family,installer_registry_key,installer_version,version_key
        from version_info import APP_VERSION
        self.assertEqual(APP_VERSION,"0.4.3.14beta")
        self.assertGreater(version_key(APP_VERSION),version_key("0.4.2.08beta"))
        self.assertEqual(installer_family(APP_VERSION),installer_family("0.4.2.08beta"))
        self.assertEqual(installer_registry_key(APP_VERSION),installer_registry_key("0.4.2.08beta"))
        self.assertEqual(installer_version(APP_VERSION),"0.4.28")

    def test_phase_minimal_state_and_no_private_output(self):
        self.host.observe("state","preparing","task1")
        self.host.observe("state","waiting_model","task1")
        self.host.observe("delta","PRIVATE RAW RESPONSE","oldtask")
        self.assertEqual(self.host.snapshot()["phase"],"waiting_model")
        self.host.observe("delta","PRIVATE RAW RESPONSE","task1")
        snapshot=self.host.snapshot()
        self.assertEqual(snapshot["phase"],"writing")
        self.assertNotIn("PRIVATE",str(snapshot))
        self.host.observe("done","","task1",state="complete")
        self.assertEqual(self.host.snapshot()["phase"],"complete")
        self.assertEqual(self.host.prefs["enabled"],False)
    def test_real_attachment_offer_is_single_use_and_never_calls_model(self):
        data=base64.b64encode(b"synthetic note to stage").decode()
        with patch.object(self.host,"open_main") as open_main,patch("desktop_shell.agent_run") as model:
            result=self.host.offer_files([{"name":"report.txt","encoded":data}])
            self.assertTrue(result.get("ok"),result)
            self.assertFalse(self.bridge._attachments)
            e=next(e for e in self.bridge.poll() if e["kind"]=="companion_drop")
            self.assertNotIn(data,str(e));self.assertEqual(e["count"],1)
            received=self.bridge.consume_companion_drop(self.cid,e["value"],1)
            self.assertTrue(received["ok"],received)
            self.assertEqual(received["files"][0]["attachment"]["name"],"report.txt")
            self.assertEqual(len(self.bridge._attachments),1)
            self.assertEqual(self.host.snapshot()["drop_feedback"]["status"],"accepted")
            self.assertIn("error",self.bridge.consume_companion_drop(self.cid,e["value"],1))
            model.assert_not_called();open_main.assert_called_once()
    def test_batch_failure_rolls_back_actual_earlier_attachment(self):
        encoded=base64.b64encode(b"first document").decode()
        invalid=base64.b64encode(b"not a PDF").decode()
        with patch.object(self.host,"open_main"):
            offer=self.host.offer_files([{"name":"one.txt","encoded":encoded},{"name":"broken.pdf","encoded":invalid}])
            self.assertTrue(offer["ok"])
            event=next(e for e in self.bridge.poll() if e["kind"]=="companion_drop")
            received=self.bridge.consume_companion_drop(self.cid,event["value"],1)
            self.assertIn("error",received)
            self.assertEqual(self.host.snapshot()["drop_feedback"]["status"],"failed")
            self.assertFalse(self.bridge._attachments)
    def test_rejected_paths_invalid_format_and_expired_offer(self):
        encoded=base64.b64encode(b"x").decode()
        for name in ("../bad.txt","evil.exe","C:\\secret.txt","hidden.png:stream"):
            with self.assertRaises(ValueError):_drop_payload([{"name":name,"encoded":encoded}])
        with patch.object(self.host,"open_main"):
            self.assertTrue(self.host.offer_files([{"name":"file.txt","encoded":encoded}])["ok"])
            ev=next(e for e in self.bridge.poll() if e["kind"]=="companion_drop")
            self.host.pending=(ev["value"],self.host.clock()-1,[("file.txt",encoded)],self.host.context)
            self.assertIn("error",self.bridge.consume_companion_drop(self.cid,ev["value"],1))
        self.assertFalse(self.bridge._attachments)
    def test_context_change_before_consume_rejects_draft_and_replay(self):
        data=base64.b64encode(b"scope test").decode()
        with patch.object(self.host,"open_main"):
            self.assertTrue(self.host.offer_files([{"name":"x.txt","encoded":data}])["ok"])
            event=next(e for e in self.bridge.poll() if e["kind"]=="companion_drop")
            self.assertEqual(event["epoch"],1)
            self.assertTrue(self.host.set_context(2,"another",str(self.workspace),True))
            self.assertTrue(self.host.set_context(3,self.cid,str(self.workspace),True))
            self.assertFalse(self.host.set_context(2,"another",str(self.workspace),True))
            self.assertIn("error",self.bridge.consume_companion_drop(self.cid,event["value"],3))
            self.assertFalse(self.bridge._attachments)

    def test_context_changes_during_read_rolls_back_actual_attachment(self):
        data=base64.b64encode(b"scope change while reading").decode()
        original=self.bridge.add_attachment
        def changed(*args):
            result=original(*args)
            self.host.set_context(2,"another",str(self.workspace),True)
            return result
        with patch.object(self.host,"open_main"),patch.object(self.bridge,"add_attachment",side_effect=changed):
            self.assertTrue(self.host.offer_files([{"name":"one.txt","encoded":data}])["ok"])
            event=next(e for e in self.bridge.poll() if e["kind"]=="companion_drop")
            self.assertIn("error",self.bridge.consume_companion_drop(self.cid,event["value"],1))
            self.assertFalse(self.bridge._attachments)

    def test_workspace_changes_before_any_attachment_and_modal_rejects(self):
        data=base64.b64encode(b"workspace change").decode()
        other=self.root/"other";other.mkdir()
        with patch.object(self.host,"open_main"):
            self.assertTrue(self.host.offer_files([{"name":"one.txt","encoded":data}])["ok"])
            event=next(e for e in self.bridge.poll() if e["kind"]=="companion_drop")
            self.bridge.add_workspace(str(other))
            self.assertIn("error",self.bridge.consume_companion_drop(self.cid,event["value"],1))
            self.assertFalse(self.bridge._attachments)
            self.assertTrue(self.host.set_context(2,"other",str(other),False))
            self.assertFalse(self.host.offer_files([{"name":"x.txt","encoded":data}])["ok"])

    def test_enable_mid_task_uses_current_agent_phase(self):
        self.bridge._companion=None
        self.bridge._running=True
        try:
            self.bridge._emit("state","preparing",task_id="ongoing")
            self.bridge._emit("state","waiting_model",task_id="ongoing")
            host=self.bridge._ensure_companion()
            self.assertEqual(host.snapshot()["phase"],"waiting_model")
            self.bridge._emit("delta","SECRET from provider",task_id="ongoing")
            self.assertEqual(host.snapshot()["phase"],"writing")
            self.assertNotIn("SECRET",str(host.snapshot()))
        finally:self.bridge._running=False

    def test_avatar_local_sanitization_and_theme_persistence(self):
        out=io.BytesIO();Image.new("RGBA",(16,16),(107,91,168,128)).save(out,"PNG")
        self.assertTrue(self.host.set_avatar(base64.b64encode(out.getvalue()).decode())["ok"])
        ident=self.host.prefs["avatar"]
        self.assertTrue(self.host.avatar(ident).startswith("data:image/png;base64,"))
        payload=base64.b64decode(self.host.avatar(ident).split(",",1)[1])
        with Image.open(io.BytesIO(payload)) as saved:
            self.assertEqual(saved.mode,"RGBA")
            self.assertEqual(saved.getpixel((0,0)),(107,91,168,128))
        self.assertEqual(self.host.avatar("a"*64),"")
        self.host.toggle_lock()
        reopened=CompanionHost(self.bridge,Path(__file__).parent)
        self.assertEqual(reopened.prefs["avatar"],ident);self.assertTrue(reopened.prefs["locked"])
        self.bridge._config["appearance"]["accent_color"]="#DC79A4"
        self.assertEqual(reopened.snapshot()["accent"],"#DC79A4")
        reopened.reset_avatar();self.assertEqual(reopened.prefs["avatar"],"")
    def test_custom_state_avatar_switches_persists_and_falls_back(self):
        def img(color):
            out=io.BytesIO();Image.new("RGBA",(16,16),color).save(out,"PNG");return base64.b64encode(out.getvalue()).decode()
        now=[10.]
        self.host.clock=lambda:now[0]
        self.assertTrue(self.host.set_avatar(img((10,20,30,255)))["ok"])
        base=self.host.prefs["avatar"]
        for i,state in enumerate(("idle","thinking","receiving","working","complete","error")):
            self.assertTrue(self.host.set_state_avatar(state,img((30+i,65,90,160)))["ok"])
        assets=self.host.prefs["state_avatars"].copy()
        self.assertEqual(self.host.snapshot()["avatar"],assets["idle"])
        self.host.observe("state","preparing","1")
        self.assertEqual(self.host.snapshot()["avatar"],assets["thinking"])
        self.host.observe("delta","PRIVATE","1")
        self.assertEqual(self.host.snapshot()["avatar"],assets["working"])
        self.host.observe("done","","1",state="complete")
        self.assertEqual(self.host.snapshot()["avatar"],assets["complete"])
        now[0]+=10
        self.assertEqual(self.host.snapshot()["avatar"],assets["idle"])
        self.host._feedback("synthetic","accepted",1)
        self.assertEqual(self.host.snapshot()["avatar_variant"],"receiving")
        self.assertEqual(self.host.snapshot()["avatar"],assets["receiving"])
        now[0]+=4
        self.assertEqual(self.host.snapshot()["avatar"],assets["idle"])
        self.host.observe("state","preparing","2")
        self.host.observe("done","","2",state="failed")
        self.assertEqual(self.host.snapshot()["avatar"],assets["error"])
        self.assertFalse(self.host.set_state_avatar("../invalid",img((0,0,0,0)))["ok"])
        self.assertTrue(self.host.reset_state_avatar("error")["ok"])
        self.assertEqual(self.host.snapshot()["avatar"],base)
        self.assertEqual(self.host.avatar(assets["error"]),"")
        reopened=CompanionHost(self.bridge,Path(__file__).parent)
        self.assertEqual(reopened.prefs["state_avatars"],{k:v for k,v in assets.items() if k!="error"})
        self.assertEqual(reopened.prefs["avatar"],base)
        self.assertFalse(self.bridge._running)
        self.assertEqual(self.bridge.list_task_metrics(20).get("tasks",[]),[])
    def test_avatar_state_config_is_strict_and_no_unlisted_files(self):
        good="a"*64
        prefs=normalize({"state_avatars":{"idle":good,"../evil":good,"thinking":"../x","working":None}})
        self.assertEqual(prefs["state_avatars"],{"idle":good})
        self.assertFalse(self.host.set_state_avatar("thinking","invalid")["ok"])
        self.assertFalse(self.host.reset_state_avatar("other")["ok"])
        self.assertEqual(self.host.snapshot()["custom_states"],[])
    def test_local_interaction_art_does_not_change_task_phase_or_legacy_pack(self):
        from companion_pack import decode
        from desktop_companion import _avatar_bytes,INTERACTION_STATES
        out=io.BytesIO();Image.new("RGBA",(16,16),(30,70,90,128)).save(out,"PNG")
        art=base64.b64encode(out.getvalue()).decode()
        self.assertTrue(self.host.set_avatar(art)["ok"])
        before=self.host.export_pack_bytes()
        for state in INTERACTION_STATES:self.assertTrue(self.host.set_interaction_avatar(state,art)["ok"])
        self.host.observe("state","preparing","interaction-fixture")
        self.host.observe("state","waiting_model","interaction-fixture")
        snapshot=self.host.snapshot()
        self.assertEqual(snapshot["phase"],"waiting_model")
        self.assertEqual(snapshot["avatar_variant"],"thinking")
        self.assertEqual(set(snapshot["interaction_avatars"]),set(INTERACTION_STATES))
        ident=snapshot["interaction_avatars"]["held"]
        self.assertTrue(self.host.avatar(ident).startswith("data:image/png;base64,"))
        self.assertEqual(self.host.export_pack_bytes(),before)
        self.assertEqual(set(decode(before,_avatar_bytes)),{"default"})
        self.assertTrue(self.host.import_pack(base64.b64encode(before).decode())["ok"])
        reopened=CompanionHost(self.bridge,Path(__file__).parent)
        self.assertEqual(reopened.prefs["interaction_avatars"],snapshot["interaction_avatars"])
        self.assertFalse(reopened.set_interaction_avatar("../hidden",art)["ok"])
        self.assertFalse(reopened.reset_interaction_avatar("thinking")["ok"])
        self.assertTrue(reopened.reset_interaction_avatar("held")["ok"])
        self.assertNotIn("held",reopened.prefs["interaction_avatars"])
        self.assertEqual(normalize({"interaction_avatars":{"tap":"a"*64,"../x":"a"*64,"held":"../../x"}})["interaction_avatars"],{"tap":"a"*64})

    def test_window_creation_uses_only_restricted_bridge_and_is_optional(self):
        self.assertFalse(self.host.prefs["enabled"]);self.assertIsNone(self.host.window)
        fake=MagicMock();fake.native.InvokeRequired=False
        with patch("desktop_companion.default_position",return_value=(300,400)),patch("webview.create_window",return_value=fake) as create:
            r=self.host.show();self.assertTrue(r.get("ok"),r)
            params=create.call_args.kwargs
            self.assertTrue(params["transparent"]);self.assertTrue(params["on_top"])
            self.assertIsInstance(params["js_api"],CompanionAPI)
            self.assertFalse(hasattr(params["js_api"],"start_task"))
            self.assertFalse(hasattr(params["js_api"],"run_command"))
            self.host.toggle_top();self.assertFalse(self.host.prefs["topmost"])
            self.host.hide()
            self.assertFalse(self.host.prefs["enabled"]);fake.hide.assert_called_once();fake.destroy.assert_not_called()
            self.assertTrue(self.host.show()["ok"]);create.assert_called_once();fake.show.assert_called_once()
            self.host.shutdown();fake.destroy.assert_called_once()
    def test_drag_uses_only_own_window_and_persists_position(self):
        fake=MagicMock();self.host.window=fake
        with patch("desktop_companion.native_bounds",return_value=(1,(100,200,210,240))),patch("desktop_companion.cursor_position",side_effect=[(120,240),(200,300)]),patch("desktop_companion.move_native",return_value=(180,260)) as move:
            self.assertTrue(self.host.drag_start()["ok"]);self.assertTrue(self.host.drag_move()["ok"])
            move.assert_called_once_with(fake,180,260)
            self.assertTrue(self.host.drag_end()["ok"]);self.assertEqual(self.host.prefs["x"],180)
            self.host.toggle_lock();self.assertFalse(self.host.drag_start()["ok"])
    def test_prefs_reject_untrusted_paths_and_invalid_fields(self):
        self.assertEqual(normalize({"enabled":"yes","x":99999999,"avatar":"../bad"})["enabled"],False)
        self.assertEqual(normalize({"enabled":True,"x":-800,"y":100})["x"],-800)

if __name__=="__main__":unittest.main()
