"""Run the same conditional loopback model against either tree, in fresh Python processes.

No accounts, paid inference or external network. Reply text requires the expected
evidence to actually reach the peer. No token approximation or score from model prose.
"""
from __future__ import annotations
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

CASES=[
    ("greeting","你好！","你好！"),
    ("explain","请解释为什么雨后有彩虹","光经过水滴时会折射和反射"),
    ("everyday","推荐两道十分钟能做好的早餐","燕麦粥和鸡蛋三明治"),
    ("list","列出工作区根目录的文件","notes.txt"),
    ("lines","显示工作区「notes.txt」第 2 到 3 行","周六 42 元"),
    ("analyse","阅读工作区「notes.txt」并说明第二天的预算","第二天的预算是 42 元"),
    ("compare","阅读工作区「left.txt」和「right.txt」并比较版本差异","v3 改为 v4"),
    ("attachment","总结附件，保留尾部编号","文档末尾为 R74"),
    ("write_verify","请在工作区创建 result.txt 写入 ALPHA_32，随后读回核实","已回读 ALPHA_32"),
    ("recovery","检查工作区项目入口文件的选项是否启用","开关已经开启"),
    ("repeated","检查工作区 notes.txt 的预算变化","第二天减少 44 元"),
    ("history","请回复最早的约束和最新决定","保持兼容，决定保留 v9"),
]
FILES={"notes.txt":"周五 86 元\n周六 42 元\n周日 158 元\n","left.txt":"build=v3\n",
       "right.txt":"build=v4\n","main.txt":"enabled=true\n"}
MODEL="deepseek-flash"
OPTIONS=dict(model=MODEL,effort="high",approval="strict",max_steps=12,delay_ms=25)
SNAPSHOT=hashlib.sha256(json.dumps([CASES,FILES,OPTIONS],sort_keys=True).encode()).hexdigest()


def response(name,expected,body):
    text=json.dumps(body.get("messages"),ensure_ascii=False)
    calls=[m for m in body["messages"] if m["role"]=="tool"]
    tool_text="\n".join(str(m["content"]) for m in calls)
    def read(path,**kwargs):
        return ("read_file",dict(path=path,**kwargs))
    if name=="list":
        if not calls:return ("list_files",dict(path="."))
        assert all(f in tool_text for f in FILES)
        return "\n".join(sorted(FILES))
    if name=="lines":
        if not calls:return read("notes.txt",start_line=2,end_line=3)
        assert "周六 42 元" in tool_text and "周日 158 元" in tool_text
        return "周六 42 元\n周日 158 元"
    if name=="analyse" and "周六 42 元" not in text:return read("notes.txt")
    if name=="compare":
        if "build=v3" not in text:return read("left.txt")
        if "build=v4" not in text:return read("right.txt")
    if name=="attachment":assert "R74" in text
    if name=="write_verify":
        if not calls:return ("write_file",dict(path="result.txt",content="ALPHA_32"))
        if "ALPHA_32" not in tool_text:return read("result.txt")
        assert any(m.get("name")=="read_file" or m["content"]=="ALPHA_32" for m in calls)
    if name=="recovery":
        if not calls:return read("entry.txt")
        if "enabled=true" not in tool_text:return read("main.txt")
    if name=="repeated":
        if len(calls)<2:return read("notes.txt")
        assert tool_text.count("周六 42 元")==1 and "周五 86 元" in tool_text
    if name=="history":assert "必须保持兼容" in text and "决定保留 v9" in text
    return expected


