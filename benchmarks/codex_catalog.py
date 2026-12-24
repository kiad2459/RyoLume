"""Measure automatic Codex preflight, never authenticated turns or inference."""
import argparse
import inspect
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time


def run(source,count):
    sys.path.insert(0,str(source))
    from codex_transport import server
    from credential_store import InMemoryCredentialStore
    from desktop_shell import Bridge
    from permission_policy import STRICT
    from test_plan_bridge import FakeAccounts,PID
    import version_info
    assert Path(version_info.__file__).resolve().parent==source
    with server(lambda:False) as rpc:
        rows=rpc.request("model/list",dict(limit=100))["data"]
        name=next(r["model"] for r in rows if not r["hidden"] and "high" in
                  [item.get("reasoningEffort") for item in r["supportedReasoningEfforts"]])
        digest,version=rpc.digest,rpc.version
    times=[]
    launches=0
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        b=Bridge(root/"test",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        fake=FakeAccounts()
        fake.models=lambda pid:[dict(id=name,label=name)]
        b._plan=fake
        assert b.plan_login()["ok"]
        b.add_workspace(str(root))
        pid="plan-"+PID
        cid=b.create_conversation(str(root))["conversation"]["id"]
        auto={"allow_cached":True} if "allow_cached" in inspect.signature(b.codex_probe).parameters else {}
        tickets=set()
        for _ in range(count):
            start=time.perf_counter()
            reply=b.codex_probe(cid,str(root),pid,name,STRICT,**auto)
            times.append(round((time.perf_counter()-start)*1000,2))
            assert reply.get("ok") and reply["capabilities"]["model"]==name
            assert "high" in reply["capabilities"]["levels"]
            assert reply["ticket"] not in tickets
            tickets.add(reply["ticket"])
            launches+=not reply.get("cached",False)
        assert not fake.calls
    return dict(app_version=version_info.APP_VERSION,runtime=version,digest=digest,model=name,
                catalog_calls=count,probes=launches,cold_ms=times[0],subsequent_ms=times[1:],
                median_subsequent_ms=statistics.median(times[1:]),subscription="NOT_RUN",inference=0)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--count",type=int,default=6)
    args=p.parse_args()
    report=run(args.source.resolve(),args.count)
    args.out.write_text(json.dumps(report,indent=2),encoding="utf8")
    print(report["probes"],report["cold_ms"],report["median_subsequent_ms"])
