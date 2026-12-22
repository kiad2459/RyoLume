"""Regression fixtures. Local-only, no real credentials or public API calls."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core import Tools,Endpoint
from account_access import AccountTools
from desktop_shell import Bridge
from credential_store import InMemoryCredentialStore
from permission_policy import LOW,FULL,PLAN,STRICT,WORKSPACE,PermissionPolicy
from workspace_reads import classify,repeatable
from public_search import authorized_search,results


class InlineAccessTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=Path.home())
        self.addCleanup(tmp.cleanup)
        self.ws=Path(tmp.name).resolve()/"work"
        self.ws.mkdir()
        (self.ws/"note a.txt").write_text("only a fixture")
        self.bridge=Bridge(self.ws.parent/"data",credential_backend=InMemoryCredentialStore())
        self.bridge.save_provider(dict(id="local",name="Local",kind="custom",credential_mode="none",
            base_url="http://127.0.0.1:1/v1",selected_model="mock"))
        self.opts=dict(provider_id="local",workspace=str(self.ws),mode=LOW)

    def exercise(self,fn,choices=(),task="check",mode=LOW):
        b=self.bridge
        approvals=[]
        with patch("desktop_shell.agent_run",side_effect=lambda text,ep,t,*a,**kw:fn(t)):
            response=b.start_task(task,dict(self.opts,mode=mode),"test")
            self.assertTrue(response.get("ok"),response)
            end=time.monotonic()+8
            while time.monotonic()<end:
                for e in b.poll():
                    if e["kind"]=="approval":
                        self.assertNotIn(e["id"],[r["id"] for r in approvals])
                        approvals.append(e)
                        self.assertLessEqual(len(approvals),len(choices),e)
                        value=choices[len(approvals)-1]
                        if value=="stop":
                            b.stop()
                        else:
                            if value=="task":self.assertTrue(e["reusable"])
                            self.assertTrue(b.answer(e["id"],bool(value),value=="task")["ok"])
                        self.assertFalse(b.answer(e["id"],True)["ok"])
                    if e["kind"]=="done":
                        self.assertEqual(len(approvals),len(choices))
                        self.assertNotEqual(e["state"],"failed")
                        return approvals
                time.sleep(.01)
        self.fail("task timeout")

    def test_greetings_all_modes_no_local_approval(self):
        for mode in (LOW,FULL,WORKSPACE,PLAN,STRICT):
            self.exercise(lambda t:"hello",task="你好！",mode=mode)

    def test_directory_metadata_content_no_shell(self):
        for mode,cls in [(LOW,Tools),(FULL,AccountTools)]:
            tool=cls(self.ws,lambda *_:self.fail("unexpected approval"),lambda *_:None,permission=PermissionPolicy(mode))
            with patch.object(tool,"run",side_effect=AssertionError("shell invoked")):
                for cmd,msg in [('Get-ChildItem -Path . -File -Filter "*.txt" -Name',"note a.txt"),
                                ("Get-Item -LiteralPath 'note a.txt'","bytes"),("Test-Path 'note a.txt'","True"),
                                ("Get-Content 'note a.txt'","only a fixture")]:
                    self.assertIn(msg,tool.act(dict(action="run_command",command=cmd)))

    def test_grammar_and_final_paths(self):
        for cmd in ["Get-Location; whoami","Get-ChildItem | Out-File x","Get-Item . >x","Get-ChildItem ..",
                "Get-Item .env","Get-ChildItem C:\\","Get-Item 'a.txt:stream'","Get-Location\nwhoami",
                "Get-Item $(whoami)","Get-Item $x","Get-ChildItem -File -Directory","Get-Item ./a/../b",
                "Get-ChildItem -Recurse","Get-ChildItem -Path . -Path .","Get-ChildItem -Filter *.txt;whoami",
                "Get-Content '\\\\server\\share'","Get-Item -LiteralPath CON","Get-Item 'note a.txt.'"]:
            self.assertIsNone(classify(cmd,self.ws),cmd)
            self.assertFalse(repeatable(cmd))
        self.assertIsNotNone(classify(f'Get-Content -Path "{self.ws / "note a.txt"}" -TotalCount 2',self.ws))
        self.assertIsNone(classify(f'Get-Item "{self.ws.parent / "outside.txt"}"',self.ws))
        os.link(self.ws/"note a.txt",self.ws/"alias.txt")
        self.assertIsNone(classify("Get-Item alias.txt",self.ws))

    def test_strict_and_plan_unchanged(self):
        for mode in (PLAN,STRICT,WORKSPACE):
            seen=[]
            tool=Tools(self.ws,lambda *a:seen.append(a) or False,lambda *_:None,permission=PermissionPolicy(mode))
            tool.act(dict(action="run_command",command="Get-Location"))
            self.assertEqual(len(seen),int(mode!=PLAN))

    def test_grant_exact_and_expires(self):
        results=[]
        def work(t):
            t.run=lambda c:results.append(c) or "EXIT 0"
            for cmd in ("Get-Date","Get-Date","Get-Culture"):
                t.act(dict(action="run_command",command=cmd))
            return "ok"
        self.exercise(work,[True,"task",True])
        self.assertEqual(results,["Get-Date","Get-Date","Get-Culture"])
        self.exercise(work,[False])
        self.assertEqual(len(results),3)

    def test_revoke_during_task(self):
        sent=[]
        def work(t):
            t.run=lambda c:sent.append(c) or "EXIT 0"
            t.act(dict(action="run_command",command="Get-Date"))
            self.bridge.revoke_all_grants()
            t.act(dict(action="run_command",command="Get-Date"))
            return "ok"
        self.exercise(work,[True,"task"])
        self.assertEqual(sent,["Get-Date"])

    def test_refusal_and_cancellation_block_replay(self):
        for answer in (False,"stop"):
            sent=[]
            def work(t):
                t.run=lambda c:sent.append(c) or "EXIT 0"
                for c in ["Get-Date","Get-Date","get-date","Get-Culture"]:
                    t.act(dict(action="run_command",command=c))
                return "ok"
            self.bridge.revoke_all_grants()
            self.exercise(work,[True,answer])
            self.assertFalse(sent)

    def test_high_risk_no_task_grant(self):
        def work(t):return t.act(dict(action="run_command",command="Remove-Item note.txt"))
        approvals=self.exercise(work,[True,False],mode=FULL)
        self.assertFalse(approvals[-1]["reusable"])

    def test_full_scope_external_disclosure_denial_and_workspace_read(self):
        remote=Endpoint("https://example.org/v1","offline","",True)
        external=self.ws.parent/"outside.txt"
        external.write_text("private")
        seen=[]
        t=AccountTools(self.ws,lambda title,_:seen.append(title) or False,lambda *_:None,permission=PermissionPolicy(FULL),endpoint=remote)
        self.assertIn("note a.txt",t.act(dict(action="run_command",command="Get-ChildItem -File")))
        self.assertEqual(seen,[])
        for _ in range(2):
            self.assertNotIn("private",t.act(dict(action="read_file",path=str(external))))
        self.assertEqual(len(seen),1)
        self.assertIn("发送授权",seen[0])

    def test_one_time_is_not_task_choice(self):
        called=[]
        def work(t):
            t.run=lambda cmd:called.append(cmd) or "EXIT 0"
            for _ in range(2):t.act(dict(action="run_command",command="Get-Date"))
            return "ok"
        self.exercise(work,[True,True,False])
        self.assertEqual(called,["Get-Date"])

    def test_search_disclosure_and_parser(self):
        t=AccountTools(self.ws,lambda *_:False,lambda *_:None,permission=PermissionPolicy(FULL))
        t.user_text="/search public topic"
        t.access_guard=lambda *_:True
        with patch("public_search.search",return_value="ok") as search:
            self.assertEqual(authorized_search(t,"public topic"),"ok")
            self.assertIn("Blocked",authorized_search(t,"password=secret"))
            self.assertIn("declined",authorized_search(t,"private topic"))
            search.assert_called_once_with("public topic")
        feed=b'<rss><channel><item><title>Page</title><link>https://example.org</link><description>Example</description></item></channel></rss>'
        self.assertIn("Page\nhttps://example.org\nExample",results(feed))
