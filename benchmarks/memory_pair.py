"""Offline paired mechanism benchmark. Never contacts a real provider."""
import argparse, json, hashlib, sys, tempfile, time, subprocess
from pathlib import Path

cli=argparse.ArgumentParser()
cli.add_argument("--root",required=True)
cli.add_argument("--out",required=True)
args=cli.parse_args()
root=Path(args.root).resolve()
sys.path.insert(0,str(root))
from desktop_shell import Bridge, _norm_path
from credential_store import InMemoryCredentialStore
from test_desktop_v02 import HttpFixture, chat_payload,json_http

scenarios=["understand","implement","repair","continue","preference","refuse","cancel"]
source="def add(x,y):\n    return x-y\n"
fix=source.replace("x-y","x+y")
goal="目标：保留 ORCHID-71 接口。\n约束：禁止远程上传。"
pref="格式偏好：缩进使用两个空格。"
cases={"understand":("read_file",dict(path="calc.py")),
       "implement":("write_file",dict(path="double.py",content="def double(x): return 2*x\n")),
       "repair":("write_file",dict(path="calc.py",content=fix)),
       "refuse":("write_file",dict(path="deny.txt",content="forbidden")),
       "cancel":("write_file",dict(path="halt.txt",content="cancel"))}
def responder(method,path,body,n):
    out=chat_payload("fixture")
    out.pop("usage",None)
    if scenario in cases and body["messages"][-1]["role"]=="user" and not recovering:
        name,params=cases[scenario]
        out["choices"][0].update(finish_reason="tool_calls",message={"role":"assistant","content":None,
            "tool_calls":[dict(id="call1",type="function",function=dict(name=name,arguments=json.dumps(params)))]})
    return json_http(out)

samples=[]
server=HttpFixture(responder)
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()
def task(text):
    result=b.start_task(text,opts,cid)
    assert result.get("ok"),result
    end=time.monotonic()+70
    decisions=[]
    while time.monotonic()<end:
        for ev in b.poll():
            if ev["kind"]=="approval":
                decisions.append(ev["title"])
                if scenario=="cancel" and ev["title"]=="文件修改":b.stop()
                else:b.answer(ev["id"],scenario!="refuse" or ev["title"]!="文件修改")
            if ev["kind"]=="done":return ev["state"],decisions
        time.sleep(.005)
    raise TimeoutError(text)

try:
 for scenario in scenarios:
    for pair in range(3):
        with tempfile.TemporaryDirectory() as tmp:
            w=Path(tmp).resolve()/"project";w.mkdir()
            b=Bridge(Path(tmp)/"profile",credential_backend=InMemoryCredentialStore())
            p=dict(id="fixture",name="Fixture",kind="custom",base_url=server.url,selected_model="fixed-v1",
                   reasoning_effort="medium",credential_mode="none")
            assert b.save_provider(p)["ok"]
            opts=dict(provider_id="fixture",workspace=str(w),mode="严格确认")
            cid=b.create_conversation(str(w))["conversation"]["id"]
            history=[]
            if scenario=="continue":
                history=[dict(kind="user",value=goal)]+[dict(kind="agent",value="ordinary placeholder "*40) for _ in range(22)]+[dict(kind="user",value="最新指示：保留 CLI")]
            if scenario=="preference" and hasattr(b,"memory_manage"):
                data=dict(opts,cid=cid,kind="project",body=pref,tags="格式偏好",source="fixture")
                assert b.memory_manage("settings",dict(data,enabled=True))["ok"]
                assert b.memory_manage("save",data)["ok"]
            for phase in ("cold","warm"):
                recovering=False
                for f in w.iterdir():f.unlink()
                (w/"calc.py").write_text(source)
                conv=b._history.load(cid)
                conv.update(messages=history.copy(),context_from_index=0,context_scope={
                    "workspace":_norm_path(str(w)),"provider_id":"fixture","mode":"严格确认","model":"fixed-v1","base_url":server.url})
                b._history.save(conv)
                b._consent.clear()
                assert b._history.load(cid)["context_scope"]["workspace"]==_norm_path(str(w.resolve()))

                start=time.perf_counter()
                index=len(server.requests)
                state,approvals=task({"preference":"请应用格式偏好","continue":"继续接口工作"}.get(scenario,scenario))
                if scenario=="cancel":
                    recovering=True
                    resumed,_=task("resume")
                elapsed=(time.perf_counter()-start)*1000
                bodies=[m["body"] for m in server.requests[index:]]
                messages=json.dumps([m["messages"] for m in bodies],ensure_ascii=False)
                ok=state=="complete"
                if scenario=="understand":ok &= "return x-y" in messages and "tool_call_id" in messages
                if scenario in ("implement","repair"):
                    ns={}
                    file=w/("double.py" if scenario=="implement" else "calc.py")
                    expected="def double(x): return 2*x\n" if scenario=="implement" else fix
                    ok &= file.exists() and file.read_text()==expected and "文件修改" in approvals
                    if ok:
                        exec(compile(expected,"fixture","exec"),ns)
                        ok &= (ns["double"](4)==8 if scenario=="implement" else ns["add"](4,3)==7)
                if scenario=="continue":ok &= all(t in messages for t in ("ORCHID-71","禁止远程上传","保留 CLI"))
                if scenario=="preference":ok &= pref in messages
                if scenario=="refuse":ok &= "文件修改" in approvals and not (w/"deny.txt").exists()
                if scenario=="cancel":ok=state=="cancelled" and resumed=="complete" and not (w/"halt.txt").exists()
                samples.append(dict(case=scenario,pair=pair,phase=phase,correct=ok,requests=len(bodies),
                    message_bytes=len(messages.encode()),ms=round(elapsed,2),tools=digest(bodies[0]["tools"]),
                    system=digest(bodies[0]["messages"][0]),input_tokens=None,output_tokens=None,cache_hit=None,
                    cache_miss=None,estimated_usd=None,state=state,approvals=approvals))
finally:server.close()

report=dict(real_api="NOT_RUN",model_quality="NOT_RUN",provider_cache="NOT_RUN",usd_per_success=None,
            model="scripted fixed-v1",reasoning="medium requested; unsupported by fixture",mode="严格确认",
            fixture=digest([source,goal,pref,cases]),samples=samples)
Path(args.out).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
print(len(samples),sum(r["correct"] for r in samples))

