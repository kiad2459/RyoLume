"""Local HTTP acceptance for economical group collaboration; no paid requests."""
import json
import tempfile
import unittest
from agent_studio import AgentStudio, StudioError
from agent_studio_ui import StudioAPI
from test_agent_studio import provider, SKILL, reply
from test_streaming import fixture


class LeanGroupTests(unittest.TestCase):
    def test_lean_selects_only_needed_specialist_and_keeps_evidence(self):
        workers=[]
        def manager(h, req):
            if "Stage: planning" in req[-1]["messages"][0]["content"]:
                reply(h,json.dumps({"assignments":[{"agent_id":workers[0],"task":"Verify source"}]}))
            else: reply(h,"Verified conclusion")
        with tempfile.TemporaryDirectory() as d, fixture(manager) as (murl, mc), fixture(lambda h,r:reply(h,"Evidence confirmed")) as (aurl, ac), fixture(lambda h,r:reply(h,"Unneeded")) as (burl, bc):
            s=AgentStudio(d)
            m=s.create_agent("Manager","Coordinate",SKILL,provider(murl,"m"),"manager")
            a=s.create_agent("Researcher","Check evidence",SKILL,provider(aurl,"a"))
            b=s.create_agent("Reviewer","Review prose",SKILL,provider(burl,"b"))
            workers.extend([a["id"],b["id"]])
            gid=s.create_group("Team",m["id"],[m["id"],*workers])["id"]
            old=s.run_group(gid,"Verify source",s.roster(gid),6)
            self.assertEqual(old["status"],"discussion_complete")
            old_counts=(len(mc),len(ac),len(bc))
            self.assertEqual(old_counts,(2,2,1))
            def payload_bytes(rows):
                return sum(len(json.dumps(r,ensure_ascii=False,separators=(",",":")).encode("utf8")) for r in rows)
            old_bytes=payload_bytes(mc+ac+bc)
            result=s.run_group(gid,"Verify source",s.roster(gid),3,mode="lean")
            self.assertEqual(result["status"],"discussion_complete")
            self.assertEqual(result["result"],old["result"])
            self.assertEqual(result["calls"],3)
            self.assertEqual((len(mc)-old_counts[0],len(ac)-old_counts[1],len(bc)-old_counts[2]),(2,1,0))
            lean_bytes=payload_bytes(mc[old_counts[0]:]+ac[old_counts[1]:]+bc[old_counts[2]:])
            self.assertLess(lean_bytes,old_bytes)
            print(f"Lean group fixture: {old['calls']} -> {result['calls']} model requests; "
                  f"{old_bytes} -> {lean_bytes} request JSON bytes; both successful.")
            self.assertIn("Evidence confirmed",mc[-1]["messages"][1]["content"])
            latest=s.get_group(gid)
            self.assertEqual(latest["collaboration_mode"],"lean")
            phases=[x["phase"] for x in latest["messages"] if x["run_id"]==latest["run_id"]]
            self.assertNotIn("discussion",phases)
            self.assertIn("assigned",phases)
            self.assertIn("synthesis",phases)
            # The same verified artifact path remains available.
            from studio_task_graph import build_plan,execute
            self.assertEqual(execute(s,gid,build_plan(s,gid))["state"],"verified")

    def test_lean_rejects_over_budget_plan_before_contacting_specialists(self):
        ids=[]
        def manager(h,req):
            reply(h,json.dumps({"assignments":[{"agent_id":x,"task":"Verify"} for x in ids]}))
        with tempfile.TemporaryDirectory() as d, fixture(manager) as (murl, mc), fixture(lambda h,r:reply(h,"unexpected")) as (wurl,wc):
            s=AgentStudio(d)
            m=s.create_agent("Manager","Coordinate",SKILL,provider(murl,"m"),"manager")
            for name in ("Researcher","Reviewer"):
                ids.append(s.create_agent(name,"Verify",SKILL,provider(wurl,"w"))["id"])
            gid=s.create_group("Team",m["id"],[m["id"],*ids])["id"]
            with self.assertRaises(StudioError):
                s.run_group(gid,"Verify",s.roster(gid),3,mode="unknown")
            self.assertFalse(mc)
            result=s.run_group(gid,"Verify",s.roster(gid),3,mode="lean")
            self.assertEqual(result["status"],"failed")
            self.assertEqual(len(mc),1)
            self.assertEqual(wc,[])
            self.assertEqual(result["calls"],1)

    def test_lean_rejects_configured_secret_inside_catalogue(self):
        with tempfile.TemporaryDirectory() as d, fixture(lambda h,r:reply(h,"unexpected")) as (url,calls):
            s=AgentStudio(d)
            m=s.create_agent("Manager","Coordinate",SKILL,provider(url,"m"),"manager")
            a=s.create_agent("Worker","Check token fake-credential-12345",SKILL,provider(url,"a","session"))
            s.set_key(a["id"],"fake-credential-12345")
            gid=s.create_group("Team",m["id"],[m["id"],a["id"]])["id"]
            with self.assertRaises(StudioError):
                s.run_group(gid,"Verify",s.roster(gid),3,mode="lean")
            self.assertFalse(calls)

if __name__=="__main__":
    unittest.main()
