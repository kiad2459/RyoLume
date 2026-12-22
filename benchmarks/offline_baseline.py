"""Reproducible offline baseline for Plume's metering, budget and loop guards.

These loopback fixtures use synthetic, provider-shaped usage payloads. They
measure Plume's own accounting/guard behaviour, NOT model quality or real cache
performance. No external network or paid model is used.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent_engine import agent_run
from core import Endpoint, Tools
from loop_guard import LoopGuard
from task_metrics import BudgetExceeded, TaskBudget, TaskMetrics

class FixtureServer:
    def __init__(self):
        self.counts={};outer=self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size=int(self.headers.get("Content-Length","0"));raw=self.rfile.read(size) if size else b"{}"
                try:body=json.loads(raw)
                except Exception:body={}
                outer.counts[self.path]=outer.counts.get(self.path,0)+1;n=outer.counts[self.path]
                status,payload,headers=outer.respond(self.path,n,body)
                data=json.dumps(payload,ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type","application/json")
                for k,v in headers.items():self.send_header(k,v)
                self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
            def log_message(self,*args):pass
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler);self.server.daemon_threads=True
        self.url="http://127.0.0.1:"+str(self.server.server_port)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def respond(self,path,n,body):
        if path.startswith("/retry/"):
            if n==1:return 429,{"error":{"message":"rate limit fixture"}},{"Retry-After":"0.01"}
            return 200,completion("baseline retry completed",{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120,"prompt_cache_hit_tokens":64,"prompt_cache_miss_tokens":36}),{}
        if path.startswith("/budget/"):
            args=json.dumps({"path":"budget_blocked.txt","content":"must not exist"})
            return 200,completion("",{"prompt_tokens":80,"completion_tokens":20,"total_tokens":100},finish="tool_calls",tool_calls=[{"id":"b1","type":"function","function":{"name":"write_file","arguments":args}}]),{}
        if path.startswith("/loop/"):
            if n<=2:
                return 200,completion("",{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15},finish="tool_calls",tool_calls=[{"id":"l"+str(n),"type":"function","function":{"name":"read_file","arguments":"{\"path\":\"note.txt\"}"}}]),{}
            return 200,completion("baseline duplicate read skipped and finished",{"prompt_tokens":15,"completion_tokens":5,"total_tokens":20}),{}
        return 404,{"error":"unknown fixture"}, {}
    def close(self):self.server.shutdown();self.server.server_close()

def completion(content,usage,finish="stop",tool_calls=None):
    message={"role":"assistant","content":content}
    if tool_calls:message["content"]=None;message["tool_calls"]=tool_calls
    return {"id":"baseline","object":"chat.completion","created":1,"model":"mock-model","choices":[{"index":0,"message":message,"finish_reason":finish}],"usage":usage}

def provider_for(base,retries=0,base_delay=0.01,max_wait=1):
    return {"kind":"openai_compatible","request_timeout":20,"rate_limit_retries":retries,"rate_limit_max_wait":max_wait,"rate_limit_base_delay":base_delay,"max_output_tokens":4096,"reasoning_effort":"medium","model_metadata":{}}

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",default="docs/evidence/v0.2-alpha/efficiency-protocol-baseline.json");args=parser.parse_args()
    server=FixtureServer();scenarios=[];start=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="plume-baseline-") as tmp:
        root=Path(tmp)
        # Scenario 1: 429 -> Retry-After wait -> one retry; actual usage collected.
        metrics=TaskMetrics("baseline-retry","baseline",str(root),"fixture","mock-model","openai_compatible",budget=TaskBudget(5,10000,60))
        logs=[];tools=Tools(root,lambda *a:True,logs.append)
        result=agent_run("retry fixture",Endpoint(server.url+"/retry/v1","mock-model"),tools,logs.append,provider=provider_for(server.url,retries=2,base_delay=.01,max_wait=1),task_metrics=metrics)
        metrics.finish("complete",result);record=metrics.to_record()
        checks={"api_calls":record["api_calls"]==2,"retries":record["retries"]==1,"usage_known":record["usage_known"] is True,"tokens":record["total_tokens"]==120,"cache_read":record["cache_read_tokens"]==64,"cache_miss":record["cache_miss_tokens"]==36,"cost_unknown":record["estimated_cost"] is None}
        scenarios.append({"name":"429_retry_usage_accounting","status":"PASS" if all(checks.values()) else "FAIL","checks":checks,"observed":{k:record[k] for k in ["api_calls","retries","rate_limited_responses","input_tokens","output_tokens","total_tokens","cache_read_tokens","cache_miss_tokens","cache_stats_known","api_duration_ms","duration_ms","estimated_cost"]}})
        # Scenario 2: token budget blocks the tool call and the second API request.
        metrics=TaskMetrics("baseline-budget","baseline",str(root),"fixture","mock-model","openai_compatible",budget=TaskBudget(5,50,60))
        approvals=[];logs=[];tools=Tools(root,lambda *a:approvals.append(1) or True,logs.append);error=None
        try:agent_run("budget fixture",Endpoint(server.url+"/budget/v1","mock-model"),tools,logs.append,provider=provider_for(server.url),task_metrics=metrics)
        except BudgetExceeded as exc:error=str(exc)
        metrics.finish("budget_exceeded",error or "no error");record=metrics.to_record()
        checks={"budget_hit":error is not None,"one_api_call":record["api_calls"]==1,"no_approval":len(approvals)==0,"no_file":not (root/"budget_blocked.txt").exists(),"tokens_measured":record["total_tokens"]==100,"budget_flag":record["budget"]["exceeded"] is True}
        scenarios.append({"name":"token_budget_stops_tool_and_next_request","status":"PASS" if all(checks.values()) else "FAIL","checks":checks,"observed":{"error":error,"api_calls":record["api_calls"],"total_tokens":record["total_tokens"],"tool_approvals":len(approvals),"write_happened":(root/"budget_blocked.txt").exists(),"budget":record["budget"]}})
        # Scenario 3: duplicate read is skipped with a strategy nudge, no extra tool execution.
        (root/"note.txt").write_text("baseline note\n",encoding="utf-8",newline="\n")
        guard=LoopGuard();metrics=TaskMetrics("baseline-loop","baseline",str(root),"fixture","mock-model","openai_compatible",budget=TaskBudget(5,10000,60));logs=[]
        tools=Tools(root,lambda *a:True,logs.append);result=agent_run("loop fixture",Endpoint(server.url+"/loop/v1","mock-model"),tools,logs.append,provider=provider_for(server.url),task_metrics=metrics,loop_guard=guard)
        metrics.finish("complete",result);record=metrics.to_record();executed=sum(1 for line in logs if line.startswith("工具 "))
        checks={"duplicate_skipped":guard.duplicates_skipped==1,"tool_executed_once":executed==1,"finished_after_nudge":result.startswith("baseline duplicate read"),"api_calls_observed":record["api_calls"]==3}
        scenarios.append({"name":"duplicate_read_guard","status":"PASS" if all(checks.values()) else "FAIL","checks":checks,"observed":{"duplicates_skipped":guard.duplicates_skipped,"loop_warnings":guard.warnings,"executed_tools":executed,"api_calls":record["api_calls"],"total_tokens":record["total_tokens"],"result":result}})
    server.close()
    report={"kind":"deterministic-offline-protocol-fixture","status":"PASS" if all(s["status"]=="PASS" for s in scenarios) else "FAIL",
            "model_quality_measured":False,"provider_cache_behavior_measured":False,
            "note":"Local loopback HTTP fixtures with synthetic provider-shaped usage payloads. Measures Plume accounting, budget enforcement and loop-guard behaviour, not model quality or real cache performance.",
            "repeat_command":"python benchmarks/offline_baseline.py --out docs/evidence/v0.2-alpha/efficiency-protocol-baseline.json",
            "elapsed_ms":round((time.perf_counter()-start)*1000,1),"scenarios":scenarios}
    Path(args.out).parent.mkdir(parents=True,exist_ok=True);Path(args.out).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report["status"]=="PASS" else 1
if __name__=="__main__":raise SystemExit(main())