def run(source,repeats):
    sys.path.insert(0,str(source))
    import desktop_shell,version_info
    from test_streaming import fixture
    from credential_store import InMemoryCredentialStore
    assert Path(desktop_shell.__file__).resolve().parent==source
    rows=[]
    current={}
    errors=[]
    def handler(h,requests):
        try:
            b=requests[-1]
            assert b["model"]==MODEL and b.get("reasoning_effort")=="high" and b.get("stream") is True
            value=response(current["case"],current["expected"],b)
            time.sleep(OPTIONS["delay_ms"]/1000)
            h.start()
            if isinstance(value,tuple):
                name,args=value
                assert name in {d["function"]["name"] for d in b["tools"]}
                h.emit(dict(role="assistant",tool_calls=[dict(index=0,id="request"+str(len(requests)),type="function",
                    function=dict(name=name,arguments=json.dumps(args,ensure_ascii=False)))]),finish="tool_calls")
            else:
                h.emit(dict(role="assistant",content=value[:1]))
                time.sleep(.015)
                h.emit(dict(content=value[1:]),finish="stop")
            h.send(b"data: [DONE]\n\n")
        except Exception as exc:
            errors.append(repr(exc)[:150])
            h.start(False,400)
            h.send(b"{}")

    with fixture(handler) as (base,requests),tempfile.TemporaryDirectory() as temp:
        root=Path(temp).resolve()
        workspace=root/"work"
        workspace.mkdir()
        for name,data in FILES.items():(workspace/name).write_bytes(data.encode("utf8"))
        bridge=desktop_shell.Bridge(root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        bridge.add_workspace(str(workspace))
        meta=dict(supported_parameters=["reasoning_effort","stream"],effort=dict(supported_levels=["low","high"],default_level="high"))
        saved=bridge.save_provider(dict(id="local",name="Offline",kind="deepseek",credential_mode="none",models=[MODEL],
                  selected_model=MODEL,base_url=base,reasoning_effort="high",model_metadata={MODEL:meta}))
        assert "error" not in saved,saved.get("error")
        bridge._config["providers"][0].update(models=[MODEL],model_metadata={MODEL:meta})
        opens=Counter()
        path_open=Path.open
        def counted(path,*args,**kwargs):
            if path.parent==workspace and path.name in FILES:
                opens[path.name]+=1
            return path_open(path,*args,**kwargs)
        for sample in range(1,repeats+1):
            for name,prompt,expected in CASES:
                target=workspace/"result.txt"
                if target.exists():target.unlink()
                current.update(case=name,expected=expected)
                cid="s"+str(sample)+name
                opts=dict(workspace=str(workspace),mode="严格确认",provider_id="local",use_mcp=False,effort="high")
                if name=="history":
                    b=bridge._history.ensure(cid,str(workspace))
                    b["messages"]=[dict(kind="user",value="必须保持兼容，保留入口 A19")]+[
                        dict(kind="agent",value="旧记录 "+str(i)+" 观察中 "*30) for i in range(150)]
                    b["messages"].append(dict(kind="user",value="决定保留 v9"))
                    b["context_scope"]=dict(mode="严格确认",model=MODEL,provider_id="local",base_url=base,
                                          workspace=desktop_shell._norm_path(str(workspace)))
                    b["context_from_index"]=0
                    bridge._history.save(b)
                n=len(requests)
                opens.clear()
                t0=time.perf_counter()
                observed=[]
                first=None
                with patch.object(Path,"open",counted):
                    if name=="attachment":
                        raw=("出行资料\n"*120+"R74").encode()
                        a=bridge.add_attachment(cid,"plan.txt",base64.b64encode(raw).decode())
                        opts["attachment_ids"]=[a["attachment"]["id"]]
                    r=bridge.start_task(prompt,opts,cid)
                    assert r.get("ok"),(name,r)
                    done=False
                    while not done and time.perf_counter()-t0<30:
                        for ev in bridge.poll():
                            observed.append(ev)
                            if ev["kind"]=="approval":
                                bridge.answer(ev["id"],name=="write_verify")
                            if ev["kind"]=="delta" and first is None:first=round((time.perf_counter()-t0)*1000,2)
                            if ev["kind"]=="done":done=True
                        if not done:time.sleep(.002)
                    elapsed=round((time.perf_counter()-t0)*1000,2)
                received=requests[n:]
                results=[e for e in observed if e["kind"]=="reply"]
                detail=next((e["value"] for e in observed if e["kind"]=="metrics"),{})
                final=results[0]["value"] if results else ""
                success=done and observed[-1].get("state")=="complete" and expected in final and not errors
                if name=="lines":success=success and "周日 158 元" in final and "周五 86 元" not in final
                if name=="list":success=success and all(f in final for f in FILES)
                if name=="write_verify":success=success and target.exists() and target.read_bytes()==b"ALPHA_32"
                else:success=success and not target.exists()
                if not success:
                    raise AssertionError((name,observed[-1].get("state"),final[:165],len(received),errors[:1]))
                payloads=[json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf8") for x in received]
                assert detail["api_calls"]==len(received)
                rows.append(dict(case=name,sample=sample,ok=bool(success),requests=len(received),
                    identical_requests=len(payloads)-len(set(payloads)),request_bytes=sum(map(len,payloads)),
                    reads=sum(opens.values()),approvals=sum(e["kind"]=="approval" for e in observed),
                    tool_schemas=sum(len(x.get("tools",[])) for x in received),total_ms=elapsed,
                    first_text_ms=detail.get("first_text_ms"),first_delta_ms=first,usage=None))
                print(name,len(received),sum(opens.values()),elapsed,flush=True)
    return dict(version=version_info.APP_VERSION,snapshot=SNAPSHOT,settings=OPTIONS,rows=rows,live_usage="NOT_RUN",
        note="Loopback-only. The fixture does not emit usage. Request bytes are UTF-8 JSON, never a token estimate.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--repeats",type=int,default=4)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    data=run(args.source.resolve(strict=True),args.repeats)
    args.out.write_text(json.dumps(data,indent=2)+"\n",encoding="utf8")
