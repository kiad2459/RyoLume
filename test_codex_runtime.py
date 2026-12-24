"""No model accounts, entitlement lookups or external endpoints."""
from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import codex_runtime as runtime
import codex_transport as transport
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import PLAN,STRICT
from rate_limit import AgentCancelled
from task_metrics import TaskMetrics
from test_plan_bridge import FakeAccounts,PID


def notice(method,**fields):
    return dict(method=method,params=dict(threadId="thread",turnId="turn",**fields))


def usage(total=20):
    return notice("thread/tokenUsage/updated",tokenUsage={
        "last":{"inputTokens":16,"outputTokens":4,"totalTokens":20,"cachedInputTokens":3},
        "total":{"inputTokens":total*4//5,"outputTokens":total//5,"totalTokens":total},
        "modelContextWindow":4096})


def answer(text="ok",total=20):
    return [notice("item/agentMessage/delta",itemId="msg",delta=text),
            notice("item/completed",item=dict(type="agentMessage",id="msg",text=text,phase="final_answer")),
            usage(total),notice("turn/completed",turn=dict(id="turn",status="completed"))]


def call(name="read_file",cid="call",**args):
    return dict(notice("item/tool/call",callId=cid,tool=name,arguments=args),id=cid+"-req")


class Script:
    def __init__(self):
        self.version="isolated-test"
        self.digest="test-digest"
        self.process=Mock()
        self.process.poll.return_value=None
        self.out=[]
        self.inputs=[]
        self.requests=[]
        self.isolated=True
        self.sessions=[]
        self.interrupts=[]
        self.models=["fixture-a-one","fixture-a-two"]
    @contextmanager
    def server(self,stopped,session=None):
        self.stopped=stopped
        self.sessions.append(session is not None)
        yield self
    def request(self,method,params):
        self.requests.append((method,params))
        if method=="model/list":
            return {"data":[dict(model=name,hidden=False,serviceTiers=[{"id":"priority"}],
                      supportedReasoningEfforts=[{"reasoningEffort":v} for v in ("high","ultra","persistent")],
                      defaultReasoningEffort="high") for name in self.models]}
        if method=="thread/start":
            return dict(model=params["model"],thread={"id":"thread"},isolatedDynamicTools=self.isolated,
                modelProvider=transport.PROVIDER,approvalPolicy="on-request",approvalsReviewer="user",
                sandbox={"type":"readOnly","networkAccess":False})
        if method=="turn/start":
            return {"turn":{"id":"turn"}}
        raise AssertionError(method)
    def send(self,msg):
        self.out.append(msg)
    def receive(self,deadline):
        while not self.inputs:
            if self.stopped():
                raise AgentCancelled()
            if time.monotonic()>deadline:
                raise transport.disconnected()
            time.sleep(.005)
        v=self.inputs.pop(0)
        if isinstance(v,Exception):
            raise v
        return v
    def interrupt(self,*ids):
        self.interrupts.append(ids)


class CodexBridgeTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.w=self.root/"project"
        self.w.mkdir()
        self.b=Bridge(self.root/"private",credential_backend=InMemoryCredentialStore())
        self.b._plan=FakeAccounts()
        self.b.plan_login()
        self.b.add_workspace(str(self.w))
        self.cid=self.b.create_conversation(str(self.w))["conversation"]["id"]
        self.opts=dict(workspace=str(self.w),provider_id="plan-"+PID,model="fixture-a-one",
                       mode=STRICT,effort="high",use_mcp=False)
        self.script=Script()
        p=patch.object(runtime,"server",self.script.server)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.b.stop)
    def probe(self):
        return self.b.codex_probe(self.cid,self.opts["workspace"],self.opts["provider_id"],
                                  self.opts["model"],self.opts["mode"])
    def connect(self):
        result=self.probe()
        self.assertTrue(result.get("ok"),result)
        self.opts["codex"]=dict(ticket=result["ticket"],fast=False)
        return result["capabilities"]
    def start(self,text="你好"):
        return self.b.start_task(text,self.opts,self.cid)
    def run_task(self,events,text="你好",approve=True):
        self.script.inputs=events
        self.assertTrue(self.start(text).get("ok"))
        received=[]
        until=time.monotonic()+16
        while time.monotonic()<until:
            for event in self.b.poll():
                received.append(event)
                if event["kind"]=="approval":
                    self.b.answer(event["id"],approve)
                if event["kind"]=="done":
                    self.assertNotIn("private-fixture",json.dumps(received))
                    return event["state"],received
            time.sleep(.01)
        self.fail("worker timeout")
    def auto(self,mode=STRICT):
        return self.b.codex_probe(self.cid,self.opts["workspace"],self.opts["provider_id"],
                                  self.opts["model"],mode,True)

    def test_cached_catalog_has_no_access_grant_and_fresh_ticket(self):
        first=self.auto()
        self.assertFalse(first["cached"])
        self.assertNotIn(first["ticket"],repr(self.b._codex_catalog))
        second=self.auto()
        self.assertTrue(second["cached"])
        self.assertNotEqual(first["ticket"],second["ticket"])
        self.assertEqual(self.script.sessions,[False])
        self.opts["codex"]=dict(ticket=first["ticket"],fast=False)
        self.assertIn("error",self.start())
        self.opts["codex"]=dict(ticket=second["ticket"],fast=False)
        state,_=self.run_task(answer("ok"))
        self.assertEqual(state,"complete")
        self.assertIn("error",self.start())
        self.assertEqual(self.script.sessions,[False,True])
        self.assertFalse(self.auto(PLAN)["cached"])
        self.b.revoke_all_grants()
        self.assertFalse(self.auto(PLAN)["cached"])
        self.b.codex_disconnect()
        self.assertFalse(self.auto(PLAN)["cached"])
        self.assertEqual(self.script.sessions.count(False),4)

    def test_cache_ttl_manual_probe_and_revalidate_model_on_actual_server(self):
        from dataclasses import replace
        self.assertFalse(self.auto()["cached"])
        self.b._codex_catalog=replace(self.b._codex_catalog,expires=time.monotonic()-1)
        self.assertFalse(self.auto()["cached"])
        self.assertFalse(self.probe()["cached"])
        new=self.auto()
        self.assertTrue(new["cached"])
        self.opts["codex"]=dict(ticket=new["ticket"],fast=False)
        self.script.models=[]
        state,events=self.run_task(answer("unreachable"))
        self.assertEqual(state,"failed")
        self.assertNotIn("turn/start",dict(self.script.requests))
        self.assertIsNone(self.b._codex_catalog)
        self.assertNotIn("unreachable",json.dumps(events))

    def test_stop_during_session_refresh_does_not_start_authenticated_runtime(self):
        import threading
        self.connect()
        entered=threading.Event()
        release=threading.Event()
        old=self.b._plan.session
        def refresh(pid):
            entered.set()
            if not release.wait(3):raise RuntimeError("blocked")
            return old(pid)
        with patch.object(self.b._plan,"session",side_effect=refresh):
            try:
                self.assertTrue(self.start()["ok"])
                self.assertTrue(entered.wait(2))
                self.assertTrue(self.b._running)
                self.assertTrue(self.b.stop()["ok"])
            finally:release.set()
            end=time.monotonic()+3
            while self.b._running and time.monotonic()<end:time.sleep(.01)
            self.assertIn("cancelled",[e.get("state") for e in self.b.poll() if e["kind"]=="done"])
            self.assertEqual(self.script.sessions,[False])

    def test_local_probe_is_not_entitlement_or_inference(self):
        caps=self.connect()
        self.assertEqual(caps["levels"],["high"])
        self.assertFalse(caps["fast"] or caps["persistent"] or caps["goal"])
        self.assertEqual(self.script.sessions,[False])
        self.assertEqual([k for k,_ in self.script.requests],["model/list","thread/start"])
        self.assertFalse(self.b._plan.calls)
        self.assertNotIn("fixture@example",json.dumps(caps))
    def test_unisolated_or_unlisted_model_unavailable(self):
        self.script.isolated=False
        self.assertIn("error",self.probe())
        self.script.isolated=True
        self.script.models=[]
        self.assertIn("error",self.probe())
        self.assertFalse(self.b._plan.calls)
    def test_grant_is_single_task_and_scope_bound(self):
        self.connect()
        for key,value in (("mode",PLAN),("effort","persistent"),("effort","ultra"),
                          ("model","fixture-a-two"),("persistent",{}),("use_mcp",True)):
            settings={**self.opts,key:value}
            self.assertIn("error",self.b.start_task("please",settings,self.cid))
        self.assertIn("error",self.b.start_task("hi",self.opts,"elsewhere"))
        self.assertIn("error",self.b.start_task("nothing",self.opts,self.cid,True))
        self.opts["codex"]["fast"]=True
        self.assertIn("error",self.start())
        self.opts["codex"]["fast"]=False
        self.assertFalse(self.b._plan.calls)
        self.assertEqual(self.run_task(answer())[0],"complete")
        self.assertIn("error",self.start())
        self.assertEqual(self.script.sessions,[False,True])
    def test_disconnection_and_revocation_invalidate_selection(self):
        self.connect()
        self.b.revoke_all_grants()
        self.assertIn("error",self.start())
        self.connect()
        self.b.codex_disconnect()
        self.assertIn("error",self.start())
        self.connect()
        self.b.select_provider(self.opts["provider_id"],"fixture-a-two")
        self.assertIn("error",self.start())
        self.assertEqual(self.script.sessions,[False]*3)
    def test_stream_usage_no_tools_or_startup_authorization(self):
        self.connect()
        status,events=self.run_task(answer("hello"))
        self.assertEqual(status,"complete")
        self.assertFalse([e for e in events if e["kind"] in ("approval","tool")])
        self.assertIn("hello",[e["value"] for e in events if e["kind"]=="delta"])
        metrics=next(e["value"] for e in events if e["kind"]=="metrics")
        self.assertEqual((metrics["total_tokens"],metrics["context_length"],metrics["cache_read_tokens"]),(20,4096,3))
        self.assertEqual(metrics["route"],"codex_chat")
        t=dict(self.script.requests)["thread/start"]
        self.assertTrue(t["isolatedDynamicTools"] and t["ephemeral"])
        self.assertEqual(t["dynamicTools"],[])
        self.assertEqual(t["environments"],[])
        self.assertFalse(t["allowProviderModelFallback"])
        self.assertNotIn(str(self.w),json.dumps(self.script.requests))
        self.assertNotIn("private-fixture",json.dumps(self.script.requests))
    def test_approved_read_returns_checked_bytes_after_consent(self):
        self.connect()
        (self.w/"test.txt").write_text("OK-425")
        status,events=self.run_task([call(path="test.txt"),usage(),*answer("done",40)],"读取工作区文件")
        self.assertEqual(status,"complete")
        self.assertEqual(len([e for e in events if e["kind"]=="approval"]),1)
        self.assertIn("OK-425",json.dumps(self.script.out))
        self.assertEqual(self.b.list_task_metrics()["tasks"][0]["api_calls"],2)
    def test_reject_transfer_aborts_without_tool_output(self):
        self.connect()
        status,_=self.run_task([call(path="test.txt")],"读取工作区文件",False)
        self.assertEqual(status,"cancelled")
        self.assertFalse(self.script.out)
        self.assertEqual(self.script.interrupts,[("thread","turn")])
    def test_plan_hides_and_denies_unknown_write(self):
        self.opts["mode"]=PLAN
        self.connect()
        status,events=self.run_task([call("write_file",path="x.txt",content="bad")],"写入工作区")
        self.assertEqual(status,"failed")
        self.assertNotIn("write_file",[t["name"] for t in dict(self.script.requests)["thread/start"]["dynamicTools"]])
        self.assertFalse(any(e["kind"]=="approval" for e in events))
        self.assertFalse((self.w/"x.txt").exists())
    def test_forbidden_runtime_escalation_is_not_forwarded(self):
        self.connect()
        status,events=self.run_task([dict(notice("item/permissions/requestApproval"),id=1)])
        self.assertEqual(status,"failed")
        self.assertTrue(self.script.interrupts)
        self.assertFalse(any(e["kind"]=="approval" for e in events))
    def test_stale_notification_and_duplicate_tool_fail_closed(self):
        self.connect()
        bad=call(path="test.txt")
        bad["params"]["turnId"]="stale"
        self.assertEqual(self.run_task([bad],"读取工作区")[0],"failed")
        self.assertFalse(self.script.out)
        self.connect()
        self.assertEqual(self.run_task([call(path="test.txt"),call(path="test.txt")],"读取工作区")[0],"failed")
        self.assertEqual(len(self.script.out),1)
    def test_empty_failed_or_disconnected_turn_cannot_complete(self):
        for events in [[notice("turn/completed",turn=dict(id="turn",status="completed"))],
                [notice("turn/completed",turn=dict(id="turn",status="failed",error="fixture@example.test"))],
                [transport.disconnected()]]:
            self.connect()
            state,received=self.run_task(events)
            self.assertEqual(state,"failed")
            self.assertNotIn("fixture@example",json.dumps(received))
            self.assertFalse(self.b._plan.calls)
    def test_disconnect_during_authorization_revokes_the_request(self):
        self.connect()
        self.script.inputs=[call("write_file",path="miss.txt",content="no")]
        self.assertTrue(self.start("写入工作区文件")["ok"])
        until=time.monotonic()+8
        while not self.b._approval and time.monotonic()<until:
            time.sleep(.01)
        self.assertIsNotNone(self.b._approval)
        request=self.b._approval[0]
        self.script.process.poll.return_value=1
        while self.b._running and time.monotonic()<until:
            time.sleep(.01)
        self.assertFalse(self.b.answer(request,True)["ok"])
        self.assertFalse((self.w/"miss.txt").exists())
        self.assertEqual(next(e["state"] for e in self.b.poll() if e["kind"]=="done"),"failed")

    def test_native_cancel_and_expiring_access(self):
        self.connect()
        with patch.object(runtime.time,"monotonic",return_value=10**11):
            self.assertIn("error",self.start())
        self.assertTrue(self.start()["ok"])
        until=time.monotonic()+8
        while not any(k=="turn/start" for k,_ in self.script.requests) and time.monotonic()<until:
            time.sleep(.01)
        self.b.stop()
        while self.b._running and time.monotonic()<until:
            time.sleep(.01)
        self.assertEqual(self.script.interrupts,[("thread","turn")])
        self.assertEqual(next(e["state"] for e in self.b.poll() if e["kind"]=="done"),"cancelled")


