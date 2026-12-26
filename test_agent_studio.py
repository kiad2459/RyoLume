import json
from pathlib import Path
import tempfile
import unittest
from agent_studio import AgentStudio, StudioError
from credential_store import CredentialManager, InMemoryCredentialStore
from test_streaming import fixture

SKILL="""---
name: focused-role
description: A single specialist role.
---
Follow your designated responsibility. Be concise and explicitly mark uncertainty.
"""
def provider(base, model, mode="none"):
    return dict(kind="custom",base_url=base,name=model,selected_model=model,credential_mode=mode,request_timeout=10,max_output_tokens=512)

def reply(h,text,model="fixture"):
    h.start(False);h.send(json.dumps(dict(id="r",object="chat.completion",model=model,created=1,choices=[dict(index=0,message=dict(role="assistant",content=text),finish_reason="stop")])).encode())

class StudioTests(unittest.TestCase):
    def test_avatar_persists_and_is_local_only(self):
        with tempfile.TemporaryDirectory() as d:
            s=AgentStudio(d)
            p=provider("http://127.0.0.1:1/v1","m")
            a=s.create_agent("A","Research",SKILL,p,avatar={"color":"cyan","glyph":"search"})
            self.assertEqual(AgentStudio(d).get_agent(a["id"])["avatar"],{"color":"cyan","glyph":"search"})
            before=s._recipient(a)
            b=s.update_agent(a["id"],"A","Research",SKILL,p,"specialist",{"color":"rose","glyph":"pen"})
            self.assertEqual(s._recipient(b),before)
            self.assertEqual(s.update_agent(a["id"],"A","Research",SKILL,p,"specialist")["avatar"],b["avatar"])
            with self.assertRaises(StudioError):
                s.update_agent(a["id"],"A","Research",SKILL,p,"specialist",{"color":"url(https://example.com)","glyph":"pen"})
            self.assertEqual(s.get_agent(a["id"])["avatar"],b["avatar"])

    def test_group_real_model_routing_and_isolation(self):
        worker_ids=[]
        def coord(h,req):
            if "Stage: planning" in req[-1]["messages"][0]["content"]:
                reply(h,json.dumps({"assignments":[{"agent_id":worker_ids[0],"task":"Research only."},{"agent_id":worker_ids[1],"task":"Review only."}]}))
            else:reply(h,"SYNTHESIS")
        def specialist_a(h,req):reply(h,"RESEARCH_OUTPUT")
        def specialist_b(h,req):reply(h,"REVIEW_OUTPUT")
        with tempfile.TemporaryDirectory() as d, fixture(coord) as (c,cr), fixture(specialist_a) as (a,ar), fixture(specialist_b) as (b,br):
            s=AgentStudio(d)
            m=s.create_agent("Coordinator","Divide work",SKILL,provider(c,"manager-model"),"manager")
            x=s.create_agent("Researcher","Evidence research only",SKILL,provider(a,"research-model"))
            y=s.create_agent("Reviewer","Review only",SKILL,provider(b,"review-model"))
            worker_ids.extend([x["id"],y["id"]])
            private=Path(d)/"agents"/x["id"]/"private-conversations"/"private.txt"
            private.write_text("PRIVATE_ONLY_DO_NOT_SHARE")
            g=s.create_group("Lab group",m["id"],[m["id"],x["id"],y["id"]])
            with self.assertRaises(StudioError): s.run_group(g["id"],"One task",[])
            self.assertEqual(len(cr)+len(ar)+len(br),0)
            result=s.run_group(g["id"],"One task",s.roster(g["id"]),6)
            self.assertEqual(result["status"],"discussion_complete")
            self.assertEqual(result["calls"],6)
            self.assertEqual([q["model"] for q in cr],["manager-model"]*2)
            self.assertEqual([q["model"] for q in ar],["research-model"]*2)
            self.assertEqual([q["model"] for q in br],["review-model"]*2)
            self.assertTrue(all("tools" not in q for q in cr+ar+br))
            self.assertNotIn("PRIVATE_ONLY_DO_NOT_SHARE",json.dumps(cr+ar+br))
            self.assertIn("Research only.",ar[1]["messages"][1]["content"])
            self.assertNotIn("Review only.",ar[1]["messages"][1]["content"])
            self.assertIn("Evidence research only",ar[1]["messages"][0]["content"])
            self.assertNotIn("Evidence research only",br[1]["messages"][0]["content"])
            record=AgentStudio(d).get_group(g["id"])
            self.assertEqual(record["status"],"discussion_complete")
            self.assertEqual({row["model"] for row in record["messages"] if row["model"]},{"manager-model","research-model","review-model"})
            self.assertNotIn("PRIVATE_ONLY_DO_NOT_SHARE",json.dumps(record))
    def test_invalid_plan_fails_before_execution(self):
        def coord(h,req):reply(h,json.dumps({"assignments":[{"agent_id":"not-member","task":"Do it"}]}))
        def worker(h,req):reply(h,"proposal")
        with tempfile.TemporaryDirectory() as d,fixture(coord) as (c,cr),fixture(worker) as (w,wr):
            s=AgentStudio(d);m=s.create_agent("M","Coordinate",SKILL,provider(c,"m"),"manager");a=s.create_agent("A","Review",SKILL,provider(w,"a"))
            g=s.create_group("G",m["id"],[m["id"],a["id"]])
            result=s.run_group(g["id"],"Task",s.roster(g["id"]),4)
            self.assertEqual(result["status"],"failed");self.assertEqual(len(wr),1);self.assertEqual(len(cr),1)
    def test_independent_credentials_and_revision(self):
        with tempfile.TemporaryDirectory() as d:
            creds=CredentialManager(InMemoryCredentialStore());s=AgentStudio(d,creds)
            a=s.create_agent("A","Research",SKILL,provider("https://example.com/v1","a","session"))
            b=s.create_agent("B","Review",SKILL,provider("https://example.net/v1","b","session"))
            s.set_key(a["id"],"test-only-a-credential");s.set_key(b["id"],"test-only-b-credential")
            self.assertNotEqual(creds.get(a["id"],"session"),creds.get(b["id"],"session"))
            self.assertNotIn("test-only",json.dumps(s.list_agents()))
            s.update_agent(a["id"],"A","Research",SKILL,provider("https://example.org/v1","c","session"),"specialist")
            self.assertEqual(creds.get(a["id"],"session"),"")
            self.assertEqual(creds.get(b["id"],"session"),"test-only-b-credential")
            self.assertRaises(StudioError,s.get_agent,"../settings")
            self.assertRaises(StudioError,s.create_agent,"A","Research",SKILL,provider("http://127.0.0.1:1/v1","x"))
    def test_group_roles_and_budget(self):
        with tempfile.TemporaryDirectory() as d:
            s=AgentStudio(d)
            m=s.create_agent("M","Coordinate",SKILL,provider("http://127.0.0.1:1/v1","m"),"manager")
            a=s.create_agent("A","Review",SKILL,provider("http://127.0.0.1:2/v1","a"))
            self.assertRaises(StudioError,s.create_group,"invalid",a["id"],[m["id"],a["id"]])
            g=s.create_group("valid",m["id"],[m["id"],a["id"]])
            self.assertRaises(StudioError,s.run_group,g["id"],"Test",s.roster(g["id"]),3)
            self.assertRaises(StudioError,s.archive_agent,a["id"])
    def test_independent_private_chats(self):
        def service(h,req):reply(h,"PRIVATE REPLY")
        with tempfile.TemporaryDirectory() as d, fixture(service) as (base,requests):
            s=AgentStudio(d)
            a=s.create_agent("A","Research",SKILL,provider(base,"research-model"))
            b=s.create_agent("B","Review",SKILL,provider(base,"review-model"))
            ca=s.new_private_chat(a["id"]);cb=s.new_private_chat(b["id"])
            result=s.chat_agent(a["id"],ca["id"],"ONLY_A_PRIVATE",s._recipient(a))
            self.assertEqual(result["status"],"discussion_complete")
            result=s.chat_agent(b["id"],cb["id"],"ONLY_B_PRIVATE",s._recipient(b))
            self.assertEqual(result["status"],"discussion_complete")
            self.assertIn("ONLY_A_PRIVATE",json.dumps(s.get_private_chat(a["id"],ca["id"])))
            self.assertNotIn("ONLY_A_PRIVATE",json.dumps(s.get_private_chat(b["id"],cb["id"])))
            self.assertNotIn("ONLY_A_PRIVATE",json.dumps(requests[1]))
            self.assertEqual([r["model"] for r in requests],["research-model","review-model"])
            self.assertRaises(StudioError,s.get_private_chat,b["id"],ca["id"])
            new=s.update_agent(a["id"],"A","Research",SKILL,provider(base,"CHANGED"),"specialist")
            self.assertRaises(StudioError,s.chat_agent,a["id"],ca["id"],"Continue",s._recipient(new))
            self.assertEqual(len(requests),2)
if __name__=="__main__":unittest.main()
