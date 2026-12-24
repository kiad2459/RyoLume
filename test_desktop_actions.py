import os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from task_routes import classify,answer
from core import Tools
from permission_policy import PLAN,PermissionPolicy,STRICT
import desktop_actions as actions

class DesktopRouteTests(unittest.TestCase):
    def test_only_explicit_exact_user_text_routes_locally(self):
        self.assertEqual(classify("列出当前打开的应用",{}).operation,"desktop_apps")
        self.assertEqual(classify("show open apps",{}).operation,"desktop_apps")
        self.assertEqual(classify("当前前台应用是什么？",{}).operation,"desktop_foreground")
        self.assertEqual(classify("focus app notepad.exe",{}).paths,("notepad.exe",))
        self.assertIsNone(classify("focus app C:\\Windows\\notepad.exe",{}))
        self.assertIsNone(classify("focus app notepad.exe and type text",{}))
        self.assertIsNone(classify("list open apps",{"attachment_ids":["attachment"]}))

    def test_planning_mode_cannot_focus_and_cancel_prevents_inspection(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            t=Tools(root,lambda *a:False,lambda x:None,permission=PermissionPolicy(PLAN))
            with patch("desktop_actions.focus_application") as focus:
                with self.assertRaises(PermissionError):answer(classify("focus app notepad.exe",{}),t)
                focus.assert_not_called()
            t.stopped=lambda:True
            with patch("desktop_actions.list_open_applications") as listing:
                with self.assertRaises(PermissionError):answer(classify("list open apps",{}),t)
                listing.assert_not_called()

    @unittest.skipUnless(sys.platform=="win32","Real Windows fixture")
    def test_actual_visible_window_and_local_entrypoint_no_model(self):
        import tkinter
        from desktop_shell import Bridge
        from credential_store import InMemoryCredentialStore
        window=tkinter.Tk();window.title("QA_PRIVATE_TITLE_DO_NOT_READ");window.geometry("360x120+90+90");window.update_idletasks();window.update()
        self.addCleanup(window.destroy)
        rows=actions._visible_windows(only_pid=os.getpid())
        self.assertTrue(rows,"Actual Tk fixture did not have a visible top-level window")
        image=rows[0][2]
        # Test only our fixture. Do not disclose the user's other app names.
        with patch("desktop_actions._visible_windows",return_value=rows), tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();ws=root/"work";ws.mkdir();b=Bridge(data_dir=root/"data",credential_backend=InMemoryCredentialStore());b.add_workspace(str(ws))
            cid=b.create_conversation(str(ws))["conversation"]["id"]
            with patch("desktop_shell.agent_run") as model,patch.object(b,"_ask",return_value=False) as ask:
                start=b.start_task("list open apps",{"workspace":str(ws),"mode":STRICT},cid);self.assertTrue(start.get("ok"),start)
                end=time.monotonic()+10
                while b._running and time.monotonic()<end:time.sleep(.02)
                self.assertFalse(b._running);events=b.poll();reply=next(e["value"] for e in events if e["kind"]=="reply");metrics=next(e["value"] for e in events if e["kind"]=="metrics")
                self.assertIn(image.casefold(),reply);self.assertNotIn("QA_PRIVATE_TITLE",reply);self.assertEqual(metrics["api_calls"],0);self.assertEqual(metrics["route"],"local")
                self.assertTrue(all(m.get("local_only") for m in b._history.load(cid)["messages"]))
                model.assert_not_called();ask.assert_not_called()

    @unittest.skipUnless(sys.platform=="win32","Real Windows fixture")
    def test_focus_verified_on_controlled_fixture_or_reports_windows_refusal(self):
        import tkinter
        win=tkinter.Tk();win.title("QA controlled window");win.geometry("360x120+130+130");win.update_idletasks();win.update();self.addCleanup(win.destroy)
        rows=actions._visible_windows(only_pid=os.getpid());self.assertTrue(rows)
        # Only select own fixture, never manipulate another application.
        if len(rows)!=1:self.skipTest("Fixture has multiple top-level windows")
        with patch("desktop_actions._visible_windows",return_value=rows):
            try:
                result=actions.focus_application(rows[0][2])
            except OSError as exc:
                # Windows may legitimately reject focus while its owner is
                # interacting with another application. Do not steal focus.
                self.assertIn("Windows did not allow foreground activation; focus was not verified.",str(exc))
            else:
                self.assertIn("Verified foreground",result)
                self.assertIn(rows[0][2].casefold(),actions.foreground_application().casefold())

    def test_ambiguous_focus_never_calls_windows_api(self):
        with patch("desktop_actions._visible_windows",return_value=[(1,2,"notepad.exe"),(3,4,"notepad.exe")]),patch("desktop_actions._apis") as api:
            with self.assertRaises(ValueError):actions.focus_application("notepad.exe")
            api.assert_not_called()

if __name__=="__main__":unittest.main()
