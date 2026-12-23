import json,time,tempfile,unittest
from pathlib import Path
import httpx
from chatgpt_plan import PlanProtocol,PlanSession,SCOPES,RESOURCE
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import STRICT

PID="a"*32
PID2="b"*32

class FakeAccounts:
    def __init__(self):
        self.vault=self
        self.rows={}
        self.calls=[]
        self.by_account={}
    def registrations(self):
        return [{"id":k,"label":"Account "+k[0],"connected":True} for k in self.rows]
    def login(self,pid):
        pid=pid or (PID if not self.rows else PID2)
        self.rows[pid]=PlanSession("client-"+pid[0],"subject-"+pid[0],"fixture@example.test",
            "private-fixture-access-"+pid[0],"private-fixture-refresh-"+pid[0],"id-fixture",tuple(SCOPES.split()),time.time()+3600)
        return pid
    def get(self,pid):return {"session":self.rows[pid]}
    def session(self,pid):return self.rows[pid]
    def models(self,pid):return [{"id":"fixture-"+pid[0]+"-one","label":"One"},{"id":"fixture-"+pid[0]+"-two","label":"Two"}]
    def protocol(self,http):return PlanProtocol(http)
    def factory(self):
        def handle(req):
            self.calls.append((str(req.url),json.loads(req.content),req.headers["Authorization"]))
            events=[{"type":"response.output_text.delta","delta":"subscription answer"},
                {"type":"response.completed","response":{"status":"completed","usage":{"input_tokens":12,"output_tokens":3,"total_tokens":15}}}]
            return httpx.Response(200,text="".join("data: "+json.dumps(e)+"\n\n" for e in events),headers={"content-type":"text/event-stream"})
        return httpx.Client(transport=httpx.MockTransport(handle),follow_redirects=False)
    def logout(self,pid):
        self.rows.pop(pid,None)

class PlanBridgeTests(unittest.TestCase):
    def test_registration_switch_and_text_route(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            b=Bridge(root/"profile",credential_backend=InMemoryCredentialStore())
            fake=FakeAccounts();b._plan=fake
            self.assertTrue(b.plan_login()["ok"])
            self.assertTrue(b.plan_login()["ok"])
            ids=[p["id"] for p in b._config["providers"]]
            self.assertEqual(ids,["plan-"+PID,"plan-"+PID2])
            self.assertNotIn("private-fixture-access",json.dumps(b.initial()))
            self.assertFalse(b.provider_capabilities(ids[0],"fixture-a-one")["capabilities"]["max_output"]["supported"])
            self.assertIn("error",b.select_provider(ids[1],"not-entitled"))
            self.assertTrue(b.select_provider(ids[1],"fixture-b-two")["ok"])
            self.assertIn("error",b.save_provider({"id":ids[1],"base_url":"https://other.example/v1"}))
            workspace=root/"work";workspace.mkdir()
            b.add_workspace(str(workspace))
            cid=b.create_conversation(str(workspace))["conversation"]["id"]
            opts=dict(workspace=str(workspace),mode=STRICT,provider_id=ids[1],model="fixture-b-two",use_mcp=False)
            self.assertIn("error",b.start_task("生成 Excel 表格",opts,cid))
            self.assertEqual(fake.calls,[])
            self.assertTrue(b.start_task("你好",opts,cid).get("ok"))
            deadline=time.monotonic()+12
            events=[]
            while time.monotonic()<deadline:
                events+=b.poll()
                if any(e["kind"]=="done" for e in events):break
                time.sleep(.02)
            self.assertEqual(next(e["state"] for e in events if e["kind"]=="done"),"complete",events)
            self.assertEqual(len(fake.calls),1)
            url,body,auth=fake.calls[0]
            self.assertEqual(url,RESOURCE+"/responses")
            self.assertEqual(body["model"],"fixture-b-two")
            self.assertEqual(auth,"Bearer private-fixture-access-b")
            self.assertNoSecret(b,events)
            self.assertNotIn("tools",body)
            self.assertEqual(next(e["value"] for e in events if e["kind"]=="metrics")["total_tokens"],15)
            self.assertTrue(b.plan_logout(PID2)["ok"])
            self.assertEqual([p["id"] for p in b._config["providers"]],[ids[0]])
    def assertNoSecret(self,b,events):
        self.assertNotIn("private-fixture-access",json.dumps(events))
        self.assertNotIn("private-fixture-access",(b.data_dir/"settings.json").read_text("utf8"))
