import json, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from desktop_shell import Bridge
from credential_store import InMemoryCredentialStore

def json_http(payload,status=200):
    return status,{"Content-Type":"application/json"},json.dumps(payload).encode()

class HttpFixture:
    def __init__(self,responder):
        self.responder=responder;self.requests=[];self.lock=threading.Lock()
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):outer.handle(self,"GET")
            def do_POST(self):outer.handle(self,"POST")
            def log_message(self,*args):pass
        self.server=HTTPServer(("127.0.0.1",0),Handler)
        self.url="http://127.0.0.1:"+str(self.server.server_port)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def handle(self,handler,method):
        size=int(handler.headers.get("Content-Length","0"))
        raw=handler.rfile.read(size) if size else b""
        body=json.loads(raw) if raw else None
        record={"method":method,"path":handler.path,"body":body}
        with self.lock:
            self.requests.append(record);number=len(self.requests)
        try:status,headers,data=self.responder(method,handler.path,body,number)
        except Exception as exc:status,headers,data=json_http({"error":str(exc)},500)
        handler.send_response(status)
        for key,value in headers.items():handler.send_header(key,value)
        handler.send_header("Content-Length",str(len(data)));handler.end_headers();handler.wfile.write(data)
    def close(self):self.server.shutdown();self.server.server_close()

