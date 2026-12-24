"""Local deterministic operations. No interpreter execution or network."""
import difflib
import hashlib
from pathlib import Path
import re

from core import Tools,read_snapshot
from workspace_reads import checked
from local_memory import SECRET


def inspect_files(root,op,paths,query):
    if not 1<=len(paths)<=12:raise ValueError("1–12 paths")
    if op=="compare" and len(paths)!=2:raise ValueError("Two files required")
    root=Path(root).resolve(strict=True)
    reader=Tools(root,lambda *_:False,lambda *_:None)
    results=[]
    for name in dict.fromkeys(paths):
        p=checked(root,name)
        if p.is_dir():
            if op!="find":raise ValueError("File required")
            listing=reader.act(dict(action="list_files",path=name))
            results.append("\n".join(l for l in listing.splitlines() if query.casefold() in l.casefold()))
            continue
        raw=read_snapshot(root,name).data
        text=raw.decode("utf-8-sig")
        from account_access import SECRET_VALUE
        if SECRET_VALUE.search(text):raise ValueError("访问拒绝：文件可能包含凭据。")
        if op=="compare":
            results.append(text)
            continue
        if op=="compile":
            compile(text,name,"exec")
            value="Python syntax OK"
        elif op=="stats":
            value=f"{len(raw)} bytes · {len(text.splitlines())} lines · {len(text.split())} words"
        elif op=="find":
            lines=text.splitlines()
            selected=set()
            for i,line in enumerate(lines):
                if (query.casefold() in line.casefold() if query else re.match(r"^\s*(async\s+)?(def|class|function|const|interface)\s",line)):
                    selected.update(range(max(0,i-1),min(len(lines),i+2)))
                if len(selected)>=120:break
            value="\n".join(f"{j+1}  {lines[j][:480]}" for j in sorted(selected))
        else:raise ValueError("Unknown operation")
        results.append(name+" · sha256 "+hashlib.sha256(raw).hexdigest()[:16]+"\n"+value)
    if op=="compare":
        if len(results)!=2:raise ValueError("Choose distinct files")
        return "\n".join(difflib.unified_diff(*(v.splitlines() for v in results),*paths,lineterm=""))[:48000] or "Identical"
    return "\n\n".join(results)[:48000] or "No matches"


def archive(directory,cid,task_id,stream,status,key):
    directory=directory/cid
    directory.mkdir(parents=True,exist_ok=True)
    name=task_id+"-"+str(len(list(directory.glob(task_id+"-*.txt")))+1)+".txt"
    raw=stream.read(8*1024*1024+1)
    oversized=len(raw)>8*1024*1024
    text=raw.decode("utf8","replace")
    if key:text=text.replace(key,"[redacted]")
    safe="\n".join("[redacted]" if SECRET.search(line) else line for line in text.splitlines())
    if oversized:
        return "",status+"\n[日志超过 8 MiB，仅保留前段摘录]\n"+safe[:3000]
    full=status+"\n"+safe
    (directory/name).write_text(full,encoding="utf8")
    return name,full

