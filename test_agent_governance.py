import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from agent_governance import Governance, canonical_key, normalize_config
from core import Tools
from loop_guard import LoopGuard
from tool_plugins import ToolRegistry

class GovernanceP0Tests(unittest.TestCase):
    def test_key_canonical_and_business_values_preserved(self):
        self.assertEqual(canonical_key("search",{"a":1,"b":[2,3]}),canonical_key("search",{"b":[2,3],"a":1}))
        self.assertNotEqual(canonical_key("search",{"b":[2,3]}),canonical_key("search",{"b":[3,2]}))
        self.assertEqual(canonical_key("search",{"q":"a","traceId":"x"},("traceId",)),canonical_key("search",{"q":"a","traceId":"y"},("traceId",)))
        self.assertNotEqual(canonical_key("search",{"timestamp":"y"}),canonical_key("search",{"timestamp":"x"}))

    def test_observe_only_allows_and_counts(self):
        g=Governance({"observeOnly":True});a={"query":"hello"}
        g.after_tool("search",a,"found",read_only=True,revision="v1")
        self.assertEqual(g.before_tool("search",a,read_only=True,revision="v1").action,"allow")
        self.assertEqual(g.snapshot()["would_reuse"],1)
        self.assertEqual(g.snapshot()["duplicate_blocked"],0)

    def test_exact_reuse_ttl_and_scope(self):
        now=[0];g=Governance({"observeOnly":False,"maxWallTimeMs":600000},clock=lambda:now[0])
        a={"q":"one"};self.assertEqual(g.before_tool("search",a,read_only=True,revision="v1").action,"allow")
        g.after_tool("search",a,"evidence",read_only=True,revision="v1")
        d=g.before_tool("search",a,read_only=True,revision="v1");self.assertEqual(d.action,"reuse")
        self.assertEqual(json.loads(d.text)["ref"],"obs_1")
        self.assertEqual(g.before_tool("search",a,read_only=True,revision="v2").action,"allow")
        self.assertEqual(g.before_tool("search",a,read_only=True,revision="v1").action,"reuse")
        self.assertEqual(g.before_tool("search",a,read_only=True,revision="v1").action,"block")
        now[0]=301;self.assertEqual(g.before_tool("search",a,read_only=True,revision="v1").action,"allow")

    def test_write_never_cached_and_invalidates(self):
        g=Governance({"observeOnly":False});a={"path":"x"}
        g.after_tool("read_file",a,"hello",read_only=True,revision="v")
        g.after_tool("write_file",a,"已写入")
        self.assertFalse(g.cache)
        self.assertEqual(g.before_tool("write_file",a,read_only=False,revision="v").action,"allow")

    def test_refresh_and_errors(self):
        g=Governance({"observeOnly":False},user_text="请刷新最新数据")
        a={"q":"x"};g.after_tool("search",a,"result",read_only=True,revision="1")
        self.assertEqual(g.before_tool("search",a,read_only=True,revision="1").action,"allow")
        b=Governance({"observeOnly":False});b.after_tool("search",a,"操作失败：404",read_only=True,revision="1")
        self.assertFalse(b.cache)
        c=Governance({"observeOnly":False,"cacheErrors":True});c.after_tool("search",a,"操作失败：404",read_only=True,revision="1")
        self.assertEqual(json.loads(c.before_tool("search",a,read_only=True,revision="1").text)["status"],"error")

    def test_all_hard_budgets_before_effect(self):
        g=Governance({"maxSteps":1})
        self.assertEqual(g.before_llm({"messages":[]}).action,"allow")
        g.after_llm({"prompt_tokens":1,"completion_tokens":1})
        self.assertEqual(g.before_llm({"messages":[]}).reason,"budget_steps")
        self.assertEqual(g.before_tool("read_file",{}).action,"stop")
        h=Governance({"maxToolCalls":1})
        self.assertEqual(h.before_tool("x",{}).action,"allow")
        self.assertEqual(h.before_tool("x",{}).reason,"budget_tool_calls")
        j=Governance({"maxInputTokensPerTask":1000});self.assertEqual(j.before_llm({"messages":[{"content":"x"*2000}]}).reason,"budget_tokens")
        t=[0];k=Governance({"maxWallTimeMs":1000},clock=lambda:t[0]);t[0]=2
        self.assertEqual(k.before_tool("x",{}).reason,"budget_wall_time")

    def test_real_registry_cache_and_authorization(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.txt";p.write_text("hello evidence",encoding="utf8")
            executor=Tools(d,lambda *_:True,lambda *_:None)
            g=Governance({"observeOnly":False})
            r=ToolRegistry(executor,lambda *_:None,lambda:False,governance=g)
            a={"action":"read_file","path":"data.txt"}
            self.assertIn("hello evidence",r.execute(a))
            self.assertTrue(json.loads(r.execute(a))["reused"])
            self.assertEqual(r.count,1)
            p.write_text("updated evidence",encoding="utf8")
            self.assertIn("updated evidence",r.execute(a));self.assertEqual(r.count,2)
            executor.file_denied=True
            self.assertIn("拒绝",r.execute(a))
            self.assertEqual(r.count,2)

    def test_governance_exception_falls_back(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d,"x").write_text("real content",encoding="utf8")
            g=Governance({"observeOnly":False})
            def crash(*a,**k):raise RuntimeError("failure")
            g.before_tool=crash
            r=ToolRegistry(Tools(d,lambda *_:True,lambda *_:None),lambda *_:None,lambda:False,governance=g)
            self.assertIn("real content",r.execute({"action":"read_file","path":"x"}))
            self.assertEqual(g.snapshot()["governance_errors"],1)

    def test_secret_does_not_appear_in_metrics(self):
        logs=[];g=Governance({"observeOnly":False},log=logs.append)
        a={"query":"sk-test-sensitive-string"};g.after_tool("search",a,"result",read_only=True,revision="v")
        g.before_tool("search",a,read_only=True,revision="v")
        self.assertNotIn(a["query"],json.dumps([logs,g.snapshot(),g.records]))
        self.assertFalse(normalize_config({})["observeOnly"])
        self.assertTrue(normalize_config({"observeOnly":True})["observeOnly"])
