"""Bounded exact search of only user-named workspace text files."""
from __future__ import annotations
import re
from pathlib import PureWindowsPath
from core import read_snapshot
from account_access import SECRET_VALUE
from rate_limit import AgentCancelled

MAX_FILES=3
MAX_RESULTS=40
MAX_QUERY=120

def valid_query(query):
    return (isinstance(query,str) and 1<=len(query)<=MAX_QUERY and bool(query.strip())
            and not any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in query))

def search(tools,paths,query):
    from task_routes import _safe_path,_TEXT
    if (not 1<=len(paths)<=MAX_FILES or len(set(map(PureWindowsPath,paths)))!=len(paths)
        or not valid_query(query) or any(PureWindowsPath(p).suffix.casefold() not in _TEXT for p in paths)):
        raise ValueError("Invalid named text search")
    pattern=re.compile(re.escape(query),re.IGNORECASE)
    summaries=[];found=[];chinese=getattr(tools,"local_result_label","")!="Local result"
    for name in paths:
        if tools.stopped():raise AgentCancelled("Cancelled")
        if tools.access_guard and not tools.access_guard({"action":"search_exact","path":name}):
            raise PermissionError("Local search authorization changed.")
        _safe_path(tools.root,name)
        snapshot=read_snapshot(tools.root,name)
        text=snapshot.data.decode("utf-8-sig")
        if "\x00" in text or SECRET_VALUE.search(text):
            raise ValueError("拒绝读取：可能包含凭据或非文本数据。 / Possible credential or binary data.")
        lines=0
        for i,line in enumerate(text.splitlines(),1):
            if i%128==0 and tools.stopped():raise AgentCancelled("Cancelled")
            m=pattern.search(line)
            if not m:continue
            lines+=1
            if len(found)<MAX_RESULTS:
                start=max(0,m.start()-70);end=min(len(line),m.end()+70)
                excerpt=line[start:end]
                excerpt="".join(c if c=="\t" or c.isprintable() else " " for c in excerpt)
                found.append(f"{name}:{i}  "+("…" if start else "")+excerpt+("…" if end<len(line) else ""))
        summaries.append((name,lines,snapshot.digest))
        if callable(tools.evidence):tools.evidence(f"{name} locally searched (SHA-256 {snapshot.digest})")
    if tools.stopped():raise AgentCancelled("Cancelled")
    total=sum(row[1] for row in summaries)
    summary=(f"已搜索 {len(paths)} 个指定文件；{total} 行匹配（不区分大小写）。" if chinese
             else f"Searched {len(paths)} named files; {total} matching lines (case-insensitive).")
    more=(f"仅展示前 {len(found)} 行匹配。" if chinese else f"Showing the first {len(found)} matching lines.")
    evidence=[f"{name} · {count} "+("行" if chinese else "matching lines")+f" · SHA-256: {sha}" for name,count,sha in summaries]
    return "\n".join([summary,*evidence,"",*found]+([more] if total>len(found) else []))
