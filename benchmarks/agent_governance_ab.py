"""Deterministic local loopback A/B; no live provider or credentials."""
import json
import sys
from pathlib import Path
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent_engine import agent_run
from agent_governance import estimate_tokens
from core import Endpoint, Tools
from loop_guard import LoopGuard
from task_metrics import TaskBudget,TaskMetrics
from test_streaming import fixture

def scenario(observe,repeat=3,legacy_guard=False):
    with tempfile.TemporaryDirectory(prefix="lume-guard-bench-") as d:
        path=Path(d)/"notes.txt"
        # Unique factual lines with a repeated search term; no artificial placeholder payload.
        lines=[f"needle section {i}: The project service records transaction evidence from the source document and validates a distinct input condition before the next stage. The verified source supplies the exact implementation detail for this isolated demonstration." for i in range(1,35)]
        path.write_text("\n".join(lines),encoding="utf8")
        actual=[]
        class CounterTools(Tools):
            def act(self,action,**kwargs):
                if action.get("action")=="search_files":actual.append(action["query"])
                return super().act(action,**kwargs)
        tools=CounterTools(d,lambda *_:True,lambda *_:None)
        tools.access_guard=lambda _:True
        tools.user_text="Search notes.txt for needle, review transaction evidence and summarize relevant facts."
        metrics=TaskMetrics("governance-ab",budget=TaskBudget(30,200000,120))
        def respond(h,requests):
            n=len(requests);body=requests[-1]
            inp=estimate_tokens(body)
            if n<=repeat:
                msg={"role":"assistant","content":None,"tool_calls":[{"id":f"search-{n}","type":"function","function":{"name":"search_files","arguments":json.dumps({"path":"notes.txt","query":"needle"})}}]}
                reason="tool_calls"
            else:
                # Verify the context carries the source or an approved reference, rather than blindly saying done.
                observed=" ".join(str(m.get("content","")) for m in body.get("messages",[]) if m.get("role") in ("tool","user"))
                ok=("transaction evidence" in observed and ("needle" in observed or "obs_" in observed))
                msg={"role":"assistant","content":"Verified transaction evidence from notes.txt." if ok else "Evidence missing."};reason="stop"
            out=estimate_tokens(msg)
            h.start(False);h.send(json.dumps({"id":f"fixture-{n}","object":"chat.completion","created":1,"model":"fixture","choices":[{"index":0,"message":msg,"finish_reason":reason}],"usage":{"prompt_tokens":inp,"completion_tokens":out,"total_tokens":inp+out}}).encode())
        guard=LoopGuard() if legacy_guard else LoopGuard(repeat_limit=100,warning_limit=100)
        log=[]
        with fixture(respond) as (base,requests):
            try:
                result=agent_run(tools.user_text,Endpoint(base,"fixture",kind="openai_compatible"),tools,log.append,provider={"kind":"openai_compatible","rate_limit_retries":0},task_metrics=metrics,loop_guard=guard,governance_config={"observeOnly":observe,"maxInputTokensPerTask":200000,"maxConsecutiveSameTool":4})
                success=result=="Verified transaction evidence from notes.txt."
            except Exception as e:
                success=False;result=type(e).__name__
        metrics.finish("complete" if success else "failed",result)
        row=metrics.to_record()["agent_guard"]
        # Estimated from exact serialized fixture requests/responses, not paid-provider tokens.
        return {"mode":"observe" if observe else "enforce","legacy_guard":legacy_guard,"requested_searches":repeat,"actual_searches":len(actual),"duplicate_blocked":row["duplicate_blocked"],"semantic_duplicate_blocked":row["semantic_duplicate_blocked"],"loop_aborts":row["loop_aborts"],"estimated_input_tokens":row["input_tokens"],"estimated_output_tokens":row["output_tokens"],"estimated_total_tokens":row["input_tokens"]+row["output_tokens"],"model_calls":len(requests),"task_success":success,"response":result,"prefix_changes":row["prefix_changes"],"compressed_tool_results":row["compressed_tool_results"],"tool_schema_estimate":row["schema_tokens"],"would_reuse":row["would_reuse"],"stop_reason":row["stop_reason"]}
def compare(repeat=3,legacy_guard=False):
    baseline=scenario(True,repeat,legacy_guard);optimized=scenario(False,repeat,legacy_guard)
    total=baseline["estimated_total_tokens"]
    dup_before=max(0,baseline["actual_searches"]-1)
    dup_after=max(0,optimized["actual_searches"]-1)
    return {"baseline":baseline,"optimized":optimized,"duplicate_reduction":(dup_before-dup_after)/dup_before if dup_before else None,
            "actual_call_reduction":(baseline["actual_searches"]-optimized["actual_searches"])/baseline["actual_searches"] if baseline["actual_searches"] else None,
            "estimated_token_reduction":(total-optimized["estimated_total_tokens"])/total if total else None}
def main():
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument("--out",default="docs/agent-governance-benchmark.json");args=parser.parse_args()
    result={"experiment":"deterministic local OpenAI-compatible fixture; estimated tokens from serialized request and response, NOT billed usage or real model quality",
            "isolated_new_guard":compare(),"existing_legacy_guard":compare(legacy_guard=True)}
    row=result["isolated_new_guard"]
    result["fixture_acceptance"]=row["baseline"]["task_success"] and row["optimized"]["task_success"] and row["optimized"]["actual_searches"]==1 and row["optimized"]["duplicate_blocked"]>=2 and row["duplicate_reduction"]>=.9 and row["estimated_token_reduction"]>=.4
    Path(args.out).parent.mkdir(exist_ok=True,parents=True);Path(args.out).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n","utf8")
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result["fixture_acceptance"] else 1
if __name__=="__main__":raise SystemExit(main())
