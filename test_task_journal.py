import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from task_journal import TaskJournal, ReplayReviewRequired, continuation_requested

class TaskJournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.scope={"provider":"fixture", "workspace":"synthetic"}
    def journal(self,n,previous=None,scope=None,cid="a"):
        return TaskJournal(self.root,f"t-{n}-aabbcc",cid,self.scope if scope is None else scope,previous=previous)
    def test_write_ahead_and_no_plaintext(self):
        j=self.journal(1); a={"action":"write_file","path":"PRIVATE_FILENAME","content":"PRIVATE_DATA"}
        op=j.begin(a); v=json.loads(j.path.read_text())
        self.assertEqual(v["operations"][0]["state"],"started")
        self.assertNotIn("PRIVATE_",j.path.read_text()); j.settle(op,observed=True)
        self.assertEqual(json.loads(j.path.read_text())["operations"][0]["state"],"returned")
    def test_interrupted_write_cannot_replay_but_read_can(self):
        a={"action":"run_command","command":"fixture command"}
        one=self.journal(1); one.begin(a)
        two=self.journal(2,"t-1-aabbcc")
        self.assertEqual(two.recovery_summary(),{"possible_effects":1,"unsettled_effects":1})
        with self.assertRaises(ReplayReviewRequired):two.begin(a)
        self.assertEqual(two.begin({"action":"read_file","path":"fixture"}),1)
    def test_observed_result_also_does_not_assume_safe_replay(self):
        one=self.journal(1); a={"action":"organize_files","moves":[]}; one.settle(one.begin(a),observed=True);one.finish("paused")
        two=self.journal(2,"t-1-aabbcc")
        with self.assertRaises(ReplayReviewRequired):two.begin(a)
        two.finish("paused");three=self.journal(3,"t-2-aabbcc")
        with self.assertRaises(ReplayReviewRequired):three.begin(a)
    def test_scoped_and_explicit(self):
        a={"action":"write_file","path":"x","content":"1"};one=self.journal(1);one.begin(a)
        self.journal(2,"t-1-aabbcc",cid="b").begin(a)
        self.journal(3,"t-1-aabbcc",scope={"workspace":"another"}).begin(a)
        self.journal(4).begin(a)
        self.assertTrue(continuation_requested("恢复任务"));self.assertFalse(continuation_requested("继续"));self.assertFalse(continuation_requested("继续处理新文档"))
    def test_changed_payload_and_target_alias_still_blocked_on_resume(self):
        scope={"workspace":r"C:\project"}
        first=self.journal(1,scope=scope)
        first.begin({"action":"write_file","path":r"Folder\Output.txt","content":"old content"})
        first.finish("failed")
        second=self.journal(2,"t-1-aabbcc",scope=scope)
        for target in ("folder/output.TXT",r"C:\project\folder\output.txt"):
            with self.assertRaises(ReplayReviewRequired):
                second.begin({"action":"write_file","path":target,"content":"changed payload"})
        with self.assertRaises(ReplayReviewRequired):
            second.begin({"action":"organize_files","moves":[{"source":"folder/output.txt","destination":"archive.txt"}]})
        self.assertEqual(second.begin({"action":"write_file","path":"different.txt","content":"new"}),1)
        self.assertNotIn("Output.txt",first.path.read_text())
        self.assertNotIn("old content",first.path.read_text())

    def test_recovery_inspection_checks_goal_without_mutating(self):
        first=TaskJournal(self.root,"t-1-aabbcc","a",self.scope,goal_index=0,goal_text="synthetic goal")
        first.begin({"action":"write_file","path":"x","content":"value"})
        before=first.path.read_bytes()
        messages=[{"kind":"user","value":"synthetic goal"}]
        self.assertEqual(TaskJournal.inspect_recovery(self.root,"t-1-aabbcc","a",self.scope,messages,0),{"possible_effects":1,"unsettled_effects":1})
        self.assertEqual(first.path.read_bytes(),before)
        with self.assertRaises(ReplayReviewRequired):
            TaskJournal.inspect_recovery(self.root,"t-1-aabbcc","a",self.scope,[{"kind":"user","value":"different"}],0)
        with self.assertRaises(ReplayReviewRequired):
            TaskJournal.inspect_recovery(self.root,"t-1-aabbcc","b",self.scope,messages,0)

    def test_atomic_admission_failure_does_not_claim_start(self):
        j=self.journal(1)
        with patch("task_journal.os.replace",side_effect=OSError("fixture")):
            with self.assertRaises(OSError):j.begin({"action":"run_command","command":"x"})
        self.assertEqual(json.loads(j.path.read_text())["operations"],[])
    def test_goal_binding_survives_multiple_interrupted_turns(self):
        first=TaskJournal(self.root,"t-1-aabbcc","a",self.scope,goal_index=2,goal_text="original request")
        first.begin({"action":"write_file","path":"x","content":"y"})
        second=TaskJournal(self.root,"t-2-aabbcc","a",self.scope,previous="t-1-aabbcc",goal_index=9,goal_text="continue")
        second.finish("paused")
        third=TaskJournal(self.root,"t-3-aabbcc","a",self.scope,previous="t-2-aabbcc",goal_index=11,goal_text="continue")
        self.assertEqual(third.goal_index,2)
        self.assertTrue(third.goal_matches("original request"))
        self.assertFalse(third.goal_matches("unrelated private text"))
        self.assertNotIn("original request",third.path.read_text())

    def test_corrupt_history_never_silently_ignored(self):
        j=self.journal(1);j.path.write_text("invalid",encoding="utf-8")
        with self.assertRaises(ReplayReviewRequired):self.journal(2,"t-1-aabbcc")
    def test_final_cannot_admit_new_operation(self):
        j=self.journal(1); j.finish("cancelled")
        with self.assertRaises(ReplayReviewRequired):j.begin({"action":"read_file","path":"x"})

