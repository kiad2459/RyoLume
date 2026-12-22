import json, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import httpx
from agent_engine import agent_run
from core import Endpoint, ScopedFileCache, Tools
from loop_guard import LoopGuard, LoopDetected
from rate_limit import RetryTransport
from task_metrics import (BudgetExceeded, TaskBudget, TaskMetrics, TaskMetricsStore,
                          parse_provider_usage)
from tool_plugins import ToolRegistry

class _Http:
    def __init__(self,responder):self.responder=responder;self.requests=[];outer=self
    def __enter__(self):
        outer=self
        class H(BaseHTTPRequestHandler):
            def do_GET(self):outer._handle(self,"GET")
            def do_POST(self):outer._handle(self,"POST")
            def log_message(self,*a):pass
        self.server=HTTPServer(("127.0.0.1",0),H);self.url="http://127.0.0.1:"+str(self.server.server_port)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();return self
    def __exit__(self,*a):self.server.shutdown();self.server.server_close()
    def _handle(self,handler,method):
        n=int(handler.headers.get("Content-Length","0"));body=json.loads(handler.rfile.read(n)) if n else None
        self.requests.append({"method":method,"path":handler.path,"body":body})
        status,payload=self.responder(method,handler.path,body,len(self.requests))
        raw=json.dumps(payload).encode();handler.send_response(status);handler.send_header("Content-Type","application/json")
        handler.send_header("Content-Length",str(len(raw)));handler.end_headers();handler.wfile.write(raw)

