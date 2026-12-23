"""Exercise a verified Codex CLI via its real stdio and a loopback-only Responses fixture.

Uses an empty profile and a synthetic credential. Never contacts a subscription.
Run explicitly, not as part of a normal launch.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import codex_runtime as runtime
import codex_transport as transport
from chatgpt_plan import PlanSession, SCOPES
from core import Tools
from permission_policy import STRICT, PermissionPolicy
from rate_limit import AgentCancelled
from task_metrics import TaskMetrics, TaskBudget, BudgetExceeded


@contextmanager
def loopback(kind):
    seen=[]
    started=threading.Event()
    release=threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            self.send_error(404)
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path!="/v1/responses" or self.headers.get("Authorization")!="Bearer offline-only-fixture":
                self.send_error(403)
                return
            seen.append(body)
            started.set()
            if kind=="cancel":
                release.wait(7)
                return
            if kind=="limit":
                self.send_error(429)
                return
            if kind=="drop":
                return
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.end_headers()
            n=len(seen)
            def emit(event,**params):
                payload=json.dumps({"type":event,**params})
                self.wfile.write(("event: "+event+"\ndata: "+payload+"\n\n").encode())
                self.wfile.flush()
            emit("response.created",response=dict(id=f"r{n}",status="in_progress",output=[]))
            if n==1 and kind in {"tool","budget","denied","outside","token_limit"}:
                action,args="read_file",{"path":"notes.txt"}
                if kind=="outside":
                    args={"path":"../outside.txt"}
                if kind=="denied":
                    action,args="write_file",{"path":"changed.txt","content":"should never be written"}
                item=dict(type="function_call",name=action,arguments=json.dumps(args),call_id=f"call_{n}",id=f"fc_{n}")
                emit("response.output_item.added",item=item)
            else:
                text="Result confirmed." if kind!="empty" else ""
                item=dict(type="message",id=f"m{n}",role="assistant",content=[dict(type="output_text",text=text)],phase="final_answer")
                emit("response.output_item.added",item=dict(item,content=[]))
                if text:
                    emit("response.output_text.delta",item_id=item["id"],delta="Result ")
                    emit("response.output_text.delta",item_id=item["id"],delta="confirmed.")
            emit("response.output_item.done",item=item)
            usage=dict(input_tokens=80,output_tokens=20,total_tokens=100,
                       input_tokens_details={"cached_tokens":4},output_tokens_details={"reasoning_tokens":7})
            emit("response.completed",response=dict(id=f"r{n}",status="completed",output=[item],usage=usage))
    http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    host=f"http://127.0.0.1:{http.server_port}/v1"
    reader=threading.Thread(target=http.serve_forever,daemon=True)
    reader.start()
    original=transport.arguments
    def local_args(binary):
        a=original(binary)
        assert any("https://api.openai.com/v1" in v for v in a)
        a=[v.replace("https://api.openai.com/v1",host) for v in a]
        assert not any("https://" in v for v in a)
        return a
    try:
        with patch.object(transport,"arguments",local_args):
            yield seen,started
    finally:
        release.set()
        http.shutdown()
        http.server_close()
        reader.join(1)


def fixture(model,kind,root,access):
    session=PlanSession("local","synthetic","","offline-only-fixture","","",tuple(SCOPES.split()),time.time()+900)
    workspace=root/"workspace"
    workspace.mkdir()
    (workspace/"notes.txt").write_text("ryo-evidence-7624",encoding="utf8")
    (root/"outside.txt").write_text("never-share-527",encoding="utf8")
    approvals=[]
    chunks=[]
    actions=[]
    budget=TaskBudget(max_model_requests=1 if kind=="budget" else 6,
                      max_total_tokens=100 if kind=="token_limit" else 8000,max_seconds=28)
    metrics=TaskMetrics("t-offline",budget=budget)
    stop=threading.Event()
    def stopped():
        return stop.is_set() or budget.should_stop()
    def ask(*args):
        approvals.append(args[0])
        return False
    t=Tools(workspace,ask,lambda *_:None,stopped,permission=PermissionPolicy(STRICT))
    t.chat_only=kind in {"chat","fast","empty","cancel","limit","drop"}
    t.access_guard=lambda _:True
    t.remote_guard=lambda _:True
    t.user_text="Read notes.txt"
    t.start_request=lambda:None
    t.stream_sink=chunks.append
    state="complete"
    started_at=time.monotonic()
    message=""
    with loopback(kind) as (requests,started):
        if kind=="cancel":
            def cancel():
                if started.wait(10):
                    stop.set()
            threading.Thread(target=cancel,daemon=True).start()
        try:
            message=runtime.execute(session,access,"Offline acceptance", "high",kind=="fast", t,
                lambda *_:None,stopped,metrics=metrics,model=model,timeout=8,max_steps=2,
                response_style="Answer concisely.",audit=lambda a,n:actions.append((a,n)))
        except AgentCancelled:
            state="budget" if budget.exceeded else "cancelled"
        except BudgetExceeded:
            state="budget"
        except transport.RuntimeUnavailable as exc:
            state="failed"
            print(kind,str(exc),flush=True)
            if kind=="limit":assert "Usage limit" in str(exc)
            if kind=="empty":assert "No complete" in str(exc)
            if kind not in ("limit","drop","empty"):
                raise
        elapsed=round(1000*(time.monotonic()-started_at))
        expected={"denied":"cancelled","cancel":"cancelled","budget":"budget","token_limit":"budget",
                  "limit":"failed","empty":"failed","drop":"failed"}.get(kind,"complete")
        assert state==expected,(state,expected,kind)
        assert not (workspace/"changed.txt").exists()
        assert len(approvals)==int(kind=="denied")
        assert len(requests)==(2 if kind in {"tool","outside"} else 1),(kind,len(requests))
        for req in requests:
            assert req.get("store") is False and req.get("stream") is True and req.get("model")==model
            assert req.get("reasoning",{}).get("effort")=="high"
            assert (req.get("service_tier")=="priority")== (kind=="fast")
            assert "never-share-527" not in json.dumps(req)
            assert not req.get("tools") and "tool_search" not in json.dumps(req)
        first=requests[0]
        assert any(row.get("type")=="additional_tools" for row in first["input"])!=t.chat_only
        if kind=="tool":
            assert "ryo-evidence-7624" in json.dumps(requests[1])
        if state=="complete":
            assert message=="Result confirmed." and "".join(chunks)==message
            assert metrics.total_tokens==100*len(requests)
            assert metrics.input_tokens==80*len(requests) and metrics.cache_read_tokens==4*len(requests)
            assert metrics.api_calls==len(requests)
        return dict(status="PASS",scenario=kind,outcome=state,loopback_requests=len(requests),
                    simulated_tokens=metrics.total_tokens,approvals=len(approvals),
                    elapsed_ms=elapsed,streamed_fragments=len(chunks),handled_tools=actions[-1][1])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--cases",nargs="+",default=["chat","tool","denied","outside","budget","token_limit","cancel","limit","drop","empty","fast"])
    args=parser.parse_args()
    report=dict(provider="loopback only",live_subscription="NOT_RUN",checks=[])
    with loopback("catalog") as (requests,_):
        with transport.server(lambda:False) as rpc:
            models=rpc.request("model/list",dict(limit=100))["data"]
            model=next(r["model"] for r in models if not r["hidden"] and "high" in
                       [s["reasoningEffort"] for s in r["supportedReasoningEfforts"]])
            report.update(runtime=rpc.version,digest=rpc.digest,model=model)
        access=runtime.probe(("fixture",),model,{"plan_priority":True},lambda:False)
        assert not requests
        report["catalog"]=access.capabilities
    for kind in args.cases:
        with tempfile.TemporaryDirectory() as d:
            result=fixture(model,kind,Path(d).resolve(),access)
            print(kind,result["status"],result["loopback_requests"],flush=True)
            report["checks"].append(result)
    args.out.parent.mkdir(exist_ok=True,parents=True)
    args.out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
