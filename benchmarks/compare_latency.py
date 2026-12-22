"""Paired cold and warm samples. Only loopback HTTP, a disposable profile and synthetic DOCX."""
from pathlib import Path
import argparse
import json
import statistics
import subprocess
import sys
import tempfile

here=Path(__file__).resolve().parent
fields=("parse_ms","context_ms","request_arrival_ms","api_ms","ttft_ms","first_visible_ms","total_ms","calls")
def summarize(rows):
    result={}
    for field in fields:
        values=[r[field] for r in rows if r[field] is not None]
        result[field]=round(statistics.median(values),2) if len(values)==len(rows) else None
    return dict(result,n=len(rows),cache_hits=sum(r["cache_hit"] for r in rows))

def compare(before,after,repeats):
    results={"before":[],"after":[]}
    identity=set()
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"local.json"
        for n in range(repeats):
            order=[("before",before),("after",after)]
            if n%2:order.reverse()
            for name,root in order:
                subprocess.run([sys.executable,str(here/"latency_pair.py"),str(root),str(path)],check=True,
                               cwd=root,timeout=120,stdout=subprocess.DEVNULL)
                doc=json.loads(path.read_text("utf8"))
                assert len(doc["samples"])==6
                for row in doc["samples"]:
                    identity.add((doc["fixture_sha256"],row["model"],row["effort"],row["thinking"],row["max_tokens"],row["tools"]))
                    assert row["state"]=="complete" and row["end"] and row["calls"]==1
                    results[name].append(dict(row,round=n+1))
    assert len(identity)==1,identity
    summary={name:{"cold":summarize([r for r in rows if r["sample"]==1]),
                   "warm":summarize([r for r in rows if r["sample"]!=1])} for name,rows in results.items()}
    return {"status":"PASS","fixture_sha256":next(iter(identity))[0],"real_api":"NOT_RUN",
            "cost":None,"provider_usage":None,"model_quality":"NOT_RUN","provider_cache":"NOT_RUN",
            "source":"Loopback Chat Completions. 240 ms fixture delay. First visible refers to Bridge.poll, not screen paint.",
            "summary_medians":summary,"samples":results}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--before",type=Path,required=True)
    p.add_argument("--after",type=Path,default=here.parent)
    p.add_argument("--repeats",type=int,default=3,choices=range(2,11))
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    report=compare(args.before.resolve(),args.after.resolve(),args.repeats)
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(report["summary_medians"]))
