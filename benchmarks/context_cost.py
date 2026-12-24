"""Isolated local history benchmark. No API or token count estimates."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time
from unittest.mock import patch


def run(source,n):
    sys.path.insert(0,str(source))
    from context_pack import Context
    from credential_store import InMemoryCredentialStore
    from desktop_shell import Bridge,_norm_path
    import version_info
    assert Path(version_info.__file__).resolve().parent==source
    rows=[dict(kind="user",value="初始目标：保留 B-29\n禁止运行外部命令\n不得删除原文件"),
          dict(kind="info",value="Evidence · main.py sha256 d0021")]
    for i in range(900):
        rows.extend([dict(kind="user",value="继续记录"),dict(kind="agent",
            value="东岸计划的备选车站是枫林口，代号 K51" if i==24 else f"阶段 {i} 已归档 · "+"合成记录 "*9)])
    rows.append(dict(kind="user",value="最新指示：仅讨论备选车站，不发起订票。"))
    question="请回复东岸计划的备选车站"
    result=[]
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp).resolve()
        bridge=Bridge(w/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        bridge.add_workspace(str(w))
        base="http://127.0.0.1:9/v1"
        model="offline-only"
        r=bridge.save_provider(dict(id="loop",kind="custom",name="Offline",base_url=base,
                                   credential_mode="none",selected_model=model))
        assert "error" not in r
        opts=dict(workspace=str(w),provider_id="loop",mode="严格确认",use_mcp=False)
        for i in range(n):
            cid="hist"+str(i)
            conv=bridge._history.ensure(cid,str(w))
            conv["messages"]=rows
            conv["context_scope"]=dict(mode="严格确认",model=model,workspace=_norm_path(str(w)),provider_id="loop",base_url=base)
            bridge._history.save(conv)
            with patch("desktop_shell.agent_run",return_value="离线探针") as injected,\
                 patch.object(bridge._history,"save",wraps=bridge._history.save) as writes,\
                 patch.object(bridge._history,"load",wraps=bridge._history.load) as loads:
                a=time.perf_counter()
                r=bridge.start_task(question,opts,cid)
                assert r.get("ok"),r
                b=time.perf_counter()
                while bridge._running and time.perf_counter()-a<12:
                    time.sleep(.001)
                c=time.perf_counter()
                assert not bridge._running and injected.call_count==1
                prompt=injected.call_args.args[0]
                assert all(x in prompt for x in ["B-29","禁止运行外部命令","不得删除原文件","d0021","最新指示","不发起订票"])
                assert [e["state"] for e in bridge.poll() if e["kind"]=="done"]==["complete"]
                result.append(dict(start_ms=round((b-a)*1000,2),total_ms=round((c-a)*1000,2),
                                   writes=writes.call_count,reads=loads.call_count,chars=len(prompt),
                                   relevant="枫林口" in prompt and "K51" in prompt))
            after=bridge._history.load(cid)["messages"]
            assert len(after)==len(rows)+2 and all(row["value"]==ref["value"] for row,ref in zip(after,rows))
    return dict(version=version_info.APP_VERSION,fixture=hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
                history_rows=len(rows),samples=result,median={k:statistics.median(r[k] for r in result)
                    for k in ("start_ms","total_ms","writes","reads","chars")},
                recall=sum(r["relevant"] for r in result),live_api="NOT_RUN")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--repeats",default=5,type=int)
    args=p.parse_args()
    report=run(args.source.resolve(),args.repeats)
    print(report["median"],report["recall"])
    args.out.write_text(json.dumps(report,indent=2),encoding="utf8")
