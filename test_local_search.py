import tempfile,time,unittest,os
from pathlib import Path
from unittest.mock import patch
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import PLAN,STRICT
from task_routes import classify

class SearchTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.ws=self.root/"work";self.ws.mkdir()
        self.b=Bridge(self.root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        self.b.add_workspace(str(self.ws))
        self.addCleanup(self.b.stop)
        self.a=self.ws/"a.txt";self.a.write_text("Special A.B\nother line\na.b and A.B\n",encoding="utf8")
        self.z=self.ws/"z.md";self.z.write_text("Not matched\n你好 A.B\n",encoding="utf8")
        self.cid=0

    def execute(self,prompt,mode=STRICT,expected="complete"):
        self.cid+=1
        opts=dict(workspace=str(self.ws),mode=mode,local_only=True)
        with patch("desktop_shell.agent_run") as model,patch.object(self.b,"_ask",side_effect=AssertionError("search approval not expected")):
            self.assertTrue(self.b.can_answer_locally(prompt,opts))
            result=self.b.start_task(prompt,opts,"s"+str(self.cid))
            self.assertTrue(result.get("ok"),result)
            until=time.monotonic()+4
            while self.b._running and time.monotonic()<until:time.sleep(.01)
            model.assert_not_called()
        self.assertFalse(self.b._running)
        events=self.b.poll()
        self.assertEqual([e["state"] for e in events if e["kind"]=="done"],[expected])
        metrics=next(e["value"] for e in events if e["kind"]=="metrics")
        self.assertEqual((metrics["route"],metrics["api_calls"]),("local",0))
        return next(e["value"] for e in events if e["kind"]=="reply")

    def test_multifile_literal_matches_readonly_plan_and_no_model(self):
        prompt='在工作区文件「a.txt」和「z.md」中搜索「a.b」'
        out=self.execute(prompt,PLAN)
        for token in ("a.txt:1","a.txt:3","z.md:2","3 行匹配","SHA-256:"):
            self.assertIn(token,out)
        self.assertNotIn("other line",out)
        self.assertNotIn("Not matched",out)

    def test_no_match_and_result_limit_accurate(self):
        self.a.write_text("ab\n"*77,encoding="utf8")
        self.assertIn("0 行匹配",self.execute('search workspace file "a.txt" for "a.b"'))
        out=self.execute('search workspace file "a.txt" for "ab"')
        self.assertIn("77 行匹配",out)
        self.assertIn("仅展示前 40 行",out)
        self.assertIn("a.txt:40",out);self.assertNotIn("a.txt:41",out)

    def test_long_line_keeps_actual_query_visible(self):
        self.a.write_text("x"*300+"MATCHME"+"y"*300,encoding="utf8")
        out=self.execute('search workspace file "a.txt" for "matchme"')
        self.assertIn("MATCHME",out)
        self.assertTrue(len(out)<700)

    def test_private_and_link_paths_refuse(self):
        self.z.write_text("password='not_for_transfer'\nA.B",encoding="utf8")
        out=self.execute('search workspace files "a.txt" and "z.md" for "a.b"',expected="failed")
        self.assertNotIn("not_for_transfer",out);self.assertNotIn("Special A.B",out)
        outside=self.root/"private.txt";outside.write_text("OUTSIDE",encoding="utf8")
        out=self.execute('search workspace file "../private.txt" for "OUTSIDE"',expected="failed")
        self.assertNotIn("OUTSIDE",out)
        os.link(outside,self.ws/"alias.txt")
        out=self.execute('search workspace file "alias.txt" for "OUTSIDE"',expected="failed")
        self.assertNotIn("OUTSIDE",out)

    def test_anchored_without_extra_tool_context(self):
        prompt='search workspace file "a.txt" for "a.b"'
        self.assertIsNotNone(classify(prompt,{}))
        for bad in (prompt+" then delete it",'search workspace file "a.exe" for "x"','search workspace file "a.txt" for "  "', 'search workspace files "a.txt" and "A.TXT" for "x"'):
            self.assertIsNone(classify(bad,{}),bad)
        for settings in ({"use_mcp":True},{"attachment_ids":["x"]},{"codex":{}},{"skill_id":"plugin"}):
            self.assertIsNone(classify(prompt,settings))