def completion(content="done",usage=None,finish="stop",tool_calls=None):
    msg={"role":"assistant","content":content}
    if tool_calls:msg["content"]=None;msg["tool_calls"]=tool_calls
    return {"id":"c","object":"chat.completion","created":1,"model":"fake","choices":[{"index":0,"message":msg,"finish_reason":finish}],
            "usage":usage if usage is not None else {"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}

class TaskMetricsTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
    def test_usage_parser_preserves_unknown_cache_fields(self):
        ds=parse_provider_usage({"prompt_tokens":100,"completion_tokens":20,"total_tokens":120,"prompt_cache_hit_tokens":64,"prompt_cache_miss_tokens":36})
        self.assertEqual((ds["cache_read_tokens"],ds["cache_miss_tokens"],ds["cache_known"]),(64,36,True))
        oa=parse_provider_usage({"prompt_tokens":100,"completion_tokens":20,"total_tokens":120,"prompt_tokens_details":{"cached_tokens":50}})
        self.assertEqual((oa["cache_read_tokens"],oa["cache_miss_tokens"]),(50,50))
        plain=parse_provider_usage({"prompt_tokens":10,"completion_tokens":2,"total_tokens":12})
        self.assertFalse(plain["cache_known"]);self.assertIsNone(plain["cache_read_tokens"])
        self.assertEqual(parse_provider_usage({"prompt_tokens":0,"completion_tokens":0,"total_tokens":0})["total_tokens"],0)
        self.assertIsNone(parse_provider_usage({}))
    def test_budget_limits_are_hard_and_classified(self):
        now=[0.0];b=TaskBudget(max_model_requests=2,max_total_tokens=100,max_seconds=10,clock=lambda:now[0])
        b.before_attempt();b.before_attempt()
        with self.assertRaises(BudgetExceeded) as ctx:b.before_attempt()
        self.assertEqual(ctx.exception.code,"request_budget")
        b2=TaskBudget(max_model_requests=9,max_total_tokens=50,max_seconds=10,clock=lambda:now[0]);b2.add_tokens(50);self.assertTrue(b2.exceeded);self.assertEqual(b2.exceeded_code,"token_budget")
        with self.assertRaises(BudgetExceeded):b2.before_attempt()
        now[0]=0;b3=TaskBudget(max_model_requests=9,max_total_tokens=500,max_seconds=10,clock=lambda:now[0]);now[0]=11;self.assertTrue(b3.should_stop());self.assertEqual(b3.exceeded_code,"time_budget")
    def test_task_metrics_store_roundtrip(self):
        m=TaskMetrics("task-abc","conv-1",str(self.root),"p","m","custom",budget=TaskBudget(2,500,30))
        m.finish("complete","done");store=TaskMetricsStore(self.root/"tasks");store.save(m.to_record())
        rows=store.list(10,conversation_id="conv-1");self.assertEqual(len(rows),1);self.assertEqual(rows[0]["estimated_cost"],None)
        self.assertEqual(store.list(10,conversation_id="other"),[]);self.assertEqual(rows[0]["state"],"complete")
    def test_429_metrics_count_real_attempts_tokens_and_cache(self):
        def responder(method,path,body,n):
            if n==1:return 429,{"error":{"message":"rate limit"}}
            return 200,completion("done",{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120,"prompt_cache_hit_tokens":64,"prompt_cache_miss_tokens":36})
        with _Http(responder) as srv:
            endpoint=Endpoint(srv.url+"/v1","m");provider={"kind":"openai_compatible","request_timeout":30,"rate_limit_retries":2,"rate_limit_max_wait":1,"rate_limit_base_delay":0.01,"model_metadata":{}}
            metrics=TaskMetrics("task-429","c",str(self.root),"p","m","openai_compatible",budget=TaskBudget(5,1000,30))
            logs=[];tools=Tools(self.root,lambda *a:True,logs.append)
            result=agent_run("hi",endpoint,tools,logs.append,provider=provider,task_metrics=metrics)
            metrics.finish("complete",result)
            rec=metrics.to_record();self.assertEqual(result,"done");self.assertEqual(len(srv.requests),2)
            self.assertEqual(rec["api_calls"],2);self.assertEqual(rec["retries"],1);self.assertEqual(rec["rate_limited_responses"],1)
            self.assertEqual(rec["successful_responses"],1);self.assertEqual(rec["errors"],0)
            self.assertEqual((rec["input_tokens"],rec["output_tokens"],rec["total_tokens"]),(100,20,120))
            self.assertEqual((rec["cache_read_tokens"],rec["cache_miss_tokens"],rec["cache_stats_known"]),(64,36,True))
            self.assertGreater(rec["api_duration_ms"],0);self.assertTrue(rec["usage_known"])
    def test_token_budget_blocks_tool_then_stops_before_second_api_call(self):
        tool_call={"id":"call1","type":"function","function":{"name":"write_file","arguments":json.dumps({"path":"blocked.txt","content":"must not exist"})}}
        def responder(method,path,body,n):
            return 200,completion("",{"prompt_tokens":80,"completion_tokens":20,"total_tokens":100},finish="tool_calls",tool_calls=[tool_call])
        with _Http(responder) as srv:
            endpoint=Endpoint(srv.url+"/v1","m");provider={"kind":"openai_compatible","request_timeout":30,"rate_limit_retries":0,"model_metadata":{}}
            metrics=TaskMetrics("task-budget","c",str(self.root),"p","m","openai_compatible",budget=TaskBudget(5,50,30))
            approvals=[];logs=[];tools=Tools(self.root,lambda *a:approvals.append(a) or True,logs.append)
            with self.assertRaises(BudgetExceeded) as ctx:
                agent_run("do not exceed",endpoint,tools,logs.append,provider=provider,task_metrics=metrics)
            metrics.finish("budget_exceeded","paused")
            self.assertEqual(ctx.exception.code,"token_budget");self.assertEqual(len(srv.requests),1)
            self.assertEqual(approvals,[]);self.assertFalse((self.root/"blocked.txt").exists())
            self.assertEqual(metrics.total_tokens,100);self.assertEqual(metrics.api_calls,1)
            self.assertTrue(metrics.budget.exceeded)
    def test_stable_prefix_tools_and_system_between_requests(self):
        def responder(method,path,body,n):
            if n==1:
                call={"id":"c1","type":"function","function":{"name":"list_files","arguments":"{\"path\":\".\"}"}}
                return 200,completion("",finish="tool_calls",tool_calls=[call])
            return 200,completion("listed")
        (self.root/"a.txt").write_text("x")
        with _Http(responder) as srv:
            endpoint=Endpoint(srv.url+"/v1","m");provider={"kind":"openai_compatible","request_timeout":30,"rate_limit_retries":0,"model_metadata":{}}
            metrics=TaskMetrics("task-prefix","c",str(self.root),"p","m","openai_compatible",budget=TaskBudget(5,1000,30))
            tools=Tools(self.root,lambda *a:True,lambda x:None)
            self.assertEqual(agent_run("list",endpoint,tools,lambda x:None,provider=provider,task_metrics=metrics),"listed")
            self.assertEqual(len(srv.requests),2);a=srv.requests[0]["body"];b=srv.requests[1]["body"]
            self.assertEqual(a["tools"],b["tools"])
            self.assertEqual(next(m for m in a["messages"] if m["role"]=="system"),next(m for m in b["messages"] if m["role"]=="system"))
            self.assertEqual([m["role"] for m in a["messages"]],[ "system","user"])

class GuardAndCacheTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
    def test_duplicate_tool_call_skipped_then_paused(self):
        class Counter:
            def __init__(self):self.calls=0
            def act(self,action):self.calls+=1;return "content"
        ex=Counter();logs=[];reg=ToolRegistry(ex,logs.append,lambda:False,limit=10)
        self.assertEqual(reg.execute({"action":"read_file","path":"a.txt"}),"content")
        second=reg.execute({"action":"read_file","path":"a.txt"});self.assertIn("检测到重复工具调用",second);self.assertEqual(ex.calls,1)
        third=reg.execute({"action":"read_file","path":"a.txt"});self.assertIn("任务已暂停",third);self.assertTrue(reg.loop_guard.halted);self.assertEqual(ex.calls,1)
    def test_identical_errors_trigger_warning_then_pause(self):
        class Err:
            def __init__(self):self.calls=0
            def act(self,action):self.calls+=1;return "操作失败：same boom"
        ex=Err();reg=ToolRegistry(ex,lambda x:None,lambda:False,limit=10)
        r1=reg.execute({"action":"read_file","path":"a.txt"});self.assertIn("same boom",r1)
        r2=reg.execute({"action":"read_file","path":"b.txt"});self.assertIn("相同错误",r2);self.assertFalse(reg.loop_guard.halted)
        r3=reg.execute({"action":"read_file","path":"c.txt"});self.assertIn("任务已暂停",r3);self.assertTrue(reg.loop_guard.halted);self.assertEqual(ex.calls,3)
    def test_file_fingerprint_cache_range_and_invalidation(self):
        f=self.root/"a.txt";f.write_text("one\ntwo\nthree\nfour\n",encoding="utf-8",newline="\n");cache=ScopedFileCache();t=Tools(self.root,lambda *a:True,lambda x:None,read_cache=cache)
        self.assertEqual(t.act({"action":"read_file","path":"a.txt"}),"one\ntwo\nthree\nfour\n")
        hit=t.act({"action":"read_file","path":"a.txt"});self.assertIn("缓存提示",hit);self.assertNotIn("one\ntwo",hit)
        self.assertEqual(cache.hits,1);self.assertEqual(cache.misses,1)
        f.write_text("one\nTWO\nthree\nfour\n",encoding="utf-8",newline="\n")
        self.assertIn("TWO",t.act({"action":"read_file","path":"a.txt"}))
        ranged=t.act({"action":"read_file","path":"a.txt","start_line":2,"end_line":3});self.assertIn("第 2-3 行",ranged);self.assertIn("TWO\nthree",ranged);self.assertNotIn("one\n",ranged.split("]\n",1)[1])
        hit2=t.act({"action":"read_file","path":"a.txt","start_line":2,"end_line":3});self.assertIn("缓存提示",hit2)
        # A different cache / scope cannot reuse content.
        t2=Tools(self.root,lambda *a:True,lambda x:None,read_cache=ScopedFileCache());self.assertEqual(t2.act({"action":"read_file","path":"a.txt","start_line":2,"end_line":2}),"[a.txt 第 2-2 行 / 共 4 行 · sha256 "+__import__("hashlib").sha256(f.read_bytes()).hexdigest()[:12]+"]\nTWO\n")
        t.act({"action":"write_file","path":"a.txt","content":"new\\n"});self.assertEqual(t.act({"action":"read_file","path":"a.txt"}),"new\\n")
    def test_read_without_range_stays_compatible(self):
        f=self.root/"small.py";f.write_text("print(1)",encoding="utf-8");t=Tools(self.root,lambda *a:True,lambda x:None)
        self.assertEqual(t.act({"action":"read_file","path":"small.py"}),"print(1)")

if __name__=="__main__":unittest.main(verbosity=2)
