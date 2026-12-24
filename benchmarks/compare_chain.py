"""Compare only paired loopback fixtures with the same tasks and controls."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median


def compare(before, after):
    if (before["snapshot"] != after["snapshot"] or before["settings"] != after["settings"]
            or not before["rows"] or not after["rows"]):
        raise ValueError("Missing samples or changed controls")
    def by_task(report):
        index={(r["case"],r["sample"]):r for r in report["rows"]}
        if len(index)!=len(report["rows"]):raise ValueError("Duplicate sample")
        return index
    a,b=map(by_task,(before,after))
    if a.keys()!=b.keys():raise ValueError("Unpaired task or sample")
    if any(r.get("usage") is not None for r in [*a.values(),*b.values()]):
        raise ValueError("Separate provider usage from this replay")
    paired=[k for k in a if all(x[k].get("first_delta_ms") is not None for x in (a,b))]
    def timings(index,keys):
        def mid(field,ids):
            values=[index[k][field] for k in ids if index[k].get(field) is not None]
            return round(median(values),2) if values else None
        both=[k for k in keys if k in paired]
        return dict(n=len(keys),complete=sum(index[k]["ok"] for k in keys),
                    **{name:sum(index[k][name] for k in keys) for name in
                       ("requests","identical_requests","request_bytes","reads","approvals","tool_schemas")},
                    median_ms=mid("total_ms",keys),paired_streams=len(both),
                    median_first_delta_ms=mid("first_delta_ms",both),
                    median_first_text_ms=mid("first_text_ms",both))
    def pair(keys):
        return dict(before=timings(a,keys),after=timings(b,keys))
    cases=Counter(key[0] for key in a)
    total=pair(list(a))
    cold=pair([key for key in a if key[1]==1])
    warm=pair([key for key in a if key[1]>1])
    regressions=[dict(case=k[0],sample=k[1]) for k in a if a[k]["ok"] and not b[k]["ok"]]
    return dict(status="FAIL" if regressions or total["after"]["complete"]!=len(b) else "PASS",
                fixture=before["snapshot"],controls=before["settings"],
                versions=[before["version"],after["version"]],regressions=regressions,
                total=total,first_round=cold,subsequent_rounds=warm,
                cases={name:pair([k for k in a if k[0]==name]) for name in cases},
                live_api="NOT_RUN",live_quality="NOT_RUN",usage=None,billing=None,
                note="Loopback. First delta is observed at Bridge.poll for paired streaming tasks. "
                     "Total includes local-only tasks. Repeated fixture rounds are not provider cache hits. "
                     "Request bytes use normalized UTF-8 JSON. No token estimates.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("before","after","out"):p.add_argument("--"+name,required=True,type=Path)
    args=p.parse_args()
    result=compare(*(json.loads(path.read_text(encoding="utf-8-sig")) for path in [args.before,args.after]))
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(result["total"])
    if result["status"]!="PASS":raise SystemExit(1)
