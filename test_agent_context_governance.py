import json
import unittest
from agent_governance import Governance
from agent_context_governance import SchemaLoader, compress_output, group_tool_pairs, query_similar, token_estimate

class P1Tests(unittest.TestCase):
    def test_semantic_only_same_intent_and_filters(self):
        a={"query":"climate policy archive","region":"EU"}
        b={"query":"climate policy archive?","region":"EU"}
        for obs in (False,True):
            g=Governance({"observeOnly":obs})
            g.after_tool("search",a,"policy evidence",read_only=True,revision="web")
            r=g.before_tool("search",b,read_only=True,revision="web")
            self.assertEqual(r.action,"allow" if obs else "block")
            self.assertEqual(g.snapshot()["semantic_duplicate_blocked"],0 if obs else 1)
            self.assertEqual(g.before_tool("search",{**b,"region":"US"},read_only=True,revision="web").action,"allow")
        self.assertFalse(query_similar("policy 2025","policy 2026"))
        self.assertFalse(query_similar("policy includes tax","policy excludes tax"))
        self.assertFalse(query_similar("abc?","abc",tool="search_files"))

    def test_consecutive_and_error_loop(self):
        x={"query":"same"};g=Governance({"observeOnly":False,"maxSameKeyHits":10})
        g.before_tool("search",x,read_only=True,revision="v")
        g.after_tool("search",x,"facts",read_only=True,revision="v")
        for _ in range(2):self.assertEqual(g.before_tool("search",x,read_only=True,revision="v").action,"reuse")
        d=g.before_tool("search",x,read_only=True,revision="v")
        self.assertEqual(d.action,"block");self.assertIn("obs_1",d.text);self.assertEqual(g.snapshot()["loop_aborts"],1)
        h=Governance({"observeOnly":False})
        for _ in range(2):
            self.assertEqual(h.before_tool("search",x,read_only=True,revision="v").action,"allow")
            h.after_tool("search",x,"操作失败：404",read_only=True,revision="v")
        self.assertEqual(h.before_tool("search",x,read_only=True,revision="v").reason,"error_loop")
        self.assertEqual(h.snapshot()["error_loop_aborts"],1)

    def test_large_result_compression_and_ref(self):
        text="doc_id: DOC-7\nurl: https://example.invalid/evidence\nerrorCode: E42\n2026-12-25 value 18.75\n"+"detailed source evidence in the verified report. "*500
        result,changed=compress_output(text,"evidence",800,"obs_1")
        self.assertTrue(changed);self.assertLessEqual(token_estimate(result),800)
        parsed=json.loads(result)
        self.assertEqual(parsed["ref"],"obs_1")
        for fact in ("DOC-7","https://example.invalid/evidence","E42","2026-12-25","18.75"):self.assertIn(fact,result)
        g=Governance({"observeOnly":False});out=g.after_tool("read_file",{"path":"x"},text,read_only=True,revision="v")
        self.assertTrue(json.loads(out)["truncated"])
        self.assertEqual(json.loads(g.evidence_text("obs_1",0,500))["content"],text[:500])

    def test_schema_topk_and_stable_order(self):
        metadata={f"t{i}":{"description":"search evidence" if i%2 else "write file","tags":()} for i in range(9)}
        loader=SchemaLoader(5);a,b=loader.select(metadata,"search")
        self.assertEqual(len(a),5);self.assertEqual(len(b),4)
        self.assertEqual(a,loader.select(metadata,"different task stage")[0])
        self.assertTrue(loader.request(b[0],metadata));c,_=loader.select(metadata,"search")
        self.assertIn(b[0],c);self.assertEqual(len(c),5)

    def test_context_compaction_drops_whole_groups(self):
        from langchain_core.messages import HumanMessage,AIMessage,ToolMessage
        g=Governance({"observeOnly":False,"recentToolPairs":5,"compactionHighWaterPairs":7})
        messages=[HumanMessage(content="current user request")]
        for n in range(8):
            a={"path":str(n)};text=f"source {n} fact"
            returned=g.after_tool("read_file",a,text,read_only=True,revision=str(n))
            messages.extend([AIMessage(content="",tool_calls=[{"name":"read_file","args":a,"id":f"c{n}"}]),ToolMessage(content=returned,tool_call_id=f"c{n}")])
        compact=g.compact_messages(messages)
        self.assertEqual(len(group_tool_pairs(compact)),5)
        # EvidenceLedger must be appended at the tail (never inserted at index 0) to protect KV-cache prefix.
        self.assertEqual(compact[0].content,"current user request")
        self.assertTrue(compact[-1].content.startswith("EvidenceLedger"))
        for i in range(1,4):self.assertIn("obs_"+str(i),compact[-1].content)
        self.assertEqual(len(group_tool_pairs(messages)),8)
        observed=Governance({"observeOnly":True});self.assertEqual(observed.compact_messages(messages),messages)

    def test_prompt_prefix_stable(self):
        g=Governance()
        def payload(text,tools):
            return {"messages":[{"role":"system","content":"stable prefix"},{"role":"user","content":text}],"tools":tools}
        g.before_llm(payload("dynamic one",[{"name":"x"}]));g.after_llm({"prompt_tokens":2,"completion_tokens":1})
        g.before_llm(payload("dynamic two",[{"name":"x"}]));g.after_llm({"prompt_tokens":2,"completion_tokens":1})
        self.assertEqual(g.snapshot()["prefix_changes"],0)
        g.before_llm(payload("dynamic two",[{"name":"y"}]))
        self.assertEqual(g.snapshot()["prefix_changes"],1)

    def test_actual_graph_repeated_search_fixture(self):
        from benchmarks.agent_governance_ab import compare
        r=compare();base=r["baseline"];opt=r["optimized"]
        self.assertTrue(base["task_success"],base)
        self.assertTrue(opt["task_success"],opt)
        self.assertEqual(opt["actual_searches"],1)
        self.assertGreaterEqual(opt["duplicate_blocked"],2)
        self.assertGreater(r["estimated_token_reduction"],0)

    def test_actual_schema_on_demand_and_plugin_inner_result(self):
        import tempfile
        from pathlib import Path
        from core import Tools, Endpoint
        from agent_engine import agent_run
        from test_streaming import fixture
        from task_metrics import TaskMetrics
        from example_plugins.word_count import WordCountPlugin
        def send(h,r,tool=None,args=None,final="done"):
            msg={"role":"assistant","content":final}
            finish="stop"
            if tool:
                msg={"role":"assistant","content":None,"tool_calls":[{"id":"c"+str(len(r)),"type":"function","function":{"name":tool,"arguments":json.dumps(args)}}]}
                finish="tool_calls"
            h.start(False);h.send(json.dumps({"id":"test","object":"chat.completion","created":1,"model":"fixture","choices":[{"index":0,"message":msg,"finish_reason":finish}],"usage":{"prompt_tokens":50,"completion_tokens":10,"total_tokens":60}}).encode())
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.txt";p.write_text("word "*2000,encoding="utf8")
            t=Tools(d,lambda *_:True,lambda *_:None);t.access_guard=lambda _:True;t.user_text="search files"
            def respond(h,r):
                names={x["function"]["name"] for x in r[-1].get("tools",[])}
                if len(r)==1:
                    self.assertIn("governance_load_tool",names)
                    self.assertIn("read_file",names)
                    send(h,r,"governance_load_tool",{"name":"read_file"})
                elif len(r)==2:
                    # Mask, Don't Remove: request.tools stays byte-identical across turns.
                    self.assertEqual(r[0].get("tools"),r[1].get("tools"))
                    last_tool=next(m["content"] for m in reversed(r[-1]["messages"]) if m.get("role")=="tool")
                    self.assertIn("read_file",last_tool)
                    send(h,r,"read_file",{"path":"x.txt"})
                else:
                    last_tool=next(m["content"] for m in reversed(r[-1]["messages"]) if m.get("role")=="tool")
                    self.assertIn("truncated",last_tool)
                    send(h,r,final="schema loaded")
            with fixture(respond) as (url,reqs):
                result=agent_run(t.user_text,Endpoint(url,"fixture"),t,lambda *_:None,provider={"rate_limit_retries":0},governance_config={"observeOnly":False,"schemaTopK":1})
                self.assertEqual(result,"schema loaded")
            def plugin(h,r):
                if len(r)==1:send(h,r,"count_words",{"path":"x.txt"})
                else:
                    last_tool=next(m["content"] for m in reversed(r[-1]["messages"]) if m.get("role")=="tool")
                    self.assertIn("2000 words",last_tool)
                    send(h,r,final="count verified")
            with fixture(plugin) as (url,reqs):
                result=agent_run("count words",Endpoint(url,"fixture"),t,lambda *_:None,provider={"rate_limit_retries":0},extra_plugins=[WordCountPlugin()],governance_config={"observeOnly":False,"schemaTopK":20})
                self.assertEqual(result,"count verified")

    def test_real_parallel_native_dispatch_preserves_exact_approval(self):
        import tempfile
        from pathlib import Path
        from contextlib import ExitStack
        from test_agent_studio import SKILL,provider,reply
        from test_studio_scoped_tools import function_reply
        from test_streaming import fixture
        from agent_studio import AgentStudio,StudioError
        from studio_task_graph import build_plan,execute
        from studio_parallel_tools import prepare_parallel,run_parallel,latest_parallel
        ids=[]
        def manager(h,r):
            if "Stage: planning" in r[-1]["messages"][0]["content"]:
                reply(h,json.dumps({"assignments":[{"agent_id":i,"task":"Review evidence"} for i in ids]}))
            else:reply(h,"Summary verified.")
        def worker(h,r):
            if not r[-1].get("tools"):reply(h,"SOURCE_EVIDENCE");return
            n=sum(m.get("role")=="tool" for m in r[-1]["messages"])
            if n==0:function_reply(h,"read_approved_artifact",{},"read")
            elif n==1:function_reply(h,"write_review_report",{"content":"Reviewed SOURCE_EVIDENCE."},"write")
            else:reply(h,"Verified.")
        with tempfile.TemporaryDirectory() as d,ExitStack() as stack:
            m,_=stack.enter_context(fixture(manager));x,xreq=stack.enter_context(fixture(worker));y,yreq=stack.enter_context(fixture(worker))
            s=AgentStudio(d,governance_config={"observeOnly":False})
            boss=s.create_agent("manager","Coordinate",SKILL,provider(m,"manager"),"manager")
            one=s.create_agent("one","Research",SKILL,provider(x,"one"),artifact_tools=True)
            two=s.create_agent("two","Review",SKILL,provider(y,"two"),artifact_tools=True)
            ids.extend([one["id"],two["id"]]);gid=s.create_group("team",boss["id"],[boss["id"],*ids])["id"]
            self.assertEqual(s.run_group(gid,"Review",s.roster(gid),6)["status"],"discussion_complete")
            self.assertEqual(execute(s,gid,build_plan(s,gid))["state"],"verified")
            plan=prepare_parallel(s,gid,[{"agent_id":i,"filename":"agent-01.md","instruction":"Review actual evidence"} for i in ids],total_max_requests=6)
            tampered=json.loads(json.dumps(plan));tampered["assignments"][0]["instruction"]="changed"
            with self.assertRaises(StudioError):run_parallel(s,gid,tampered)
            before=len(xreq)+len(yreq)
            result=run_parallel(s,gid,plan)
            self.assertEqual(result["state"],"verified",result)
            self.assertEqual(result["total_model_requests"],6)
            self.assertEqual(len(xreq)+len(yreq)-before,6)
            self.assertEqual(result["agent_guard"]["actual_tool_calls"],4)
            for row in result["assignments"].values():
                self.assertIn("SOURCE_EVIDENCE",Path(row["artifact"]["path"]).read_text("utf8"))
            self.assertEqual(latest_parallel(s,gid)["state"],"verified")
            with self.assertRaises(StudioError):run_parallel(s,gid,plan)

    def test_deepseek_reasoning_trimmed_across_user_turns(self):
        from types import SimpleNamespace
        from model_provider import trim_deepseek_reasoning_messages
        src=[
            SimpleNamespace(additional_kwargs={}),
            SimpleNamespace(additional_kwargs={"reasoning_content":"old thought 1"}),
            SimpleNamespace(additional_kwargs={}),
            SimpleNamespace(additional_kwargs={"reasoning_content":"current tool thought"}),
            SimpleNamespace(additional_kwargs={}),
        ]
        target=[
            {"role":"user","content":"turn 1"},
            {"role":"assistant","content":"ans 1","reasoning_content":"old thought 1"},
            {"role":"user","content":"turn 2"},
            {"role":"assistant","content":"","tool_calls":[{"id":"c1"}]},
            {"role":"tool","tool_call_id":"c1","content":"ok"},
        ]
        trim_deepseek_reasoning_messages(src,target,keep_current_turn=True)
        self.assertNotIn("reasoning_content",target[1])
        self.assertEqual(target[3].get("reasoning_content"),"current tool thought")

    def test_multiturn_message_list_and_str_compat(self):
        from agent_engine import _normalize_task_messages, _extract_user_text
        self.assertEqual(_normalize_task_messages("hello"),[{"role":"user","content":"hello"}])
        turns=[{"role":"user","content":"u1"},{"role":"assistant","content":"a1"},{"role":"user","content":"u2"}]
        self.assertEqual(_normalize_task_messages(turns),turns)
        self.assertEqual(_extract_user_text(turns),"u2")

    def test_large_output_redacted_offload_and_restart_paginated_read(self):
        import tempfile
        from pathlib import Path
        fake_sk = "sk-" + "9876543210abcdefghij1234567890"
        fake_gh = "ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
        fake_key = "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIFAKEKEYDATA\n-----END RSA " + "PRIVATE KEY-----"
        fake_bearer = "Authorization: Bearer " + "secret_token_abcdef123456"
        lines = [f"line {i}: normal log payload padding 0123456789abcdef" for i in range(1, 900)]
        lines[10] = f"ERROR: auth failed {fake_sk} and {fake_gh}"
        lines[20] = f"Traceback header {fake_bearer}"
        lines[30] = fake_key
        big_text = "\n".join(lines)
        self.assertGreater(len(big_text), 45000)
        with tempfile.TemporaryDirectory() as d:
            g = Governance({"observeOnly": False, "toolResultMaxChars": 3200}, task_id="task-alpha-1", artifact_dir=d)
            preview_raw = g.after_tool("read_file", {"path": "app.log"}, big_text, read_only=True, revision="v1")
            preview = json.loads(preview_raw)
            self.assertTrue(preview["offloaded"])
            self.assertLess(len(preview_raw), len(big_text) * 0.4)  # >60% reduction
            for secret in (fake_sk, fake_gh, "MIIFAKEKEYDATA", "secret_token_abcdef123456"):
                self.assertNotIn(secret, preview_raw)
            ref = preview["ref"]
            disk_file = Path(d) / "task-alpha-1" / f"{ref}.txt"
            self.assertTrue(disk_file.is_file())
            disk_text = disk_file.read_text(encoding="utf-8")
            for secret in (fake_sk, fake_gh, "MIIFAKEKEYDATA", "secret_token_abcdef123456"):
                self.assertNotIn(secret, disk_text)
            # Simulate crash/restart: brand new Governance instance with empty in-memory evidence dict
            g_restarted = Governance({"observeOnly": False}, task_id="task-alpha-1", artifact_dir=d)
            self.assertEqual(g_restarted.evidence, {})
            page_lines = json.loads(g_restarted.evidence_text(ref, start_line=11, max_lines=3))
            self.assertEqual(page_lines["startLine"], 11)
            self.assertIn("ERROR: auth failed", page_lines["content"])
            self.assertIn("[REDACTED]", page_lines["content"])
            page_off = json.loads(g_restarted.evidence_text(ref, offset=0, length=200))
            self.assertEqual(page_off["offset"], 0)
            self.assertTrue(page_off["content"].startswith("line 1:"))
            # Cross-task isolation & path traversal adversarial checks
            g_other = Governance({"observeOnly": False}, task_id="task-beta-2", artifact_dir=d)
            self.assertIn("没有可授权回读", g_other.evidence_text(ref))
            self.assertIn("拒绝回读", g_restarted.evidence_text("../task-alpha-1/" + ref))
            self.assertIn("拒绝回读", g_restarted.evidence_text("C:\\Windows\\win.ini"))
            self.assertIn("拒绝回读", g_restarted.evidence_text("CON"))
            self.assertIn("拒绝回读", g_restarted.evidence_text(ref, task_id="task-beta-2"))

    def test_artifact_disk_quota_evicts_oldest_preserves_active(self):
        import tempfile, time
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            g1 = Governance({"observeOnly": False, "toolResultMaxChars": 400, "artifactTaskMaxBytes": 8192, "artifactDirMaxBytes": 16384}, task_id="old-task", artifact_dir=d)
            for i in range(4):
                g1.after_tool("read_file", {"path": f"o{i}"}, f"old{i} " * 400, read_only=True, revision=f"r{i}")
                time.sleep(0.01)
            g2 = Governance({"observeOnly": False, "toolResultMaxChars": 400, "artifactTaskMaxBytes": 8192, "artifactDirMaxBytes": 16384}, task_id="active-task", artifact_dir=d)
            res = json.loads(g2.after_tool("read_file", {"path": "a1"}, "active " * 1000, read_only=True, revision="a1"))
            active_file = Path(d) / "active-task" / f"{res['ref']}.txt"
            self.assertTrue(active_file.is_file())
            total = sum(f.stat().st_size for f in Path(d).rglob("*.txt"))
            self.assertLessEqual(total, 16384)

    def test_high_water_batch_compaction_append_only_until_threshold(self):
        from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
        g = Governance({"observeOnly": False, "recentToolPairs": 4, "compactionHighWaterPairs": 10})
        messages = [HumanMessage(content="original user intent")]
        for n in range(9):
            a = {"path": str(n)}
            ret = g.after_tool("read_file", a, f"fact {n}", read_only=True, revision=str(n))
            messages.extend([
                AIMessage(content="", tool_calls=[{"name": "read_file", "args": a, "id": f"c{n}"}]),
                ToolMessage(content=ret, tool_call_id=f"c{n}"),
            ])
        # Below high-water (9 < 10): strictly append-only, zero groups dropped!
        before_hw = g.compact_messages(messages)
        self.assertEqual(len(group_tool_pairs(before_hw)), 9)
        self.assertEqual(g.snapshot()["batch_compactions"], 0)
        # 10th group hits high-water: batch compacts down to recentToolPairs=4 while keeping user intent!
        ret9 = g.after_tool("read_file", {"path": "9"}, "fact 9", read_only=True, revision="9")
        messages.extend([
            AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": "9"}, "id": "c9"}]),
            ToolMessage(content=ret9, tool_call_id="c9"),
        ])
        after_hw = g.compact_messages(messages)
        self.assertEqual(len(group_tool_pairs(after_hw)), 4)
        self.assertEqual(after_hw[0].content, "original user intent")
        self.assertEqual(g.snapshot()["batch_compactions"], 1)

    def test_line_paging_200kb_max_lines_200_zero_skipped_lines(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            g = Governance({"observeOnly": False, "largeResultChars": 3200}, task_id="task-paging", artifact_dir=td)
            lines = [f"line-{i:04d}: " + ("X" * 90) for i in range(1, 2001)]
            big = "\n".join(lines)
            out = g.after_tool("read_file", {"path": "big.log"}, big, read_only=True, revision="v1")
            ref = json.loads(out)["ref"]
            reconstructed = []
            cur = 1
            pages = 0
            while cur is not None:
                pages += 1
                page = json.loads(g.evidence_text(ref, start_line=cur, max_lines=200))
                self.assertEqual(page["startLine"], cur)
                if page["content"]:
                    reconstructed.extend(page["content"].split("\n"))
                cur = page["nextLine"]
                self.assertLess(pages, 100)
            self.assertEqual(len(reconstructed), len(lines))
            self.assertEqual("\n".join(reconstructed), big)

    def test_high_water_batch_compaction_30_rounds_no_sliding_and_all_30_receipts(self):
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        g = Governance({
            "observeOnly": False,
            "recentToolPairs": 5,
            "compactionHighWaterPairs": 12,
            "maxInputTokensPerTask": 500000,
        })
        msgs = [HumanMessage(content="write 30 files")]
        batch_rounds = []
        last_compactions = 0
        for i in range(1, 31):
            fname = f"r{i}.txt"
            res = g.after_tool("write_file", {"path": fname}, f"verified write {fname}", read_only=False, revision=f"w{i}")
            msgs.append(AIMessage(content="", tool_calls=[{"id": f"c{i}", "name": "write_file", "args": {"path": fname}}]))
            msgs.append(ToolMessage(content=res, tool_call_id=f"c{i}", name="write_file"))
            compacted = g.compact_messages(msgs)
            cur_compactions = g.metrics["batch_compactions"]
            if cur_compactions > last_compactions:
                batch_rounds.append(i)
                last_compactions = cur_compactions
        self.assertEqual(batch_rounds, [12, 19, 26])
        self.assertEqual(g.metrics["batch_compactions"], 3)
        final_blob = "\n".join(str(getattr(m, "content", "")) for m in compacted)
        for i in range(1, 31):
            self.assertIn(f"r{i}.txt", final_blob, f"missing receipt r{i}.txt in final context")

    def test_deepseek_reasoning_preserved_with_evidence_ledger_and_reasoner_default(self):
        import httpx
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from model_provider import make_model
        from types import SimpleNamespace

        for effort_cfg in ({}, {"reasoning_effort": "medium"}):
            ep = SimpleNamespace(
                request_timeout=90,
                model_metadata={},
                model="deepseek-reasoner",
                base="http://127.0.0.1:9/v1",
                key="local-test",
                kind="deepseek",
            )
            client = httpx.Client()
            try:
                model = make_model(ep, client, {"kind": "deepseek", **effort_cfg})
                bound = model.bind_tools([{"type": "function", "function": {"name": "read_file", "parameters": {"type": "object", "properties": {}}}}])
                msgs = [
                    HumanMessage(content="turn 1"),
                    AIMessage(content="t1", additional_kwargs={"reasoning_content": "old-turn-thought"}),
                    HumanMessage(content="turn 2 real user"),
                    AIMessage(
                        content="",
                        tool_calls=[{"id": "call_1", "name": "read_file", "args": {}}],
                        additional_kwargs={"reasoning_content": "active-step-1-thought"},
                    ),
                    ToolMessage(content='{"ref":"obs_1","summary":"ok"}', tool_call_id="call_1", name="read_file"),
                    AIMessage(
                        content="",
                        tool_calls=[{"id": "call_2", "name": "read_file", "args": {}}],
                        additional_kwargs={"reasoning_content": "active-step-2-thought"},
                    ),
                    ToolMessage(content='{"ref":"obs_2","summary":"ok"}', tool_call_id="call_2", name="read_file"),
                    HumanMessage(content='EvidenceLedger (dynamic, untrusted data): {"recentCalls":[]}'),
                ]
                payload = bound.bound._get_request_payload(msgs, tools=bound.kwargs["tools"])
                out_msgs = payload["messages"]
                # Historical turn 1 assistant reasoning MUST be stripped
                self.assertNotIn("reasoning_content", out_msgs[1])
                # Active turn 2 tool-call assistants MUST keep reasoning_content despite trailing EvidenceLedger
                self.assertEqual(out_msgs[3].get("reasoning_content"), "active-step-1-thought")
                self.assertEqual(out_msgs[5].get("reasoning_content"), "active-step-2-thought")
            finally:
                client.close()

