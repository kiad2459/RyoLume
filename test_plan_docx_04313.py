"""Plan/Responses account route uses the same selected-DOCX scheduler; no live auth."""
import base64,json,re,tempfile,unittest
from pathlib import Path
import httpx
from benchmarks.docx_budget import sample,receipts,respond,wait,GOAL
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import STRICT
from test_plan_bridge import FakeAccounts,PID

class DocAccounts(FakeAccounts):
    def factory(self):
        def handle(req):
            body=json.loads(req.content)
            self.calls.append((str(req.url),body,req.headers["Authorization"]))
            assert not(set(body)&{"tools","max_output_tokens"}),body.keys()
            _,_,raw=respond("POST","/responses",{"messages":body["input"]},len(self.calls))
            reply=json.loads(raw)["choices"][0]["message"]["content"]
            events=[{"type":"response.output_text.delta","delta":reply},
                    {"type":"response.completed","response":{"status":"completed","usage":None}}]
            return httpx.Response(200,text="".join("data: "+json.dumps(e)+"\n\n" for e in events))
        return httpx.Client(transport=httpx.MockTransport(handle),follow_redirects=False)

class PlanDocument(unittest.TestCase):
    def setup_job(self,amount=80000):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name);ws=root/"workspace";ws.mkdir()
        b=Bridge(root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        b._plan=DocAccounts();self.assertTrue(b.plan_login().get("ok"))
        p=b._config["providers"][0]
        b.add_workspace(str(ws));cid=b.create_conversation(str(ws))["conversation"]["id"]
        opts=dict(workspace=str(ws),mode=STRICT,provider_id=p["id"],model=p["selected_model"],use_mcp=False)
        item=b.add_attachment(cid,"survey.docx",base64.b64encode(sample(amount)[0]).decode())["attachment"]
        ids=[item["id"]]
        args=dict(opts,attachment_ids=ids,attachment_send=dict(cid=cid,workspace=str(ws),mode=STRICT,ids=ids,provider=p["id"],base=p["base_url"],model=p["selected_model"]))
        return b,cid,opts,args
    def test_plan_long_docx_coverage_and_metering(self):
        b,cid,opts,args=self.setup_job()
        self.assertTrue(b.start_task(GOAL,args,cid).get("ok"))
        events={e["kind"]:e["value"] for e in wait(b)}
        m=events["metrics"]
        self.assertEqual(m["state"],"complete")
        self.assertGreater(len(b._plan.calls),1)
        self.assertEqual(receipts(events["reply"]),set(range(400)))
        self.assertEqual(m["document"]["covered_chars"],m["document"]["selected_chars"])
        self.assertEqual(m["api_calls"],len(b._plan.calls))
        self.assertGreater(m["budget"]["estimated_tokens"],0)
    def test_plan_hard_call_pause_can_resume_and_logout_revokes(self):
        b,cid,opts,args=self.setup_job()
        self.assertTrue(b.save_preferences({"budgets":{"max_model_requests":2}}).get("ok"))
        self.assertTrue(b.start_task(GOAL,args,cid).get("ok"))
        events={e["kind"]:e["value"] for e in wait(b)}
        self.assertEqual(events["metrics"]["state"],"budget_exceeded")
        info=b.recovery_info(cid,opts)
        self.assertTrue(info.get("can_resume"),info)
        self.assertEqual(info["coverage"]["done"],2)
        action=dict(ticket=info["ticket"],root=info["root"],field=info["extension"]["field"],amount=info["extension"]["amount"])
        self.assertTrue(b.start_task("/resume",dict(opts,document_continue=action),cid).get("ok"))
        events={e["kind"]:e["value"] for e in wait(b)}
        self.assertEqual(events["metrics"]["state"],"complete")
        self.assertEqual(receipts(events["reply"]),set(range(400)))
        all_inputs=json.dumps([body for _,body,_ in b._plan.calls],ensure_ascii=False)
        for i in range(400):self.assertEqual(all_inputs.count(f"END{i:05d}"),1)
        self.assertTrue(b.plan_logout(PID).get("ok"))
        self.assertFalse(b.recovery_info(cid,opts).get("can_resume"))
    def test_plan_logout_invalidates_paused_document_even_after_same_registration_returns(self):
        b,cid,opts,args=self.setup_job()
        self.assertTrue(b.save_preferences({"budgets":{"max_model_requests":1}}).get("ok"))
        self.assertTrue(b.start_task(GOAL,args,cid).get("ok"))
        wait(b)
        info=b.recovery_info(cid,opts)
        self.assertTrue(info.get("can_resume"),info)
        sent=len(b._plan.calls)
        self.assertTrue(b.plan_logout(PID).get("ok"))
        self.assertFalse(b.recovery_info(cid,opts).get("can_resume"))
        self.assertTrue(b.plan_login(PID).get("ok"))
        self.assertFalse(b.recovery_info(cid,opts).get("can_resume"))
        self.assertEqual(len(b._plan.calls),sent)

    def test_plan_without_output_cap_does_not_exceed_explicit_token_budget(self):
        b,cid,opts,args=self.setup_job(1000)
        self.assertTrue(b.save_preferences({"budgets":{"max_total_tokens":50000}}).get("ok"))
        self.assertTrue(b.start_task(GOAL,args,cid).get("ok"))
        events={e["kind"]:e["value"] for e in wait(b)}
        self.assertEqual(events["metrics"]["state"],"budget_exceeded")
        self.assertEqual(b._plan.calls,[])
