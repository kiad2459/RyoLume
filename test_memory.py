"""Memory, relevance, compression and budget gates in disposable profiles."""
import json
import tempfile
import time
import unittest
from pathlib import Path
import httpx

from context_pack import Context,compress_log
from core import Tools,ScopedFileCache
from history_store import ConversationStore
from local_memory import Memory
from local_work import inspect_files,archive
from loop_guard import LoopGuard
from task_metrics import TaskBudget,TaskMetrics,BudgetExceeded
from tool_plugins import ToolRegistry


class MemoryTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.m=Memory(self.root/"m.sqlite3")
        self.scope="project/provider/model/strict"
        self.cid="one"
        self.data=dict(kind="project",tags="文档格式,guide",body="示例：两个空格",source="User")
    def manage(self,op="save",**extra):
        return self.m.manage(op,self.scope,self.cid,dict(self.data,**extra))
    def query(self):
        return self.m.retrieve(self.scope,self.cid,"请遵循文档格式")
    def enable(self):
        self.manage("settings",enabled=True)
    def test_relevance_and_cosine(self):
        self.manage()
        self.assertFalse(self.query())
        self.enable()
        for v in (False,True):
            self.manage("settings",vector=v)
            self.assertEqual(self.query()[0]["body"],self.data["body"])
            self.assertFalse(self.m.retrieve(self.scope,self.cid,"文档调试"))
            self.assertFalse(self.m.retrieve(self.scope,self.cid,"guidebook"))
        self.manage("settings",enabled=False)
        self.assertFalse(self.query())
    def test_isolation_expiration_and_disable(self):
        self.enable()
        self.manage(kind="session")
        self.manage(expires=time.time()-1)
        self.manage(active=False)
        self.assertEqual(len(self.query()),1)
        self.assertFalse(self.m.retrieve(self.scope,"two","guide"))
        for other in ("other/provider/model/strict","project/cloud/model/strict","project/provider/model/low"):
            self.m.manage("settings",other,self.cid,dict(enabled=True))
            self.assertFalse(self.m.retrieve(other,self.cid,"guide"))
        self.m.purge_session(self.cid)
        self.assertFalse(self.query())
    def test_confirmed_edit_delete_and_stale_writer(self):
        self.enable()
        row=self.manage(kind="preference")["entries"][0]
        edited=self.manage(**dict(row,body="four",active=True))["entries"][0]
        self.assertEqual(self.query()[0]["body"],"four")
        with self.assertRaises(ValueError):self.manage(**dict(row,body="guess"))
        self.manage("delete",id=edited["id"])
        self.assertFalse(Memory(self.m.path).retrieve(self.scope,"two","guide"))
        self.assertNotIn(b"four",self.m.path.read_bytes())
    def test_duplicate_save_is_idempotent_without_cross_scope_merge(self):
        first=self.manage()["entries"][0]
        again=self.manage()["entries"]
        self.assertEqual(again,[first])
        self.manage(kind="session")
        self.manage(body="另一条")
        self.enable()
        self.assertEqual(len(self.manage("list")["entries"]),3)
        self.assertEqual({note["body"] for note in self.query()},{self.data["body"],"另一条"})
        self.assertEqual(len(self.m.retrieve(self.scope,"other","guide")),2)
        self.m.manage("save","other",self.cid,self.data)
        self.assertEqual(len(self.m.manage("list","other",self.cid,{})["entries"]),1)
        self.assertEqual(len(self.manage("list")["entries"]),3)

    def test_sensitive_never_inserted(self):
        for field in ("body","source","tags"):
            for secret in ("sk-test-private","密码=private","Bearer hidden","API_KEY=abc","password: hidden"):
                with self.assertRaises(ValueError):self.manage(**{field:secret})
        self.assertEqual(self.manage("list")["entries"],[])
    def test_long_archive_and_threshold(self):
        store=ConversationStore(self.root/"history")
        c=store.ensure("one",str(self.root))
        rows=[dict(kind="user",value="目标：A17\n不得修改 ACL\n采用 calc.py v4\n待办：回测"),
              dict(kind="agent",value="错误：E91\n未完成 beta"),
              dict(kind="info",value="Evidence · EXIT 1 · abc.txt")]
        rows+=[dict(kind="agent",value="progress "*15) for _ in range(609)]
        rows.append(dict(kind="user",value="最新命令：保持审批"))
        c["messages"]=rows
        store.save(c)
        self.assertEqual(len(store.load("one")["messages"]),len(rows))
        pack=Context()
        self.assertNotIn("本地摘录",pack.render("one",rows[:2],1000))
        result=pack.render("one",rows,1000)
        for key in ("用户目标","约束","关键决策","已验证结果","当前错误","未完成事项","calc.py","EXIT 1","E91","最新命令","不得修改 ACL"):
            self.assertIn(key,result)
        self.assertEqual(pack.builds,1)
        pack.render("one",rows+[dict(kind="agent",value="done")],1000)
        self.assertEqual(pack.builds,1)
        self.assertLess(len(result),1000)
    def test_context_duplicate_user_constraints_keep_provenance(self):
        from context_pack import digest
        rows=[dict(kind="user",value="不得修改 ACL\n目标 A17"),dict(kind="user",value="不得修改 ACL\n目标 A17"),dict(kind="agent",value="不得修改 ACL"),dict(kind="user",value="下一步：新证据")]
        text=digest(rows)
        self.assertEqual(text.count("user 不得修改 ACL"),1)
        self.assertIn("agent 不得修改 ACL",text)
        self.assertIn("下一步：新证据",text)
    def test_file_revision_bypasses_stale_loop_signature(self):
        f=self.root/"calc.py"
        f.write_text("def add(): return 1")
        cache=ScopedFileCache()
        registry=ToolRegistry(Tools(self.root,lambda *_:False,lambda *_:None,read_cache=cache),lambda *_:None,lambda:False)
        a=dict(action="read_file",path=f.name)
        self.assertIn("return 1",registry.execute(a))
        f.write_text("def add(): return 2")
        self.assertIn("return 2",registry.execute(a))
        self.assertIn("跳过",registry.execute(a))
        self.assertIn("return 2",inspect_files(self.root,"find",[f.name],"add"))
        self.assertIn("syntax OK",inspect_files(self.root,"compile",[f.name],""))
        with self.assertRaises(ValueError):inspect_files(self.root,"stats",["../file"],"")
    def test_log_archive_and_excerpt(self):
        import io
        text="EXIT 1\n"+"line\n"*1600+"ValueError: broken\n"+"line\n"*800
        stream=io.BytesIO((text+"password=notpublic").encode())
        name,safe=archive(self.root,"one","t-1-aaaaaa",stream,"EXIT 1","")
        full=(self.root/"one"/name).read_text()
        self.assertEqual(full,safe)
        self.assertNotIn("notpublic",full)
        self.assertIn("ValueError",compress_log(text))
        self.assertTrue(compress_log(text).startswith("EXIT 1"))
        self.assertLess(len(compress_log(text)),len(text))
    def test_command_result_uses_masked_archive(self):
        import sys
        if sys.platform!="win32":self.skipTest("Windows PowerShell")
        tools=Tools(self.root,lambda *_:True,lambda *_:None)
        tools.archive=lambda stream,status:archive(self.root,"one","t-2-bbbbbb",stream,status,"mockcred")
        result=tools.act(dict(action="run_command",command="Write-Output 'password=mockpass'; Write-Output 'hello mockcred'"))
        self.assertIn("EXIT 0",result)
        self.assertIn("hello",result)
        self.assertNotIn("mockpass",result)
        self.assertNotIn("mockcred",result)

    def test_vector_ranking_fixed_corpus(self):
        self.enable()
        self.manage(body="single",tags="guide")
        self.manage(body="broad",tags="guide code a1 a2 a3 a4 a5 a6 a7")
        def ranking():
            return [r["body"] for r in self.m.retrieve(self.scope,self.cid,"guide code")]
        self.assertEqual(ranking(),["broad","single"])
        self.manage("settings",vector=True)
        self.assertEqual(ranking(),["single","broad"])

    def test_cost_gate_actual_usage_and_missing(self):
        for payload in ({"usage":{"prompt_tokens":900,"completion_tokens":100}},{}):
            seen=[]
            budget=TaskBudget(pricing=dict(price_in=1,price_out=2,max_usd=.001),warn=seen.append)
            metrics=TaskMetrics("a",budget=budget)
            metrics.before_attempt()
            metrics.after_response(httpx.Response(200,json=payload))
            self.assertTrue(budget.should_stop())
            with self.assertRaises(BudgetExceeded):metrics.before_attempt()
            self.assertEqual(metrics.api_calls,1)
            if payload:
                self.assertTrue(seen)
                self.assertAlmostEqual(metrics.to_record()["estimated_cost"],.0011)
            else:self.assertIsNone(metrics.to_record()["estimated_cost"])
    def test_no_progress_and_write_replay(self):
        guard=LoopGuard()
        for i in range(5):
            a=dict(action="list_files",path=str(i))
            guard.before(a)
            guard.after(a,"(empty)")
        self.assertTrue(guard.halted)
        guard=LoopGuard()
        a=dict(action="write_file",path="x",content="a")
        self.assertIsNone(guard.before(a))
        guard.after(a,"已写入 x")
        self.assertTrue(guard.before(a))


    def test_slow_without_progress(self):
        clock=[0]
        guard=LoopGuard(clock=lambda:clock[0],idle_seconds=20)
        guard.after(dict(action="read_file"),"empty")
        clock[0]=21
        guard.after(dict(action="read_file"),"empty")
        self.assertTrue(guard.halted)

    def test_recall_consent_rejection_deletion_and_history_boundary(self):
        from desktop_shell import Bridge
        from credential_store import InMemoryCredentialStore
        from test_desktop_v02 import HttpFixture,chat_payload,json_http
        server=HttpFixture(lambda m,p,b,n:json_http(chat_payload("PRIVATE_NOTE" if n==1 else "ok")))
        self.addCleanup(server.close)
        b=Bridge(self.root/"data",credential_backend=InMemoryCredentialStore())
        b.save_provider(dict(id="demo",name="Demo",kind="custom",base_url=server.url,credential_mode="none",selected_model="fixture"))
        cid=b.create_conversation(str(self.root))["conversation"]["id"]
        opts=dict(cid=cid,workspace=str(self.root),provider_id="demo",mode="严格确认")
        r=b.memory_manage("save",dict(opts,kind="project",body="PRIVATE_NOTE",tags="guide"))
        nid=r["entries"][0]["id"]
        b.memory_manage("settings",dict(opts,enabled=True))
        def run(allow):
            self.assertTrue(b.start_task("guide",opts,cid).get("ok"))
            until=time.monotonic()+60
            prompts=[]
            while time.monotonic()<until:
                for ev in b.poll():
                    if ev["kind"]=="approval":
                        if ev["title"].startswith("Memory"):
                            prompts.append(ev["value"])
                            b.answer(ev["id"],allow)
                        else:b.answer(ev["id"],True)
                    if ev["kind"]=="done":
                        self.assertEqual(ev["state"],"complete")
                        return prompts,json.dumps(server.requests[-1])
                time.sleep(.01)
            self.fail("worker timeout")
        seen,payload=run(True)
        self.assertTrue(seen)
        self.assertIn("PRIVATE_NOTE",payload)
        seen,payload=run(False)
        self.assertTrue(seen)
        self.assertNotIn("PRIVATE_NOTE",payload)
        b.memory_manage("delete",dict(opts,id=nid))
        seen,payload=run(True)
        self.assertFalse(seen)
        self.assertNotIn("PRIVATE_NOTE",payload)
        self.assertIn("PRIVATE_NOTE",json.dumps(b.get_conversation(cid)))
        self.assertNotIn("PRIVATE_NOTE",b._audit.path.read_text())

    def test_price_configuration_validation_and_mixed_unknown(self):
        with self.assertRaises(ValueError):self.manage("settings",max_usd=.1)
        m=TaskMetrics("partial")
        for payload in ({"usage":{"prompt_tokens":100,"completion_tokens":2,"prompt_cache_hit_tokens":20}},{}):
            m.before_attempt()
            m.after_response(httpx.Response(200,json=payload))
        self.assertFalse(m.cache_stats_known())
        self.assertFalse(m.to_record()["usage_known"])
        self.assertIsNone(m.to_record()["estimated_cost"])


    def test_all_scopes_privacy_switch_and_purge(self):
        for key in ("p","q"):
            self.m.manage("settings",key,self.cid,dict(enabled=True,price_in=1))
            self.m.manage("save",key,self.cid,self.data)
        self.m.clear(False)
        for key in ("p","q"):
            self.assertFalse(self.m.retrieve(key,self.cid,"guide"))
            self.assertTrue(self.m.manage("list",key,self.cid,{})["entries"])
        self.m.clear(True)
        for key in ("p","q"):
            self.assertFalse(self.m.manage("list",key,self.cid,{})["entries"])
            self.assertEqual(self.m.config(key)["price_in"],1)
