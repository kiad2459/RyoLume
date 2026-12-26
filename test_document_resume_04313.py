"""Checkpoint privacy, rejection, interruption and scope isolation. Synthetic only."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.docx_budget import GOAL, attach, receipts, respond, sample, setup, wait
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from test_desktop_v02 import HttpFixture, json_http


def approval(info,amount=None):
    value=dict(ticket=info["ticket"],root=info["root"])
    extra=info["extension"]
    if extra:
        value.update(field=extra["field"],amount=extra["amount"] if amount is None else amount)
    return value


def continue_in_fresh_process(profile,cid,opts):
    b=Bridge(Path(profile),credential_backend=InMemoryCredentialStore(),seed_bundle=False)
    info=b.recovery_info(cid,opts)
    assert info["can_resume"] and info["coverage"]["done"]==2
    args=dict(opts,document_continue=approval(info))
    assert b.start_task("/resume",args,cid).get("ok")
    events={e["kind"]:e["value"] for e in wait(b)}
    m=events["metrics"]
    assert receipts(events["reply"])==set(range(400))
    assert m["state"]=="complete" and m["budget"]["continuation"]==1
    assert not b.recovery_info(cid,opts)["available"]
    assert b._config["budgets"]["max_model_requests"]==2
    assert not list(b._documents.root.glob("*"))
    assert "error" in b.start_task("/resume",args,cid)
    print(json.dumps({"total_calls":m["budget"]["requests_started"],"resumed_calls":m["api_calls"]}))


class Recovery(unittest.TestCase):
    def fixture(self,handler=respond,limits=None,cap=128000):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.server=HttpFixture(handler)
        self.addCleanup(self.server.close)
        self.b,self.cid,self.opts=setup(self.root,self.server.url,cap)
        if limits is None:limits={"max_model_requests":2}
        if limits:self.assertTrue(self.b.save_preferences({"budgets":limits}).get("ok"))

    def run_task(self,amount=80000):
        opts=attach(self.b,self.cid,self.opts,sample(amount)[0])
        result=self.b.start_task(GOAL,opts,self.cid)
        self.assertTrue(result.get("ok"),result)
        events={e["kind"]:e["value"] for e in wait(self.b)}
        self.assertFalse(self.b._running)
        return events,self.b.recovery_info(self.cid,self.opts)

    def resume(self,info,amount=None):
        r=self.b.start_task("/resume",dict(self.opts,document_continue=approval(info,amount)),self.cid)
        self.assertTrue(r.get("ok"),r)
        return {e["kind"]:e["value"] for e in wait(self.b)}

    def test_t08_restart_process_add_once_and_no_repeated_text(self):
        self.fixture()
        events,info=self.run_task()
        self.assertEqual(events["metrics"]["state"],"budget_exceeded")
        self.assertEqual(len(self.server.requests),2)
        self.assertEqual(info["coverage"]["done"],2)
        self.assertEqual(info["stop_reason"],"request_budget")
        self.assertTrue(info["can_resume"])
        self.assertIn("2/4",events["reply"])
        self.assertEqual(info["extension"]["amount"],3)
        for arg in ({},dict(document_continue={"ticket":"not-a-ticket"}),
                    dict(document_continue=approval(info,101)),dict(document_continue=approval(info,True))):
            self.assertIn("error",self.b.start_task("/resume",{**self.opts,**arg},self.cid))
        self.assertEqual(len(self.server.requests),2)
        for f in self.b.data_dir.rglob("*"):
            if f.is_file():
                raw=f.read_bytes()
                self.assertNotIn(b"LGH00000",raw)
                self.assertNotIn("本章记录".encode(),raw)
        if os.name=="nt":
            self.assertEqual(len(list(self.b._documents.root.glob("*"))),2)
            code=("import sys,json; from test_document_resume_04313 import continue_in_fresh_process;"
                  "continue_in_fresh_process(sys.argv[1],sys.argv[2],json.loads(sys.argv[3]))")
            out=subprocess.run([sys.executable,"-B","-c",code,str(self.b.data_dir),self.cid,json.dumps(self.opts)],
                               timeout=40,check=True,text=True,capture_output=True)
            self.assertEqual(json.loads(out.stdout),{"total_calls":5,"resumed_calls":3})
        else:
            self.assertFalse(info["durable"])
            self.assertEqual(self.resume(info)["metrics"]["state"],"complete")
        bodies=json.dumps(self.server.requests,ensure_ascii=False)
        for i in range(400):self.assertEqual(bodies.count(f"END{i:05d}"),1)
        self.assertEqual(len(self.server.requests),5)

    def test_t08_hard_tokens_carry_usage_and_only_resume_remaining(self):
        def measured(method,path,body,n):
            code,headers,data=respond(method,path,body,n)
            obj=json.loads(data)
            obj["usage"]={"prompt_tokens":6000,"completion_tokens":100,"total_tokens":6100}
            return json_http(obj)
        self.fixture(measured,{"max_total_tokens":9000})
        events,info=self.run_task(20000)
        self.assertEqual(events["metrics"]["state"],"budget_exceeded")
        self.assertEqual(info["stop_reason"],"token_budget")
        self.assertEqual(info["remaining"],2900)
        self.assertEqual(info["actual"],6100)
        self.assertEqual(len(self.server.requests),1)
        events=self.resume(info,50000)
        self.assertEqual(events["metrics"]["state"],"complete")
        self.assertEqual(receipts(events["reply"]),set(range(100)))
        self.assertEqual(events["metrics"]["budget"]["observed_total_tokens"],6100*len(self.server.requests))
        self.assertEqual(str(self.server.requests).count("LGH00000"),1)
        self.assertEqual(self.b._config["budgets"]["max_total_tokens"],9000)

    def test_t08_zero_dispatch_budget_resumes_without_reupload(self):
        self.fixture(limits={"max_total_tokens":500})
        events,info=self.run_task(20000)
        self.assertEqual(info["dispatched"],0)
        self.assertIn("尚未向模型发送",events["reply"])
        self.assertFalse(self.server.requests)
        self.assertTrue(info["can_resume"])
        self.assertEqual(info["coverage"]["done"],0)
        result=self.resume(info,50000)
        self.assertTrue(self.server.requests)
        self.assertEqual(receipts(result["reply"]),set(range(100)))

    def test_t08_short_increment_does_not_loop_or_expand_global_caps(self):
        self.fixture()
        _,info=self.run_task()
        self.assertEqual(self.resume(info,1)["metrics"]["state"],"budget_exceeded")
        again=self.b.recovery_info(self.cid,self.opts)
        self.assertEqual(again["reason"],"already_extended")
        self.assertFalse(again["can_resume"])
        self.assertIn("error",self.b.start_task("/resume",dict(self.opts,document_continue=approval(info)),self.cid))
        self.assertEqual(len(self.server.requests),3)
        self.assertEqual(self.b._config["budgets"]["max_model_requests"],2)
        self.assertTrue(self.b.end_document_task(self.cid,again["task_id"])["ok"])
        self.assertFalse(self.b.recovery_info(self.cid,self.opts)["available"])

    def test_t09_scope_effort_and_revocation_cannot_replay(self):
        self.fixture()
        _,info=self.run_task()
        for change in (dict(model="different"),dict(provider_id="other"),dict(mode="只读规划"),dict(effort="unsupported"),
                       dict(use_mcp=True),dict(attachment_ids=["extra"]),dict(workspace=str(self.root))):
            opts={**self.opts,**change}
            self.assertFalse(self.b.recovery_info(self.cid,opts)["can_resume"],change)
            self.assertIn("error",self.b.start_task("/resume",dict(opts,document_continue=approval(info)),self.cid))
        self.assertTrue(self.b.revoke_all_grants()["ok"])
        self.assertFalse(self.b.recovery_info(self.cid,self.opts)["can_resume"])
        self.assertIn("error",self.b.start_task("/resume",dict(self.opts,document_continue=approval(info)),self.cid))
        self.assertEqual(len(self.server.requests),2)

    def test_t09_changed_same_name_and_protected_source_tamper(self):
        self.fixture()
        _,info=self.run_task()
        if os.name=="nt":
            source=next(self.b._documents.root.glob("*.source"))
            original=source.read_bytes()
            source.write_bytes(original[:-2]+b"00")
            self.assertIn("error",self.b.start_task("/resume",dict(self.opts,document_continue=approval(info)),self.cid))
            source.write_bytes(original)
        different=base64.b64encode(sample(80000,"mixed")[0]).decode()
        added=self.b.add_attachment(self.cid,"survey.docx",different)["attachment"]
        self.b.remove_attachment(self.cid,added["id"])
        self.assertEqual(self.b.recovery_info(self.cid,self.opts)["reason"],"changed")
        self.assertIn("error",self.b.start_task("/resume",dict(self.opts,document_continue=approval(info)),self.cid))
        self.assertEqual(len(self.server.requests),2)

    def test_t09_expiry_and_old_attachment_checkpoint(self):
        self.fixture()
        _,info=self.run_task()
        self.b._documents.clock=lambda:10**11
        self.assertEqual(self.b.recovery_info(self.cid,self.opts)["reason"],"expired")
        conv=self.b._history.load(self.cid)
        conv["checkpoint"].pop("document")
        self.b._history.save(conv)
        self.assertEqual(self.b.recovery_info(self.cid,self.opts)["reason"],"legacy_attachment")
        self.assertIn("error",self.b.start_task("/resume",self.opts,self.cid))
        self.assertEqual(len(self.server.requests),2)

    def test_t09_cancel_and_explicit_continue_no_new_effects(self):
        def handler(method,path,body,n):
            if n==2:self.b.stop()
            return respond(method,path,body,n)
        self.fixture(handler,limits={})
        events,info=self.run_task()
        self.assertEqual(events["metrics"]["state"],"cancelled")
        self.assertGreaterEqual(info["coverage"]["done"],1)
        self.assertEqual(len(self.server.requests),2)
        result=self.resume(info)
        self.assertEqual(result["metrics"]["state"],"complete")
        self.assertEqual(str(self.server.requests).count("LGH00000"),1)
        self.assertFalse(any(r["body"].get("tools") for r in self.server.requests))

    def test_t09_denied_attachment_never_persists_or_sends(self):
        self.fixture()
        p=dict(id="remote",kind="custom",name="test",base_url="https://example.invalid/v1",
               selected_model="fixture",credential_mode="windows")
        self.b.save_provider(p,"not-a-secret")
        aid=self.b.add_attachment(self.cid,"survey.docx",base64.b64encode(sample(20000)[0]).decode())["attachment"]["id"]
        cfg=dict(self.opts,provider_id="remote",model="fixture",attachment_ids=[aid])
        with patch.object(self.b,"_ask",return_value=False),patch("desktop_shell.agent_run") as run:
            self.assertTrue(self.b.start_task(GOAL,cfg,self.cid)["ok"])
            self.assertEqual(next(e for e in wait(self.b) if e["kind"]=="done")["state"],"cancelled")
        run.assert_not_called()
        self.assertFalse(self.server.requests)
        self.assertFalse(list(self.b._documents.root.glob("*")))

    def test_t09_disallow_unverified_effects(self):
        self.fixture()
        _,info=self.run_task()
        conv=self.b._history.load(self.cid)
        conv["checkpoint"]["evidence"]={"files":[],"moves":[]}
        self.b._history.save(conv)
        self.assertEqual(self.b.recovery_info(self.cid,self.opts)["reason"],"effects")
        self.assertIn("error",self.b.start_task("/resume",dict(self.opts,document_continue=approval(info)),self.cid))
        self.assertEqual(len(self.server.requests),2)
