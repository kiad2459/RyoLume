import base64
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from attachments import parse_attachment
from conversation_flow import route, StreamRedactor
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import PLAN,STRICT,WORKSPACE,LOW,FULL


class RoutingTests(unittest.TestCase):
    def test_routes_are_local_not_a_second_inference(self):
        for question in ("你好呀！","hello there","what is a bicycle?", "解释一下热传递","我今天有点累","谢谢你"):
            self.assertEqual(route(question),"chat",question)
        for task in ("帮我整理桌面上的文件", "把这个保存为文档", "check this repository","为什么项目测试失败了", "联网搜索天气"):
            self.assertEqual(route(task),"tools",task)
        self.assertEqual(route("继续上一步"),"tools")
        self.assertEqual(route("检查这个文件说了什么",attached=True),"document")
        self.assertEqual(route("请分析",tools_selected=True),"tools")
        self.assertEqual(route("你好",manual=True),"terminal")

    def test_connection_secret_split_at_every_offset(self):
        key="fixture_only_ABCDEF"
        for n in range(len(key)):
            parts=[]
            redactor=StreamRedactor(key,parts.append)
            redactor.feed("正文"+key[:n])
            redactor.feed(key[n:]+"结束")
            self.assertEqual("".join(parts),"正文[REDACTED]结束")


class SelectionTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.b=Bridge(self.root/"profile",credential_backend=InMemoryCredentialStore())
        self.b.save_provider(dict(id="offline",kind="custom",name="Offline",base_url="https://example.org/v1",
                                  credential_mode="windows",selected_model="fixture"),"mock-only")
    def add(self, text, cid="sample", name="note.txt"):
        return self.b.add_attachment(cid,name,base64.b64encode(text.encode()).decode())
    def submit(self,a,mode=PLAN,cid="sample",expect_error=False):
        ids=[a["attachment"]["id"]]
        scope=dict(mode=mode,provider="offline",base="https://example.org/v1",model="fixture",
                   workspace=str(self.root),cid=cid,ids=ids)
        options=dict(workspace=str(self.root),provider_id="offline",mode=mode,model="fixture",
                     attachment_ids=ids,attachment_send=scope)
        with patch.object(self.b,"_ask",return_value=False) as ask,patch("desktop_shell.agent_run",return_value="根据资料作答") as model:
            result=self.b.start_task("分析文档",options,cid)
            if expect_error:
                self.assertIn("error",result)
                model.assert_not_called()
                return result["error"]
            self.assertTrue(result.get("ok"),result)
            until=time.monotonic()+4
            while self.b._running and time.monotonic()<until:
                time.sleep(.01)
            self.assertFalse(self.b._running)
            ask.assert_not_called()
            model.assert_called_once()
            events=self.b.poll()
            self.assertFalse([e for e in events if e["kind"] in ("tool","approval","retry")])
            self.assertEqual([e["state"] for e in events if e["kind"]=="done"],["complete"])
            m=next(e["value"] for e in events if e["kind"]=="metrics")
            self.assertEqual(m["route"],"document")
            self.assertGreaterEqual(m["local"]["attachment_ms"],0)
            self.assertTrue(model.call_args.args[2].chat_only)
            return model.call_args.args[0]

    def test_revocation_resolves_a_pending_review(self):
        cfg=dict(workspace=str(self.root),provider_id="offline",mode=FULL)
        def try_tool(prompt,endpoint,t,*args,**kwargs):
            return t.act(dict(action="read_file",path="sample.txt"))
        with patch("desktop_shell.agent_run",side_effect=try_tool):
            self.assertTrue(self.b.start_task("read sample.txt",cfg,"revoke")["ok"])
            end=time.monotonic()+2
            while not self.b._approval and time.monotonic()<end:time.sleep(.01)
            self.assertIsNotNone(self.b._approval)
            nonce=self.b._approval[0]
            self.b.revoke_all_grants()
            end=time.monotonic()+1
            while self.b._running and time.monotonic()<end:time.sleep(.01)
            try:
                self.assertFalse(self.b._running)
                self.assertFalse(self.b.answer(nonce,True)["ok"])
                self.assertFalse(self.b.list_grants()["grants"])
            finally:
                self.b.stop()

    def test_remote_literal_grant_includes_output_for_that_command_only(self):
        cfg=dict(workspace=str(self.root),provider_id="offline",mode=FULL)
        self.b._consent.grant_full("https://example.org/v1",str(self.root.resolve()))
        def try_tool(prompt,endpoint,t,*args,**kwargs):
            t.run=lambda cmd:"EXIT 0"
            for cmd in ("Get-Date","Get-Date","Get-Culture"):
                t.act(dict(action="run_command",command=cmd))
            return "ok"
        prompts=[]
        def answer(title,detail,reusable=False):
            prompts.append((title,detail,reusable))
            return "task" if reusable else True
        with patch.object(self.b,"_ask",side_effect=answer),patch("desktop_shell.agent_run",side_effect=try_tool):
            for cid in ("run1","run2"):
                self.assertTrue(self.b.start_task("运行命令",cfg,cid)["ok"])
                end=time.monotonic()+4
                while self.b._running and time.monotonic()<end:time.sleep(.01)
        self.assertEqual(len(prompts),4)
        self.assertTrue(all("example.org/v1" in p[1] and p[2] for p in prompts))

    def test_failure_keeps_prior_completed_scope_and_excludes_unfinished_input(self):
        cfg=dict(workspace=str(self.root),provider_id="offline",mode=STRICT)
        with patch("desktop_shell.agent_run",side_effect=["RETAIN_THIS_RESULT",ValueError("failed"),"ok"]) as run:
            for task in ("hello","DONT_REPLAY_PRIVATE_FAILURE","继续"):
                self.assertTrue(self.b.start_task(task,cfg,"previous")["ok"])
                end=time.monotonic()+4
                while self.b._running and time.monotonic()<end:time.sleep(.01)
        prompt=run.call_args.args[0]
        self.assertIsInstance(prompt,list)
        self.assertIn({"role":"assistant","content":"RETAIN_THIS_RESULT"},prompt)
        self.assertNotIn("DONT_REPLAY_PRIVATE_FAILURE",str(prompt))
        self.assertEqual([m["role"] for m in prompt],["user","assistant","user"])
        self.assertIn("DONT_REPLAY_PRIVATE_FAILURE",str(self.b._history.load("previous")))

    def test_visible_batch_is_one_shot_in_every_mode(self):
        for n,mode in enumerate((PLAN,STRICT,WORKSPACE,LOW,FULL)):
            cid="mode"+str(n)
            item=self.add("the-only-source",cid)
            self.assertIn("the-only-source",self.submit(item,mode,cid))
            self.submit(item,mode,cid,expect_error=True)
            self.assertNotIn("the-only-source",str(self.b._history.load(cid)))
            self.assertEqual([m["kind"] for m in self.b._history.load(cid)["messages"]],["user","agent"])

    def test_cache_is_by_bytes_and_parser_never_by_name_or_id(self):
        a=self.add("content A")
        self.assertFalse(a["cache_hit"])
        b=self.add("content A",name="two.txt")
        self.assertTrue(b["cache_hit"])
        self.assertNotEqual(a["attachment"]["id"],b["attachment"]["id"])
        self.assertFalse(self.add("content B")["cache_hit"])
        self.assertFalse(self.add("content A",name="two.md")["cache_hit"])
        self.assertNotIn("content A",json.dumps(b))
        self.b.revoke_all_grants()
        self.assertFalse(self.add("content A",cid="fresh")["cache_hit"])

    def test_large_selection_keeps_the_last_line_and_no_hidden_excerpt(self):
        item=self.add("a"*13500+"\nImportant conclusion END_321")
        self.assertFalse(item["attachment"]["truncated"])
        self.assertIn("Important conclusion END_321",self.submit(item))
        oversized=self.add("a"*16000+"\n"+"b"*16000+"\nThe final answer")
        self.assertIn("30,000",self.submit(oversized,expect_error=True))
        sliced=self.b.select_attachment_range("sample",oversized["attachment"]["id"],3,3)
        self.assertNotIn("error",sliced)
        self.assertIn("error",self.b.select_attachment_range("another",sliced["attachment"]["id"],1,1))
        self.assertIn("error",self.b.select_attachment_range("sample",sliced["attachment"]["id"],3,100))
        self.submit(oversized,expect_error=True)
        prompt=self.submit(sliced)
        self.assertIn("The final answer",prompt)
        self.assertNotIn("a"*100,prompt)

    def test_selected_long_document_with_declared_capacity(self):
        self.b._config["providers"][0]["model_metadata"]={"fixture":{"context_length":150000}}
        a=self.add("a"*37000+"\nFULL_END_MUST_ARRIVE")
        self.assertIn("FULL_END_MUST_ARRIVE",self.submit(a))

    def test_deduplicate_only_identical_reattached_body(self):
        from attachments import selected_prompt
        first=parse_attachment("one.txt",base64.b64encode(b"exact_payload").decode())
        other=parse_attachment("two.txt",base64.b64encode(b"exact_payload").decode())
        packet=selected_prompt([first,other],None)
        self.assertEqual(packet.count("exact_payload"),1)
        self.assertIn("one.txt",packet)
        self.assertIn("two.txt",packet)
