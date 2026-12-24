"""Paired fresh-process cold/warm tool execution using an actual loopback peer.

Measure user-visible first request latency and total task latency, separately
from optional background preparation. Never uses a paid API or account.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

def trial(warm):
    from desktop_shell import Bridge
    from credential_store import InMemoryCredentialStore
    from test_streaming import fixture
    from benchmarks.tool_runtime_import import rss_bytes
    from permission_policy import STRICT
    timers=[]
    errors=[]
    model="deepseek-flash"
    marker="ALPHA_32"
    def handler(h,requests):
        try:
            timers.append(time.perf_counter())
            body=requests[-1]
            calls=[m for m in body["messages"] if m["role"]=="tool"]
            h.start()
            if len(calls)<2:
                action=("write_file",{"path":"result.txt","content":marker}) if not calls else ("read_file",{"path":"result.txt"})
                assert action[0] in {d["function"]["name"] for d in body["tools"]}
                h.emit(dict(role="assistant",tool_calls=[dict(index=0,id="c"+str(len(calls)),type="function",function=dict(name=action[0],arguments=json.dumps(action[1])))]),finish="tool_calls")
            else:
                assert marker in calls[-1]["content"]
                h.emit(dict(role="assistant",content="Verified "+marker),finish="stop")
            h.send(b"data: [DONE]\n\n")
        except Exception as exc:errors.append(type(exc).__name__)
    with fixture(handler) as (base,requests),tempfile.TemporaryDirectory(prefix="lume-warm-pair-") as name:
        root=Path(name).resolve();ws=root/"workspace";ws.mkdir()
        bridge=Bridge(root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        bridge.add_workspace(str(ws))
        meta=dict(supported_parameters=["reasoning_effort","stream"],effort=dict(supported_levels=["low","high"],default_level="high"))
        saved=bridge.save_provider(dict(id="local",name="Offline",kind="deepseek",credential_mode="none",models=[model],selected_model=model,base_url=base,reasoning_effort="high",model_metadata={model:meta}))
        assert "error" not in saved
        bridge._config["providers"][0].update(models=[model],model_metadata={model:meta})
        pre_import_rss=rss_bytes()
        warmup_ms=0
        if warm:
            assert bridge.save_preferences({"general":{"warm_tool_runtime":True}})["ok"]
            bridge.prepare_tool_runtime()
            bridge._warm_runtime.thread.join(120)
            info=bridge.warm_runtime_info()
            assert info["state"]=="ready",info
            warmup_ms=info["elapsed_ms"]
        before_rss=rss_bytes()
        assert not requests
        opts=dict(workspace=str(ws),mode=STRICT,provider_id="local",use_mcp=False,effort="high")
        t0=time.perf_counter()
        r=bridge.start_task("在工作区的 result.txt 写入 ALPHA_32，然后回读核验",opts,"warm-pair")
        assert r.get("ok"),r
        events=[];done=False
        while not done and time.perf_counter()-t0<90:
            for ev in bridge.poll():
                events.append(ev)
                if ev["kind"]=="approval":bridge.answer(ev["id"],True)
                if ev["kind"]=="done":done=True
            if not done:time.sleep(.005)
        total=round((time.perf_counter()-t0)*1000,2)
        assert done and events[-1].get("state")=="complete" and not errors
        assert (ws/"result.txt").read_bytes()==marker.encode() and len(requests)==3
        assert any(e["kind"]=="reply" and "Verified ALPHA_32" in e["value"] for e in events)
        return dict(warm=warm,warmup_ms=warmup_ms,first_request_ms=round((timers[0]-t0)*1000,2),
                    total_ms=total,request_count=len(requests),approval_count=sum(e["kind"]=="approval" for e in events),
                    verified_file=True,pre_import_rss=pre_import_rss,before_task_rss=before_rss)
def main():
    p=argparse.ArgumentParser();p.add_argument("--child",choices=("cold","warm"));p.add_argument("--out",type=Path);p.add_argument("--pairs",type=int,default=3)
    args=p.parse_args()
    if args.child:print(json.dumps(trial(args.child=="warm")));return
    rows=[]
    env=dict(os.environ,LANGSMITH_TRACING="false",LANGCHAIN_TRACING_V2="false")
    for n in range(max(1,min(5,args.pairs))):
        for case in (("cold","warm") if n%2==0 else ("warm","cold")):
            r=subprocess.run([sys.executable,"-B",__file__,"--child",case],capture_output=True,text=True,timeout=180,env=env,check=True)
            v=json.loads(r.stdout.strip().splitlines()[-1]);v["pair"]=n+1;rows.append(v)
    report={"status":"PASS","mode":"loopback actual tool write/read; fresh processes, no paid calls","rows":rows}
    if args.out:args.out.write_text(json.dumps(report,indent=2),"utf8")
    print(json.dumps(report))
if __name__=="__main__":main()
