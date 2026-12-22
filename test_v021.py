import json
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from config_store import normalize_config
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from mcp_hub import ROOT, PYTHON, exchange
from permission_policy import PLAN,STRICT,WORKSPACE,LOW,PermissionPolicy
from test_desktop_v02 import HttpFixture, chat_payload, json_http


class Candidate(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.store=InMemoryCredentialStore()
        self.b=Bridge(self.root/"data",credential_backend=self.store)
        self.m=self.b.mcp_manage

    def test_legacy_modes(self):
        for mode in (PLAN,STRICT,WORKSPACE,LOW):
            policy=PermissionPolicy(mode)
            self.assertEqual(normalize_config({"permissions":{"default_mode":mode}})["permissions"]["default_mode"],mode)
            for action,auto in [({"action":"write_file"},(WORKSPACE,LOW)),
                    ({"action":"run_command","command":"Get-Location"},(LOW,)),
                    ({"action":"run_command","command":"Get-Location; echo test"},())]:
                self.assertEqual(bool(policy.blocked_reason(action)),mode==PLAN)
                if mode!=PLAN:self.assertEqual(policy.needs_approval(action),mode not in auto)

    def test_blank_probe_save_edit_remove_and_restart(self):
        fixture=HttpFixture(lambda *a:json_http({"data":[{"id":"demo"},{"id":"beta"}]}))
        self.addCleanup(fixture.close)
        self.assertEqual(self.b.initial()["config"]["providers"],[])
        p=dict(kind="custom",base_url=fixture.url,name="Demo",credential_mode="windows",wizard=True)
        self.assertFalse(fixture.requests)
        self.assertIn("error",self.b.probe_provider(p))
        self.assertIn("error",self.b.save_provider(p,"fake"))
        test=self.b.probe_provider(p,"fake")
        self.assertEqual(test["models"],["demo","beta"])
        self.assertFalse(self.store._data)
        self.assertFalse(self.b.initial()["config"]["providers"])
        saved=self.b.save_provider(dict(p,ticket=test["ticket"],selected_model="demo"),"fake")["provider"]
        self.assertEqual(saved["models"],test["models"])
        pid=saved["id"]
        b=Bridge(self.b.data_dir,credential_backend=self.store)
        self.assertTrue(b.initial()["credential_status"][pid]["stored"])
        self.assertIn("error",b.save_provider(dict(saved,base_url=fixture.url+"/other")))
        self.assertEqual(b.save_provider(dict(saved,name="Edited"))["provider"]["name"],"Edited")
        self.assertEqual(b.delete_provider(pid)["config"]["providers"],[])
        self.assertIsNone(self.store.get(pid))
        self.assertTrue(b.save_provider(dict(p,manual=True,selected_model="local",credential_mode="none"))["ok"])

    def test_failed_probe_does_not_create_configuration(self):
        server=HttpFixture(lambda *a:json_http({"data":[]}))
        self.addCleanup(server.close)
        p=dict(kind="custom",name="No models",base_url=server.url,credential_mode="session")
        self.assertIn("error",self.b.probe_provider(p,"fake-key"))
        self.assertEqual(self.b.initial()["config"]["providers"],[])
        self.assertEqual(len(server.requests),1)

    def setup_tool(self):
        cfg=self.m("list",{})["example"]
        sid=self.m("save",cfg)["servers"][0]["id"]
        payload={"id":sid}
        self.assertIn("error",self.m("test",payload))
        self.assertIn("error",self.m("enable",payload))
        nonce=self.m("review",payload)["nonce"]
        tested=self.m("test",dict(payload,nonce=nonce))
        self.assertIn("servers",tested)
        server=tested["servers"][0]
        self.assertFalse(server["enabled"])
        self.assertEqual(server["tools"][0]["name"],"count_words")
        self.assertTrue(self.m("enable",payload)["servers"][0]["enabled"])
        self.assertFalse(self.b._hub.plugins(PermissionPolicy(PLAN),"local"))
        return sid

    def test_streamable_http_and_disconnect(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        process=subprocess.Popen([str(PYTHON),"-I",str(ROOT/"examples/text_server.py"),"--port",str(port)],
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    with socket.create_connection(("127.0.0.1",port),.15):break
                except OSError:time.sleep(.1)
            cfg=dict(name="HTTP",transport="http",url=f"http://127.0.0.1:{port}/mcp",timeout=15)
            sid=self.m("save",cfg,"test-secret")["servers"][0]["id"]
            self.assertNotIn("test-secret",self.b._hub.file.read_text())
            tools=exchange(cfg,"test-secret")["tools"]
            result=exchange(cfg,"test-secret",dict(tools=tools,name="count_words",args={"text":"one two three"}))
            self.assertIn("3",result["result"])
            self.m("save",dict(cfg,id=sid,url=cfg["url"]+"2"))
            self.assertEqual(self.b._hub.secret(sid),"")
        finally:
            process.terminate()
            process.wait(5)
        self.assertIn("error",exchange(cfg))

    def test_timeout_cancel_failure(self):
        cfg=dict(transport="stdio",command=str(PYTHON),args=["-c","import time;time.sleep(10)"],timeout=1)
        self.assertIn("timeout",exchange(cfg)["error"])
        self.assertIn("cancelled",exchange(cfg,stopped=lambda:True)["error"])
        self.assertIn("error",self.m("save",dict(name="bad",transport="http",url="http://example.org")))

    def test_stdio_model_approval_disable_scope(self):
        sid=self.setup_tool()
        def reply(method,path,body,n):
            out=chat_payload("complete")
            names=[t["function"]["name"] for t in body["tools"] if t["function"]["name"].startswith("mcp_")]
            if names and body["messages"][-1]["role"]=="user":
                out["choices"][0].update(finish_reason="tool_calls",message={"role":"assistant","content":None,
                    "tool_calls":[dict(id="call1",type="function",function=dict(name=names[0],arguments=json.dumps({"text":"two words"})))]})
            return json_http(out)
        server=HttpFixture(reply)
        self.addCleanup(server.close)
        self.b.save_provider(dict(id="local",kind="custom",base_url=server.url,credential_mode="none",selected_model="first"))
        cid=self.b.create_conversation(str(self.root))["conversation"]["id"]
        def run(task,model,allow):
            self.b.select_provider("local",model)
            res=self.b.start_task(task,dict(provider_id="local",workspace=str(self.root)),cid)
            self.assertTrue(res.get("ok"),res)
            end=time.monotonic()+25
            while time.monotonic()<end:
                for ev in self.b.poll():
                    if ev["kind"]=="approval":
                        self.assertIn("error",self.b.select_provider("local","other"))
                        self.assertIn("error",self.m("disable",{"id":sid}))
                        self.b.answer(ev["id"],allow if "MCP" in ev["title"] else True)
                    if ev["kind"]=="done":
                        self.assertEqual(ev["state"],"complete")
                        return json.dumps(server.requests[-1]["body"])
                time.sleep(.02)
            self.fail("worker timeout")
        self.assertIn("UNTRUSTED MCP DATA",run("PRIVATE_MARKER","first",True))
        self.assertIn("MCP: denied",run("again","first",False))
        self.m("disable",{"id":sid})
        body=run("new","second",False)
        self.assertNotIn("PRIVATE_MARKER",body)
        self.assertNotIn("mcp_",body)
        self.assertIn("PRIVATE_MARKER",json.dumps(self.b.get_conversation(cid)))
        self.assertEqual(self.m("remove",{"id":sid})["servers"],[])

