import hashlib,json,tempfile,unittest
from pathlib import Path
from agent_studio import AgentStudio,StudioError
from test_agent_studio import SKILL,provider,reply
from test_streaming import fixture
from studio_task_graph import build_plan,execute
from studio_scoped_tools import prepare,run,latest

def function_reply(h,name,args,cid):
    h.start(False)
    h.send(json.dumps({"id":"fixture-tool","object":"chat.completion","created":1,"model":"review",
             "choices":[{"index":0,"message":{"role":"assistant","content":None,"tool_calls":[{"id":cid,"type":"function","function":{"name":name,"arguments":json.dumps(args)}}]},"finish_reason":"tool_calls"}]}).encode())

class ScopedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.s=AgentStudio(self.tmp);self.ids=[];self.mode="normal"
        def coordinator(h,r):
            if "Stage: planning" in r[-1]["messages"][0]["content"]:
                reply(h,json.dumps({"assignments":[{"agent_id":self.ids[0],"task":"Gather facts"},{"agent_id":self.ids[1],"task":"Review facts"}]}))
            else:reply(h,"Summary from the two specialists.")
        def research(h,r):reply(h,"REAL_RESEARCH_ARTIFACT")
        def review(h,r):
            req=r[-1]
            if not req.get("tools"):reply(h,"Review proposal and text.");return
            n=len([m for m in req["messages"] if m.get("role")=="tool"])
            if self.mode=="forbidden":
                function_reply(h,"shell",{"command":"dir"},"bad");return
            if self.mode=="no_tools":
                reply(h,"I claim to have finished.");return
            if n==0:function_reply(h,"read_approved_artifact",{},"read-1")
            elif n==1:
                if self.mode=="path":
                    function_reply(h,"write_review_report",{"content":"OUT","path":"../escape"},"write-1")
                else:
                    assert "REAL_RESEARCH_ARTIFACT" in req["messages"][-1]["content"]
                    function_reply(h,"write_review_report",{"content":"Independent review of REAL_RESEARCH_ARTIFACT."},"write-1")
            else:reply(h,"Verified report created.")
        c,self.cr=self.enterContext(fixture(coordinator));a,self.ar=self.enterContext(fixture(research));b,self.br=self.enterContext(fixture(review))
        m=self.s.create_agent("Coordinator","Coordinate",SKILL,provider(c,"manager"),"manager")
        x=self.s.create_agent("Research","Research",SKILL,provider(a,"research"))
        y=self.s.create_agent("Review","Review",SKILL,provider(b,"review"),artifact_tools=True)
        self.ids.extend([x["id"],y["id"]]);self.g=self.s.create_group("Team",m["id"],[m["id"],*self.ids]);self.gid=self.g["id"]
        self.assertEqual(self.s.run_group(self.gid,"Review the evidence",self.s.roster(self.gid),6)["status"],"discussion_complete")
        self.assertEqual(execute(self.s,self.gid,build_plan(self.s,self.gid))["state"],"verified")

    def task(self,task="Perform an evidence review"):
        return prepare(self.s,self.gid,self.ids[1],"agent-01.md",task)

    def test_actual_native_tool_calls_and_scoped_output(self):
        plan=self.task()
        self.assertEqual(len(self.br),2)
        result=run(self.s,self.gid,plan)
        self.assertEqual(result["state"],"verified",result)
        self.assertEqual(result["model_requests"],3)
        self.assertEqual([x["tool"] for x in result["events"]],["read_approved_artifact","write_review_report"])
        actual=Path(result["artifact"]["path"]).read_bytes()
        self.assertEqual(hashlib.sha256(actual).hexdigest(),result["artifact"]["sha256"])
        self.assertIn(b"REAL_RESEARCH_ARTIFACT",actual)
        self.assertEqual(len(self.cr),2);self.assertEqual(len(self.ar),2);self.assertEqual(len(self.br),5)
        self.assertEqual({t["function"]["name"] for t in self.br[2]["tools"]},{"read_approved_artifact","write_review_report"})
        self.assertEqual(latest(AgentStudio(self.tmp),self.gid)["state"],"verified")
        with self.assertRaises(StudioError):run(self.s,self.gid,plan)

    def test_tool_permissions_and_exact_approval(self):
        with self.assertRaises(StudioError):prepare(self.s,self.gid,self.ids[0],"agent-01.md","Review")
        with self.assertRaises(StudioError):prepare(self.s,self.gid,self.ids[1],"../private-conversations/a.json","Review")
        p=self.task();p["allowed_tools"].append("shell")
        with self.assertRaises(StudioError):run(self.s,self.gid,p)
        self.assertEqual(len(self.br),2)
        self.assertIsNone(latest(self.s,self.gid))

    def test_unapproved_function_fails_without_writing(self):
        self.mode="forbidden";result=run(self.s,self.gid,self.task())
        self.assertEqual(result["state"],"failed")
        self.assertEqual(result["events"],[])
        self.assertIsNone(result["artifact"])
        self.assertEqual(result["model_requests"],1)

    def test_agent_cannot_claim_done_without_real_tool_result(self):
        self.mode="no_tools";r=run(self.s,self.gid,self.task())
        self.assertEqual(r["state"],"failed");self.assertIsNone(r["artifact"])
        self.assertEqual(r["model_requests"],1)

    def test_model_cannot_choose_output_path(self):
        self.mode="path";r=run(self.s,self.gid,self.task())
        self.assertEqual(r["state"],"failed");self.assertIsNone(r["artifact"])
        self.assertEqual(len(r["events"]),1)
        self.assertEqual(r["events"][0]["tool"],"read_approved_artifact")

if __name__=="__main__":unittest.main()