class JournalEntryPointTests(unittest.TestCase):
    def test_bridge_reopens_and_verifies_instead_of_replaying(self):
        import time
        from desktop_shell import Bridge
        from credential_store import InMemoryCredentialStore
        from permission_policy import STRICT
        from tool_plugins import ToolRegistry
        from agent_engine import IncompleteAnswer
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();ws=root/"work";ws.mkdir();data=root/"data"
            backend=InMemoryCredentialStore();bridge=Bridge(data_dir=data,credential_backend=backend)
            self.assertTrue(bridge.add_workspace(str(ws))["ok"])
            self.assertTrue(bridge.save_provider({"id":"fixture","kind":"custom","name":"Fixture","base_url":"http://127.0.0.1:12345/v1","credential_mode":"none","selected_model":"local-fixture"})["ok"])
            cid=bridge.create_conversation(str(ws))["conversation"]["id"]
            options={"workspace":str(ws),"mode":STRICT,"provider_id":"fixture","model":"local-fixture","use_mcp":False}
            action={"action":"write_file","path":"output.txt","content":"unique fixture output"}
            goal="write a file output.txt and verify it"
            backlog=[]
            def wait(kind,timeout=12):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    backlog.extend(bridge.poll())
                    for i,x in enumerate(backlog):
                        if x.get("kind")==kind:return backlog.pop(i)
                    time.sleep(.02)
                self.fail("Missing event "+kind+" "+repr(backlog[-6:]))
            def first(prompt,endpoint,tools,log,*a,**kw):
                registry=ToolRegistry(tools,log,tools.stopped)
                registry.execute(action)
                raise IncompleteAnswer("Fixture model disconnected after write")
            with patch("desktop_shell.agent_run",side_effect=first):
                result=bridge.start_task(goal,options,cid);self.assertTrue(result.get("ok"),result)
                approval=wait("approval");bridge.answer(approval["id"],True)
                self.assertEqual(wait("done")["state"],"failed")
            self.assertEqual((ws/"output.txt").read_text(),"unique fixture output")
            previous=result["task_id"];old=json.loads((data/"task-journals"/(previous+".json")).read_text())
            self.assertEqual(old["operations"][0]["state"],"returned")
            before=(ws/"output.txt").stat().st_mtime_ns
            bridge=Bridge(data_dir=data,credential_backend=backend);backlog.clear()
            with patch.object(bridge.creds,"get",side_effect=AssertionError("no credential read for recovery info")):
                status=bridge.recovery_info(cid,options)
                self.assertTrue(status["can_resume"],status)
                self.assertEqual((status["possible_effects"],status["unsettled_effects"]),(1,0))
                self.assertFalse(bridge.recovery_info(cid,{**options,"model":"wrong-model"})["can_resume"])
                self.assertFalse(bridge.recovery_info(cid,{**options,"use_mcp":True})["can_resume"])
            def second(prompt,endpoint,tools,log,*a,**kw):
                self.assertIn(goal,prompt)
                registry=ToolRegistry(tools,log,tools.stopped)
                denied=registry.execute(action)
                self.assertIn("Do not replay",denied)
                self.assertIn("Do not replay",registry.execute({"action":"write_file","path":"OUTPUT.TXT","content":"unwanted replacement"}))
                self.assertEqual(registry.execute({"action":"read_file","path":"output.txt"}),"unique fixture output")
                return "Verified existing output, no write replayed."
            with patch("desktop_shell.agent_run",side_effect=second):
                r=bridge.start_task("/resume",options,cid);self.assertTrue(r.get("ok"),r)
                done=wait("done");self.assertEqual(done["state"],"complete",backlog)
            self.assertEqual((ws/"output.txt").stat().st_mtime_ns,before)
            self.assertFalse(any(x.get("kind")=="approval" for x in backlog))
            new=json.loads((data/"task-journals"/(r["task_id"]+".json")).read_text())
            self.assertEqual([o["name"] for o in new["operations"]],["read_file"])
            self.assertEqual(len(new["inherited"]),1)
            self.assertNotIn("unique fixture output",json.dumps(new))
            self.assertFalse(bridge.recovery_info(cid,options)["available"])
            with patch("desktop_shell.agent_run",side_effect=AssertionError("no model call")):
                no_resume=bridge.start_task("/resume",options,cid)
                self.assertIn("No interrupted task",no_resume["error"])

    def test_completed_move_receipts_survive_resume_and_detect_changes(self):
        import time
        from desktop_shell import Bridge
        from credential_store import InMemoryCredentialStore
        from permission_policy import STRICT
        from tool_plugins import ToolRegistry
        from agent_engine import IncompleteAnswer
        for scenario in ("unchanged","changed","unsettled"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as td:
                root=Path(td).resolve();ws=root/"work";ws.mkdir();data=root/"data"
                (ws/"a.txt").write_text("a",encoding="utf8")
                (ws/"b.txt").write_text("b",encoding="utf8")
                backend=InMemoryCredentialStore()
                bridge=Bridge(data_dir=data,credential_backend=backend)
                bridge.add_workspace(str(ws))
                bridge.save_provider({"id":"fixture","kind":"custom","name":"Fixture","base_url":"http://127.0.0.1:12345/v1","credential_mode":"none","selected_model":"fixture"})
                cid=bridge.create_conversation(str(ws))["conversation"]["id"]
                options={"workspace":str(ws),"mode":STRICT,"provider_id":"fixture","model":"fixture","use_mcp":False}
                moves={"action":"organize_files","moves":[{"source":"a.txt","destination":"done/a.txt"},{"source":"b.txt","destination":"done/b.txt"}]}
                def wait(kind):
                    end=time.monotonic()+10
                    while time.monotonic()<end:
                        for event in bridge.poll():
                            if event.get("kind")==kind:return event
                        time.sleep(.02)
                    self.fail("Missing event "+kind)
                def first(prompt,endpoint,tools,log,*a,**kw):
                    reg=ToolRegistry(tools,log,tools.stopped)
                    reg.execute(moves)
                    # The proof must exist before finish_turn writes the reply.
                    cp=bridge._history.load(cid)["checkpoint"]
                    self.assertEqual(cp["state"],"running")
                    self.assertEqual(len(cp["evidence"]["moves"]),2)
                    self.assertEqual({m["sources"][0] for m in cp["evidence"]["moves"]},{"a.txt","b.txt"})
                    raise IncompleteAnswer("connection failed after move")
                with patch("desktop_shell.agent_run",side_effect=first):
                    r=bridge.start_task("organize files",options,cid);self.assertTrue(r.get("ok"),r)
                    bridge.answer(wait("approval")["id"],True)
                    self.assertEqual(wait("done")["state"],"failed")
                self.assertTrue((ws/"done/a.txt").exists())
                # Simulate a hard process exit after receipt persistence but
                # before finish_turn: no final assistant message exists.
                saved=bridge._history.load(cid)
                saved["messages"].pop()
                saved["checkpoint"]["state"]="running"
                bridge._history.save(saved)
                if scenario=="changed":(ws/"b.txt").write_text("recreated",encoding="utf8")
                if scenario=="unsettled":
                    jp=data/"task-journals"/(r["task_id"]+".json")
                    record=json.loads(jp.read_text("utf8"))
                    record["operations"][0]["state"]="started"
                    record["state"]="running"
                    jp.write_text(json.dumps(record),encoding="utf8")
                bridge=Bridge(data_dir=data,credential_backend=backend)
                calls=[]
                def resumed(prompt,endpoint,tools,log,*a,**kw):
                    reg=ToolRegistry(tools,log,tools.stopped)
                    calls.append(reg.execute(moves))
                    return "Checked previous task."
                with patch("desktop_shell.agent_run",side_effect=resumed):
                    r=bridge.start_task("/resume",options,cid);self.assertTrue(r.get("ok"),r)
                    self.assertEqual(wait("done")["state"],"complete" if scenario=="unchanged" else "paused")
                self.assertTrue(calls and "Do not replay" in calls[0])
                self.assertEqual((ws/"done/a.txt").read_text(),"a")
                self.assertEqual((ws/"done/b.txt").read_text(),"b")

    def test_receipt_persistence_failure_blocks_further_dispatch(self):
        from tool_plugins import ToolRegistry
        from unittest.mock import Mock
        class Executor:
            file_receipt_failed=True
            act=Mock()
        reg=ToolRegistry(Executor(),lambda text:None,lambda:False)
        self.assertIn("do not retry",reg.execute({"action":"write_file","path":"x.txt","content":"new"}))
        Executor.act.assert_not_called()

    def test_storage_failure_does_not_execute(self):
        from tool_plugins import ToolRegistry
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as td:
            j=TaskJournal(td,"t-1-aabbcc","a",{})
            class Executor:
                task_journal=j
                act=Mock()
            reg=ToolRegistry(Executor(),lambda text:None,lambda:False)
            with patch("task_journal.os.replace",side_effect=OSError("fixture")):
                with self.assertRaises(OSError):reg.execute({"action":"run_command","command":"fixture"})
            Executor.act.assert_not_called()

if __name__=="__main__":unittest.main()
