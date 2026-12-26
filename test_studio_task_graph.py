import hashlib, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from agent_studio import AgentStudio, StudioError
from test_agent_studio import SKILL, provider, reply
from test_streaming import fixture
from studio_task_graph import build_plan, execute, status, _write

class TaskGraphTests(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.s=AgentStudio(self.tmp)
        ids=[]
        def manager(h,r):
            if "Stage: planning" in r[-1]["messages"][0]["content"]:
                reply(h,json.dumps({"assignments":[{"agent_id":ids[0],"task":"Research facts"},{"agent_id":ids[1],"task":"Review facts"}]}))
            else:reply(h,"Coordinator report from research and review.")
        def research(h,r):reply(h,"Research output: observed facts.")
        def review(h,r):reply(h,"Review output: independent review.")
        (c,self.cr)=self.enterContext(fixture(manager))
        (a,self.ar)=self.enterContext(fixture(research))
        (b,self.br)=self.enterContext(fixture(review))
        m=self.s.create_agent("Coordinator","Manage",SKILL,provider(c,"manager"),"manager")
        x=self.s.create_agent("Research","Research",SKILL,provider(a,"research"));y=self.s.create_agent("Review","Review",SKILL,provider(b,"review"))
        ids.extend([x["id"],y["id"]])
        self.g=self.s.create_group("Group",m["id"],[m["id"],*ids])
        self.gid=self.g["id"]
        self.assertEqual(self.s.run_group(self.gid,"Review evidence",self.s.roster(self.gid),6)["status"],"discussion_complete")

    def test_exact_review_actual_artifacts_and_no_replay(self):
        p=build_plan(self.s,self.gid)
        self.assertEqual(len(p["nodes"]),6)
        self.assertEqual(status(self.s,self.gid),None)
        self.assertEqual(p["nodes"][-2]["depends_on"],["verify-01","verify-02"])
        changed=json.loads(json.dumps(p));changed["nodes"][0]["filename"]="../stolen.txt"
        with self.assertRaises(StudioError):execute(self.s,self.gid,changed)
        self.assertIsNone(status(self.s,self.gid))
        res=execute(self.s,self.gid,p)
        self.assertEqual(res["state"],"verified")
        self.assertEqual(len(self.cr)+len(self.ar)+len(self.br),6)
        out=Path(res["output_directory"])
        self.assertEqual({f.name for f in out.iterdir()},{"agent-01.md","agent-02.md","coordinator-summary.md"})
        for n in res["nodes"]:
            raw=Path(n["evidence"]["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),n["sha256"])
            self.assertEqual(n["state"],"verified")
        self.assertEqual((out/"agent-01.md").read_text("utf8"),"Research output: observed facts.")
        self.assertEqual(status(AgentStudio(self.tmp),self.gid)["state"],"verified")
        with self.assertRaises(StudioError):execute(self.s,self.gid,p)
        self.assertEqual(len(self.cr)+len(self.ar)+len(self.br),6)

    def test_readback_detects_changed_file_and_blocks_dependencies(self):
        p=build_plan(self.s,self.gid)
        changed=False
        def write(path,data):
            nonlocal changed
            _write(path,data)
            if data["nodes"][0]["state"]=="verified" and not changed:
                changed=True
                (Path(data["output_directory"])/"agent-01.md").write_text("changed externally","utf8")
        with patch("studio_task_graph._write",side_effect=write):
            res=execute(self.s,self.gid,p)
        # Independent branch may still finish; the summary must not run on invalid proof.
        self.assertEqual(res["state"],"partial")
        states={n["id"]:n["state"] for n in res["nodes"]}
        self.assertEqual(states["verify-01"],"failed")
        self.assertEqual(states["write-02"],"verified")
        self.assertEqual(states["verify-02"],"verified")
        self.assertEqual(states["write-03"],"blocked");self.assertEqual(states["verify-03"],"blocked")
        self.assertFalse((Path(res["output_directory"])/"coordinator-summary.md").exists())

    def test_cancel_blocks_remaining_nodes(self):
        p=build_plan(self.s,self.gid)
        dispatched=set()
        def write(path,data):
            _write(path,data)
            if data["nodes"][0]["state"]=="verified" and not dispatched:
                dispatched.update(n["id"] for n in data["nodes"] if n.get("attempt")==1)
                self.s.cancel(self.gid)
        with patch("studio_task_graph._write",side_effect=write):res=execute(self.s,self.gid,p)
        self.assertEqual(res["state"],"cancelled")
        self.assertEqual(res["nodes"][0]["state"],"verified")
        self.assertTrue(dispatched)
        self.assertEqual(dispatched,{n["id"] for n in res["nodes"] if n.get("attempt")==1})
        self.assertTrue(all(n["state"] in ("verified","cancelled","blocked") for n in res["nodes"]))
        self.assertFalse(self.s._running)
        self.assertFalse((Path(res["output_directory"])/"coordinator-summary.md").exists())
        self.assertLessEqual(len(list(Path(res["output_directory"]).iterdir())),2)

    def test_two_actual_artifact_writes_overlap(self):
        import threading
        import studio_scheduler
        original=studio_scheduler.verify_file_readback
        barrier=threading.Barrier(2)
        seen=set();guard=threading.Lock()
        def readback(directory,filename,**kw):
            if filename in ("agent-01.md","agent-02.md"):
                with guard:
                    first=filename not in seen;seen.add(filename)
                if first:barrier.wait(timeout=3)
            return original(directory,filename,**kw)
        with patch("studio_scheduler.verify_file_readback",side_effect=readback):
            rec=execute(self.s,self.gid,build_plan(self.s,self.gid))
        self.assertEqual(rec["state"],"verified")
        self.assertEqual(seen,{"agent-01.md","agent-02.md"})
        self.assertEqual(rec["scheduler_workers"],2)
        self.assertEqual(rec["scheduler_operations"],6)

    def test_changed_roster_rejects_stale_plan(self):
        p=build_plan(self.s,self.gid)
        self.s.update_group(self.gid,"Changed",self.g["manager"],self.g["members"][:2])
        with self.assertRaises(StudioError):execute(self.s,self.gid,p)
        self.assertIsNone(status(self.s,self.gid))

if __name__=="__main__":unittest.main()
