"""Offline regression contracts for task accounting and evidence controls."""
from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import httpx

from agent_governance import Governance
from config_store import default_config, normalize_config
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from loop_guard import LoopGuard
from task_metrics import TaskBudget, TaskMetrics, BudgetExceeded
from token_estimation import estimate_tokens, estimate_request


def packet(text="hello", output=64):
    return {"messages":[{"role":"user","content":text}],"max_tokens":output}


def request(text="hello", output=64):
    return httpx.Request("POST","http://127.0.0.1/v1/chat/completions",json=packet(text,output))


def response(usage=None):
    return httpx.Response(200,json={"choices":[{"message":{"content":"small answer"}}],"usage":usage})


class Accounting(unittest.TestCase):
    def test_t01_mixed_scripts_json_tools_and_images(self):
        payload={"messages":[{"role":"user","content":"中"*20000}]}
        self.assertEqual(len(json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode()),60043)
        for val in [payload, packet("a"*20000), packet("中en文"*5000),
                    packet('{"X":2056,"hello":"abc"}'*1000),
                    dict(packet("print('abc123')\n"*1400),tools=[{"type":"function","function":{"name":"something"}}])]:
            g=Governance()
            d=g.before_llm(val)
            self.assertEqual(d.action,"allow")
            g.after_llm(None,attempt_id=d.attempt_id)
            ledger=g.ledger.snapshot()
            self.assertEqual(ledger["estimated_input"],estimate_request(val)[0])
            self.assertEqual(ledger["observed_total_tokens"],0)
            self.assertGreater(ledger["estimated_input"],0)
            self.assertLess(ledger["estimated_input"],len(json.dumps(val,ensure_ascii=False).encode()))
            self.assertEqual(ledger["attempts"][0]["method"],"mixed_script_v1")
        pic=packet([{"type":"image_url","image_url":{"url":"data:image/png;base64,"+"a"*1000000}}])
        n,method=estimate_request(pic)
        self.assertTrue(0<n<10000)
        self.assertIn("image_estimate",method)

    def test_t02_ids_single_settlement_actual_missing_and_cache(self):
        meter=TaskMetrics("meter",budget=TaskBudget.from_settings({}))
        a=meter.before_attempt(request("first"))
        b=meter.before_attempt(request("第二次"))
        self.assertNotEqual(a,b)
        self.assertEqual(meter.budget.snapshot()["reserved_output"],128)
        reply=response(dict(prompt_tokens=12,completion_tokens=8,prompt_cache_hit_tokens=7))
        meter.after_response(reply,a)
        meter.after_response(reply,a)
        meter.after_response(response(),b)
        meter.after_transport_error(RuntimeError(),b)
        r=meter.to_record()
        self.assertEqual((r["api_calls"],r["total_tokens"],r["errors"]),(2,20,0))
        self.assertEqual((r["cache_read_tokens"],r["cache_miss_tokens"]),(7,5))
        self.assertEqual(r["budget"]["reserved_input"],0)
        self.assertEqual(r["budget"]["observed_total_tokens"],20)
        self.assertGreater(r["budget"]["estimated_output"],0)
        self.assertFalse(r["usage_known"])
        self.assertIsNone(r["estimated_cost"])
        self.assertNotIn("第二次",json.dumps(r,ensure_ascii=False))

    def test_t03_concurrent_reservations_are_atomic(self):
        body=packet()
        one=estimate_request(body)[0]+64
        shared=TaskBudget.from_settings({"max_total_tokens":2*one})
        def reserve(_):
            try:return shared.reserve(body)
            except BudgetExceeded:return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            accepted=[a for a in pool.map(reserve,range(8)) if a]
        self.assertEqual(len(set(accepted)),2)
        self.assertEqual(shared.snapshot()["reserved_output"],128)
        for a in accepted:self.assertTrue(shared.release(a))
        self.assertEqual(shared.snapshot()["reserved_input"],0)

    def test_t03_transport_status_and_retries(self):
        m=TaskMetrics("attempts",budget=TaskBudget.from_settings({}))
        aid=m.before_attempt(request())
        m.after_response(httpx.Response(429,json={"error":"busy"}),aid)
        m.after_transport_error(httpx.ConnectTimeout(""),m.before_attempt(request()))
        self.assertEqual(m.budget.used,0)
        m.after_transport_error(httpx.ReadTimeout(""),m.before_attempt(request("maybe sent")))
        m.after_response(response(dict(input_tokens=9,output_tokens=3)),m.before_attempt(request()))
        row=m.to_record()
        self.assertEqual(row["api_calls"],4)
        self.assertEqual(row["budget"]["uncertain"],1)
        self.assertEqual([a["status"] for a in row["budget"]["attempts"]],
                         ["rate_limited","not_sent","uncertain","ok"])
        self.assertEqual(row["total_tokens"],12)
        self.assertGreater(row["budget"]["estimated_tokens"],0)
        self.assertFalse(row["usage_known"])
        self.assertEqual(row["budget"]["reserved_input"],0)

    def test_t03_guard_attempts_not_indexed_by_thread(self):
        g=Governance()
        a=g.before_llm(packet("one"))
        b=g.before_llm(packet("two"))
        self.assertNotEqual(a.attempt_id,b.attempt_id)
        g.after_llm(attempt_id=a.attempt_id,status="rejected")
        g.after_llm(attempt_id=b.attempt_id,usage={"input_tokens":4,"output_tokens":2})
        g.after_llm(attempt_id=b.attempt_id,usage={"input_tokens":4,"output_tokens":2})
        self.assertEqual(g.charged_input,4)
        self.assertEqual(g.snapshot()["input_tokens"],4)
        self.assertFalse(g.ledger.pending)

    def test_t07_batches_require_real_progress(self):
        m=TaskMetrics("bounded",budget=TaskBudget.from_settings({}))
        for _ in range(24):
            m.after_response(response(dict(input_tokens=9000,output_tokens=500)),m.before_attempt(request()))
            m.budget.verified_progress()
        self.assertEqual(m.budget.progress,24)
        self.assertFalse(m.budget.should_stop())
        self.assertGreater(m.budget.batches,1)
        stalled=TaskMetrics("stalled",budget=TaskBudget.from_settings({}))
        for _ in range(12):
            stalled.after_response(response(),stalled.before_attempt(request()))
        with self.assertRaises(BudgetExceeded) as exc:stalled.before_attempt(request())
        self.assertEqual(exc.exception.code,"no_progress")
        self.assertEqual(stalled.api_calls,12)

    def test_t08_preflight_token_and_price_caps_no_dispatch(self):
        for kwargs in (dict(budgets={"max_total_tokens":500}),
                       dict(budgets={},pricing=dict(price_in=10,price_out=20,max_usd=.001))):
            m=TaskMetrics("hard",budget=TaskBudget.from_settings(**kwargs))
            with self.assertRaises(BudgetExceeded):m.before_attempt(request("中"*1000))
            self.assertEqual(m.api_calls,0)
            self.assertFalse(m.budget.pending)
            self.assertTrue(m.budget.exceeded)
        m=TaskMetrics("timeout",budget=TaskBudget.from_settings({"max_total_tokens":500}))
        m.after_transport_error(httpx.ReadTimeout(""),m.before_attempt(request()))
        with self.assertRaises(BudgetExceeded):m.before_attempt(request())
        self.assertEqual(m.api_calls,1)

    def test_t08_profile_provenance_and_conservative_migration(self):
        raw=default_config()
        raw.pop("budget_policy")
        raw["agentGuard"]["observeOnly"]=False
        raw["budgets"]["max_total_tokens"]=42000
        clean=normalize_config(raw)
        self.assertTrue(clean["agentGuard"]["observeOnly"])
        self.assertEqual(clean["budget_policy"]["hard"],["max_total_tokens"])
        self.assertEqual(normalize_config(clean),clean)
        raw["agentGuard"]["maxInputTokensPerTask"]=12400
        self.assertIn("maxInputTokensPerTask",normalize_config(raw)["budget_policy"]["hard"])
        with tempfile.TemporaryDirectory() as tmp:
            b=Bridge(Path(tmp),credential_backend=InMemoryCredentialStore(),seed_bundle=False)
            self.assertTrue(b.save_preferences({"budgets":{"max_total_tokens":50000}}).get("ok"))
            self.assertEqual(b._config_store.load()["budget_policy"]["hard"],["max_total_tokens"])

    def test_t10_read_reuse_requires_revision_range_and_intent(self):
        g=Governance({"observeOnly":False,"maxConsecutiveSameTool":20})
        args={"path":"a","start":2,"end":4}
        g.after_tool("read_document",args,"evidence",read_only=True,revision="v")
        def probe(params,**kw):
            return g.before_tool("read_document",params,revision=kw.pop("revision","v"),read_only=True,**kw)
        self.assertEqual(probe(args).action,"reuse")
        self.assertEqual(probe(args,revision="v2").action,"allow")
        self.assertEqual(probe(dict(args,end=5)).action,"allow")
        self.assertEqual(probe(args,refresh=True).action,"allow")
        self.assertEqual(probe(args,revision="").action,"allow")

    def test_t11_pages_are_progress_and_repeated_errors_are_not(self):
        guard=LoopGuard()
        for i in range(12):
            action={"action":"read_document","path":"file.pdf","start":i+1,"end":i+1}
            self.assertIsNone(guard.before(action))
            self.assertIsNone(guard.after(action,"same totals"))
        g=Governance({"observeOnly":True})
        for _ in range(2):
            g.before_tool("search_files",{"query":"q"},read_only=True)
            g.after_tool("search_files",{"query":"q"},"操作失败：同一错误",read_only=True)
        self.assertEqual(g.before_tool("search_files",{"query":"q"},read_only=True).action,"block")

    def test_t12_mutations_cannot_be_reused_even_if_label_is_spoofed(self):
        g=Governance({"observeOnly":False})
        for tool in ("write_file","run_command","delete_item","send_remote"):
            g.after_tool(tool,{},"ok",read_only=True,revision="v")
            self.assertEqual(g.before_tool(tool,{},read_only=True,revision="v").action,"allow")
        self.assertEqual(len(g.cache),0)

    def test_t13_small_budget_loads_deferred_schema_without_permission_drift(self):
        from core import Endpoint,Tools
        from agent_engine import agent_run
        from test_streaming import fixture
        from test_desktop_v02 import chat_payload
        def server(h,requests):
            reply=chat_payload("verified",dict(prompt_tokens=60,completion_tokens=8))
            if len(requests)<3:
                op,args=(("governance_load_tool",{"name":"read_file"}) if len(requests)==1
                         else ("read_file",{"path":"known.txt"}))
                reply["choices"][0].update(finish_reason="tool_calls",message={
                    "role":"assistant","content":None,"tool_calls":[{"id":"c"+str(len(requests)),
                    "type":"function","function":{"name":op,"arguments":json.dumps(args)}}]})
            h.start(False)
            h.send(json.dumps(reply).encode())
        with tempfile.TemporaryDirectory() as tmp,fixture(server) as (base,requests):
            Path(tmp,"known.txt").write_text("EVIDENCE_713",encoding="utf8")
            tools=Tools(tmp,lambda *_:False,lambda *_:None)
            tools.user_text="list files"
            meter=TaskMetrics("lazy",budget=TaskBudget.from_settings({"max_total_tokens":3500}))
            answer=agent_run(tools.user_text,Endpoint(base,"fixture"),tools,lambda *_:None,
                             provider={"rate_limit_retries":0},task_metrics=meter)
            names=lambda row:{t["function"]["name"] for t in row["tools"]}
            self.assertEqual(answer,"verified")
            self.assertEqual(len(requests),3)
            self.assertNotIn("read_file",names(requests[0]))
            self.assertIn("read_file",names(requests[1]))
            self.assertIn("EVIDENCE_713",str(requests[2]["messages"]))
            self.assertEqual(requests[0]["messages"][0],requests[1]["messages"][0])
            for i,req in enumerate(requests):
                self.assertLessEqual(estimate_request(req)[0]+req["max_completion_tokens"]+68*i,3500)

    def test_t14_broken_optional_observer_cannot_cancel_limits(self):
        g=Governance({"observeOnly":True,"maxSteps":1})
        with patch.object(g,"observe_request",side_effect=RuntimeError):
            d=g.before_llm(packet())
            g.after_llm({"prompt_tokens":1,"completion_tokens":1},attempt_id=d.attempt_id)
            self.assertEqual(g.before_llm(packet()).action,"stop")
        self.assertEqual(g.ledger.requests_started,1)
        self.assertEqual(g.snapshot()["governance_errors"],1)