class TransportTests(unittest.TestCase):
    def rpc(self,raw):
        proc=Mock()
        proc.stdout=BytesIO(raw)
        proc.stdin=BytesIO()
        rpc=transport.Rpc(proc,lambda:False)
        self.addCleanup(rpc.close)
        return rpc
    def test_early_events_are_queued_until_turn_ack(self):
        raw=b'{"method":"turn/started","params":{"threadId":"a"}}\n{"id":1,"result":{"turn":{"id":"ok"}}}\n'
        rpc=self.rpc(raw)
        self.assertEqual(rpc.request("turn/start",{})["turn"]["id"],"ok")
        self.assertEqual(rpc.receive(time.monotonic()+1)["method"],"turn/started")
    def test_bad_or_lost_frames_are_never_exposed(self):
        for frame in (b"not-json\n",b"",b"{}\n",b'{"id":1,"error":{"message":"private@example.test"}}\n'):
            rpc=self.rpc(frame)
            with self.assertRaises(transport.RuntimeUnavailable) as ctx:
                rpc.request("initialize",{})
            self.assertNotIn("private@",str(ctx.exception))
    def test_no_inherited_login_home_or_model_keys(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"OPENAI_API_KEY":"do-not-use","CODEX_HOME":"old","ACCESS_TOKEN":"old"}):
            env=transport.child_environment(Path(tmp))
            self.assertNotIn("OPENAI_API_KEY",env)
            self.assertNotIn("ACCESS_TOKEN",env)
            self.assertNotIn("old",env.values())
            self.assertTrue(Path(env["CODEX_HOME"]).is_relative_to(tmp))
            argv=" ".join(transport.arguments("codex"))
            self.assertIn("https://api.openai.com/v1",argv)
            self.assertIn("supports_websockets=false",argv)
            self.assertNotIn("do-not-use",argv)
    def test_model_effort_and_speed_need_both_sources(self):
        script=Script()
        caps=runtime.catalog(script,"fixture-a-one",dict(plan_priority=True,plan_efforts=["high","ultra"]))
        self.assertTrue(caps["fast"])
        self.assertEqual(caps["levels"],["high"])
        self.assertEqual(runtime.catalog(script,"fixture-a-one",dict(plan_efforts=["low"]))["levels"],[])
    def test_unknown_or_duplicate_usage(self):
        metrics=TaskMetrics("test")
        metrics.before_attempt()
        d=usage()["params"]["tokenUsage"]
        self.assertEqual(runtime._usage(d,metrics,0),20)
        self.assertEqual(runtime._usage(d,metrics,20),20)
        self.assertEqual(metrics.total_tokens,20)
        with self.assertRaises(transport.RuntimeUnavailable):
            runtime._usage(d,metrics,1)