def chat_payload(content,usage=None,finish="stop"):
    return {"id":"chat-test","object":"chat.completion","created":1,"model":"fake",
            "choices":[{"index":0,"message":{"role":"assistant","content":content},"finish_reason":finish}],
            "usage":usage or {"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}

class DesktopV02Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.data=self.root/"data";self.backend=InMemoryCredentialStore()
        self.bridge=Bridge(data_dir=self.data,credential_backend=self.backend);self.backlog=[]
        self.servers=[]
    def tearDown(self):
        for s in self.servers:
            try:s.close()
            except Exception:pass
        try:
            self.bridge.stop();time.sleep(.15)
        except Exception:pass
    def http(self,responder):
        s=HttpFixture(responder);self.servers.append(s);return s
    def wait_event(self,kind,timeout=15,**filters):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.backlog+=self.bridge.poll()
            for i,e in enumerate(self.backlog):
                if e.get("kind")==kind and all(e.get(k)==v for k,v in filters.items()):
                    return self.backlog.pop(i)
            time.sleep(.025)
        self.fail("Missing event "+kind+": "+repr(self.backlog[-15:]))
    def workspace(self):
        p=self.root/"work";p.mkdir(exist_ok=True);self.assertTrue(self.bridge.add_workspace(str(p))["ok"]);return p
    def new_conversation(self,workspace):
        r=self.bridge.create_conversation(str(workspace));self.assertTrue(r.get("ok"),r);return r["conversation"]["id"]

    def test_provider_secret_config_discovery_and_restart(self):
        secret="sk-plume-very-secret-"+str(time.time())
        def responder(method,path,body,number):
            if method=="GET" and path.endswith("/models"):
                return json_http({"data":[{"id":"alpha-model","context_length":32000,"supported_parameters":["tools","max_tokens"]},{"id":"beta-model"}]})
            return json_http({"error":"not found"},404)
        srv=self.http(responder)
        res=self.bridge.save_provider({"id":"acme","kind":"custom","name":"Acme API","base_url":srv.url+"/v1",
            "credential_mode":"windows","selected_model":"","max_output_tokens":2048,"request_timeout":45},"\x20"+secret+" ")
        self.assertTrue(res.get("ok"),res);pid=res["provider"]["id"];self.assertEqual(pid,"acme")
        self.assertEqual(self.backend.get(pid),secret)
        self.assertTrue(res["credential_status"][pid]["stored"])
        settings_text=(self.data/"settings.json").read_text(encoding="utf-8")
        initial_text=json.dumps(self.bridge.initial(),ensure_ascii=False)
        self.assertNotIn(secret,settings_text);self.assertNotIn(secret,initial_text)
        self.assertNotIn("api_key",initial_text)
        disc=self.bridge.discover_models(pid);self.assertTrue(disc.get("ok"),disc)
        self.assertEqual(disc["model_ids"],["alpha-model","beta-model"])
        self.assertEqual(disc["provider"]["selected_model"],"alpha-model")
        alpha=next(x for x in disc["models"] if x["id"]=="alpha-model")
        self.assertTrue(alpha["capabilities"]["max_output"]["supported"])
        self.assertFalse(alpha["capabilities"]["reasoning"]["adjustable"])
        tested=self.bridge.test_provider(pid);self.assertIn("连接成功",tested.get("message",""))
        again=Bridge(data_dir=self.data,credential_backend=self.backend)
        again_provider=next(p for p in again.initial()["config"]["providers"] if p["id"]==pid)
        self.assertEqual(again_provider["selected_model"],"alpha-model")
        self.assertTrue(again.initial()["credential_status"][pid]["stored"])
        self.assertNotIn(secret,json.dumps(again.initial(),ensure_ascii=False))
        self.assertTrue(again.forget_secret(pid)["ok"]);self.assertIsNone(self.backend.get(pid))

    def test_saved_provider_chat_no_remote_popup_and_workspace_guard(self):
        from unittest.mock import patch
        from tool_plugins import ToolRegistry
        ws=self.workspace();cid=self.new_conversation(ws)
        (ws/"private.txt").write_text("PRIVATE_WORKSPACE_FIXTURE",encoding="utf8")
        self.assertTrue(self.bridge.save_provider({"id":"saved","kind":"custom","name":"Saved API","base_url":"https://example.com/v1","credential_mode":"windows","selected_model":"fake"},"fixture-key")["ok"])
        options={"workspace":str(ws),"mode":"严格确认","provider_id":"saved","remember":True}
        def chat(task,endpoint,tools,log,*args,**kwargs):return "CHAT_OK"
        with patch("desktop_shell.agent_run",side_effect=chat):
            self.assertTrue(self.bridge.start_task("hello",options,cid)["ok"])
            done=self.wait_event("done");self.assertEqual(done["state"],"complete")
            self.assertFalse(any(e["kind"]=="approval" for e in self.backlog))
        self.backlog.clear()
        seen=[]
        def use_file(task,endpoint,tools,log,*args,**kwargs):
            reg=ToolRegistry(tools,log,lambda:False)
            seen.append(reg.execute({"action":"read_file","path":"private.txt"}))
            return "DONE"
        with patch("desktop_shell.agent_run",side_effect=use_file):
            self.assertTrue(self.bridge.start_task("read private.txt",options,cid)["ok"])
            approval=self.wait_event("approval");self.assertIn("工作区数据授权",approval["title"])
            self.bridge.answer(approval["id"],False);self.wait_event("done")
            self.assertNotIn("PRIVATE_WORKSPACE_FIXTURE",seen[-1])
            self.backlog.clear()
            self.assertTrue(self.bridge.start_task("read private.txt",options,cid)["ok"])
            approval=self.wait_event("approval");self.bridge.answer(approval["id"],True);self.wait_event("done")
            self.assertEqual(seen[-1],"PRIVATE_WORKSPACE_FIXTURE")
            self.backlog.clear()
            self.assertTrue(self.bridge.start_task("read again",options,cid)["ok"])
            self.wait_event("done");self.assertEqual(seen[-1],"PRIVATE_WORKSPACE_FIXTURE")
            self.assertFalse(any(e["kind"]=="approval" for e in self.backlog))

    def test_remote_and_local_grants_are_independent_and_audited(self):
        ws=self.workspace();cid=self.new_conversation(ws)
        settings={"workspace":str(ws),"mode":"受信任工作区","base":"https://example.com/v1","model":"fake",
                  "key":"ephemeral-test-key","remote":True,"remember":True}
        self.assertTrue(self.bridge.start_task("test remote grant",settings,cid)["ok"])
        remote=self.wait_event("approval");self.assertIn("远程数据传输授权",remote["title"])
        self.assertTrue(self.bridge.answer(remote["id"],True)["ok"])
        local=self.wait_event("approval");self.assertIn("本地执行权限授权",local["title"])
        grants=self.bridge.list_grants()["grants"]
        self.assertEqual([g["kind"] for g in grants],["remote"])
        remote_grant=grants[0]
        self.assertEqual(remote_grant["endpoint"],"https://example.com/v1")
        self.assertTrue(self.bridge.revoke_grant("remote",remote_grant)["ok"])
        self.assertEqual(self.bridge.list_grants()["grants"],[])
        self.assertTrue(self.bridge.answer(local["id"],False)["ok"])
        reply=self.wait_event("reply");self.assertIn("取消",reply["value"])
        done=self.wait_event("done");self.assertEqual(done["state"],"cancelled")
        audit=self.bridge.list_audit()["records"]
        self.assertTrue(any("本地执行权限授权" in x["title"] and x["decision"]=="rejected" for x in audit))
        self.assertTrue(any("远程数据传输授权" in x["title"] and x["decision"]=="approved" for x in audit))
        # A separate local grant can be seen and revoked while its command awaits approval.
        self.assertTrue(self.bridge.start_task("Write-Output 'LOCAL_GRANT_CHECK'",
            {"workspace":str(ws),"mode":"受信任工作区"},cid,True)["ok"])
        grant_ask=self.wait_event("approval");self.assertIn("本地执行权限授权",grant_ask["title"])
        self.assertTrue(self.bridge.answer(grant_ask["id"],True)["ok"])
        cmd_ask=self.wait_event("approval");self.assertIn("执行 PowerShell 命令",cmd_ask["title"])
        local_grants=[g for g in self.bridge.list_grants()["grants"] if g["kind"]=="execution"]
        self.assertEqual(len(local_grants),1);self.assertEqual(local_grants[0]["mode"],"受信任工作区")
        self.assertTrue(self.bridge.revoke_grant("execution",local_grants[0])["ok"])
        self.assertEqual(self.bridge.list_grants()["grants"],[])
        self.assertTrue(self.bridge.answer(cmd_ask["id"],False)["ok"])
        self.assertIn("拒绝",self.wait_event("reply")["value"]);self.wait_event("done")

    def test_history_and_provider_context_are_isolated(self):
        def responder(method,path,body,number):
            if method=="POST" and path.endswith("/chat/completions"):
                answer="answer one" if "/p1/" in path else "answer two"
                return json_http(chat_payload(answer))
            return json_http({"error":"not found"},404)
        srv=self.http(responder)
        for pid,slug,model in (("p1test","p1","fake-one"),("p2test","p2","fake-two")):
            result=self.bridge.save_provider({"id":pid,"kind":"custom","name":pid,"base_url":srv.url+"/"+slug+"/v1",
                "credential_mode":"none","request_timeout":30})
            self.assertTrue(result.get("ok"),result)
            self.assertTrue(self.bridge.select_provider(pid,model).get("ok"))
        ws=self.workspace();cid=self.new_conversation(ws)
        base_opts={"workspace":str(ws),"mode":"严格确认"}
        r=self.bridge.start_task("SECRET_FROM_ONE_TASK",{**base_opts,"provider_id":"p1test","model":"fake-one"},cid)
        # Windows cold graph import can take >15 s under concurrent packaging.
        # Keep all scope, response, and request-count checks; only give first
        # fixture initialization a bounded longer wait, not product API timeout.
        self.assertTrue(r.get("ok"),r);self.assertEqual(self.wait_event("reply",timeout=40)["value"],"answer one");self.wait_event("done")
        p1_req=[x for x in srv.requests if "/p1/" in x["path"]]
        self.assertEqual(len(p1_req),1)
        r=self.bridge.start_task("NEW_TASK_FOR_P2",{**base_opts,"provider_id":"p2test","model":"fake-two"},cid)
        self.assertTrue(r.get("ok"),r);self.assertEqual(self.wait_event("reply")["value"],"answer two");self.wait_event("done")
        p2_first=[x for x in srv.requests if "/p2/" in x["path"]][0]["body"]
        blob=json.dumps(p2_first,ensure_ascii=False)
        self.assertNotIn("SECRET_FROM_ONE_TASK",blob);self.assertNotIn("answer one",blob)
        self.assertIn("NEW_TASK_FOR_P2",blob)
        r=self.bridge.start_task("FOLLOWUP_P2",{**base_opts,"provider_id":"p2test","model":"fake-two"},cid)
        self.assertTrue(r.get("ok"),r);self.assertEqual(self.wait_event("reply")["value"],"answer two");self.wait_event("done")
        p2_requests=[x for x in srv.requests if "/p2/" in x["path"]]
        follow_blob=json.dumps(p2_requests[-1]["body"],ensure_ascii=False)
        self.assertIn("NEW_TASK_FOR_P2",follow_blob);self.assertIn("answer two",follow_blob)
        self.assertNotIn("SECRET_FROM_ONE_TASK",follow_blob);self.assertNotIn("answer one",follow_blob)
        conv=self.bridge.get_conversation(cid)["conversation"]
        self.assertEqual([m["kind"] for m in conv["messages"]].count("user"),3)
        self.assertTrue(conv["usage"]["known"]);self.assertEqual(conv["usage"]["total_tokens"],45)
        rows=self.bridge.list_conversations(workspace=str(ws))["conversations"]
        self.assertEqual([x["id"] for x in rows],[cid])
        self.assertEqual([x["id"] for x in self.bridge.list_conversations("SECRET_FROM_ONE",str(ws))["conversations"]],[cid])
        self.assertEqual(self.bridge.list_conversations("not-present",str(ws))["conversations"],[])
        self.assertTrue(self.bridge.rename_conversation(cid,"Isolated history")["ok"])
        ws2=self.root/"work-two";ws2.mkdir();self.bridge.add_workspace(str(ws2));cid2=self.new_conversation(ws2)
        self.assertEqual([x["id"] for x in self.bridge.list_conversations(workspace=str(ws))["conversations"]],[cid])
        before=len(srv.requests)
        cross=self.bridge.start_task("must not leak",{**base_opts,"workspace":str(ws2),"provider_id":"p2test","model":"fake-two"},cid)
        self.assertIn("error",cross);self.assertEqual(len(srv.requests),before)
        self.assertTrue(self.bridge.delete_conversation(cid2)["ok"]);self.assertFalse((self.data/"conversations"/(cid2+".json")).exists())
        reopened=Bridge(data_dir=self.data,credential_backend=self.backend).get_conversation(cid)
        self.assertTrue(reopened.get("ok"));self.assertEqual(reopened["conversation"]["title"],"Isolated history")

    def test_preferences_persist_reset_removes_secrets(self):
        ws=self.workspace()
        res=self.bridge.save_provider({"id":"resetme","kind":"custom","name":"Reset Me","base_url":"https://example.com/v1",
            "credential_mode":"windows"},"sk-reset-secret")
        self.assertTrue(res.get("ok"),res)
        p=self.bridge.save_preferences({"general":{"language":"en","startup":"resume_last","max_tool_calls":21,"personality":"custom","custom_style":"Explain concisely","warm_tool_runtime":True},
            "appearance":{"theme":"dark","font_size":18,"density":"compact","sidebar_visible":False},"permissions":{"default_mode":"只读规划"}})
        self.assertTrue(p.get("ok"),p);cfg=p["config"]
        from hashlib import sha256
        from signature_assets import parse_signature
        official=parse_signature((Path(__file__).resolve().parent/"assets/branding/ryolume/wordmark.svg").read_bytes())
        official_id=sha256(json.dumps(official,ensure_ascii=True,separators=(",",":")).encode("utf8")).hexdigest()
        official_presets=[{"id":official_id,"name":"LumeGlide Official Signature Example","builtin":True}]
        self.assertEqual(cfg["appearance"],{"theme":"dark","font_size":18,"density":"compact","sidebar_visible":False,"accent_color":"#6B5BA8","signature_id":"","signature_presets":official_presets,"signature_startup":True,"signature_sidebar":True,"signature_animate":True,"signature_flow":True,"background_mode":"default","backgrounds":{},"material":100,"native_acrylic":False,"glass_scope":"layered","optical_profile":"auto","optical_target":0,"font_contrast":72,"background_shade":25,"glass_blur":50,"glass_refraction":70,"background_rendering":False,"background_fit":"cover","background_x":50,"background_y":50,"nickname":""})
        self.assertEqual(cfg["general"],{"language":"en","startup":"resume_last","max_tool_calls":21,"personality":"custom","custom_style":"Explain concisely","warm_tool_runtime":True,"close_behavior":"ask"})
        self.assertEqual(cfg["permissions"]["default_mode"],"只读规划")
        fresh=Bridge(data_dir=self.data,credential_backend=self.backend).initial()["config"]
        self.assertEqual(fresh["appearance"]["theme"],"dark");self.assertEqual(fresh["appearance"]["density"],"compact")
        self.assertFalse(fresh["appearance"]["sidebar_visible"]);self.assertEqual(fresh["general"]["language"],"en")
        self.assertEqual(fresh["general"]["startup"],"resume_last");self.assertEqual(fresh["general"]["personality"],"custom");self.assertEqual(fresh["general"]["custom_style"],"Explain concisely");self.assertTrue(fresh["general"]["warm_tool_runtime"])
        reset=self.bridge.reset_settings();self.assertTrue(reset.get("ok"),reset)
        self.assertEqual(reset["config"]["appearance"],{"theme":"system","font_size":16,"density":"comfortable","sidebar_visible":True,"accent_color":"#6B5BA8","signature_id":"","signature_presets":official_presets,"signature_startup":True,"signature_sidebar":True,"signature_animate":True,"signature_flow":True,"background_mode":"default","backgrounds":{},"material":100,"native_acrylic":False,"glass_scope":"layered","optical_profile":"auto","optical_target":0,"font_contrast":72,"background_shade":25,"glass_blur":50,"glass_refraction":70,"background_rendering":False,"background_fit":"cover","background_x":50,"background_y":50,"nickname":""})
        self.assertEqual(reset["config"]["general"],{"language":"zh-CN","startup":"new_chat","max_tool_calls":12,"personality":"natural","custom_style":"","warm_tool_runtime":False,"close_behavior":"ask"})
        self.assertIsNone(self.backend.get("resetme"))
        self.assertNotIn("sk-reset-secret",(self.data/"settings.json").read_text(encoding="utf-8"))

    def test_stop_running_command_then_recover(self):
        ws=self.workspace();cid=self.new_conversation(ws)
        settings={"workspace":str(ws),"mode":"严格确认"}
        task="Start-Sleep -Seconds 20; Write-Output 'SHOULD_NOT_APPEAR'"
        r=self.bridge.start_task(task,settings,cid,True);self.assertTrue(r.get("ok"),r)
        ask=self.wait_event("approval");self.assertTrue(self.bridge.answer(ask["id"],True)["ok"])
        time.sleep(.5);started=time.monotonic();self.assertTrue(self.bridge.stop()["ok"])
        done=self.wait_event("done",timeout=20);elapsed=time.monotonic()-started
        self.assertEqual(done["state"],"cancelled");self.assertLess(elapsed,10)
        self.expired=[e for e in self.backlog if e.get("kind")=="reply"]
        self.assertFalse(any("SHOULD_NOT_APPEAR" in e.get("value","") for e in self.expired))
        stopped_reply=self.wait_event("reply");self.assertIn("停止",stopped_reply["value"])
        r=self.bridge.start_task("Write-Output 'RECOVERED_AFTER_STOP'",settings,cid,True);self.assertTrue(r.get("ok"),r)
        ask2=self.wait_event("approval");self.assertTrue(self.bridge.answer(ask2["id"],True)["ok"])
        reply=self.wait_event("reply");self.assertIn("RECOVERED_AFTER_STOP",reply["value"])
        self.assertEqual(self.wait_event("done")["state"],"complete")


    def test_task_metrics_budget_config_persist_and_store(self):
        calls=[0]
        usage={"prompt_tokens":100,"completion_tokens":20,"total_tokens":120,"prompt_cache_hit_tokens":64,"prompt_cache_miss_tokens":36}
        def responder(method,path,body,number):
            calls[0]+=1
            if calls[0]==1:
                return 429,{"Retry-After":"0.01","Content-Type":"application/json"},json.dumps({"error":{"message":"rate limited"}}).encode()
            return json_http(chat_payload("measured result",usage))
        srv=self.http(responder)
        saved=self.bridge.save_preferences({"budgets":{"max_model_requests":4,"max_total_tokens":1200,"max_seconds":120}})
        self.assertTrue(saved.get("ok"),saved)
        self.assertEqual(saved["config"]["budgets"],{"max_model_requests":4,"max_total_tokens":1200,"max_seconds":120})
        rec=self.bridge.save_provider({"id":"meter","kind":"custom","name":"Meter","base_url":srv.url+"/v1",
            "credential_mode":"none","request_timeout":30,"rate_limit_retries":2,"rate_limit_max_wait":1})
        self.assertTrue(rec.get("ok"),rec);self.assertTrue(self.bridge.select_provider("meter","meter-model").get("ok"))
        ws=self.workspace();cid=self.new_conversation(ws)
        start=self.bridge.start_task("measure this task",{"workspace":str(ws),"mode":"严格确认","provider_id":"meter","model":"meter-model"},cid)
        self.assertTrue(start.get("ok"),start);self.assertEqual(self.wait_event("reply")["value"],"measured result")
        self.assertEqual(self.wait_event("done")["state"],"complete")
        self.assertEqual(calls[0],2)
        tasks=self.bridge.list_task_metrics(10,cid)["tasks"];self.assertEqual(len(tasks),1)
        t=tasks[0]
        self.assertEqual((t["api_calls"],t["retries"],t["rate_limited_responses"],t["errors"]),(2,1,1,0))
        self.assertEqual((t["input_tokens"],t["output_tokens"],t["total_tokens"]),(100,20,120))
        self.assertEqual((t["cache_read_tokens"],t["cache_miss_tokens"],t["cache_stats_known"]),(64,36,True))
        self.assertTrue(t["usage_known"]);self.assertEqual(t["state"],"complete");self.assertIn("measured result",t["result_summary"])
        self.assertIsNone(t["estimated_cost"]);self.assertEqual(t["budget"]["max_total_tokens"],1200);self.assertGreater(t["duration_ms"],0)
        conv=self.bridge.get_conversation(cid)["conversation"]
        self.assertEqual(conv["usage"]["total_tokens"],120);self.assertTrue(conv["usage"]["cache_known"])
        self.assertEqual((conv["usage"]["cache_read_tokens"],conv["usage"]["cache_miss_tokens"]),(64,36))
        reopened=Bridge(data_dir=self.data,credential_backend=self.backend).list_task_metrics(10,cid)["tasks"]
        self.assertEqual(reopened[0]["task_id"],t["task_id"])


if __name__=="__main__":unittest.main(verbosity=2)
