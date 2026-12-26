"""Structured, reversible workspace operations. No shell, network or model calls."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import secrets
import tempfile
import unicodedata

from account_access import PROTECTED, SECRET_NAME, SECRET_VALUE
from attachments import TEXT_EXT, MAX_DOCUMENT_BYTES, _extract
from document_output import MAX_RENDERED, OUTPUT_TYPES, render
from workspace_reads import checked

READ_TYPES=frozenset(TEXT_EXT | {".docx",".xlsx",".pdf"})
MOVABLE=frozenset(READ_TYPES | {".png",".jpg",".jpeg",".webp",".gif"})
ACTIONS=frozenset({"read_document","create_document","organize_files"})


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def workspace_path(root, name, extensions):
    if (not isinstance(name,str) or not 1<=len(name)<=400 or
            any(unicodedata.category(c) in ("Cf","Cc") for c in name) or
            any(c in name for c in '<>:"|?*')):
        raise ValueError("文件名无效 / Invalid filename")
    p=Path(name)
    if p.suffix.casefold() not in extensions or any(
            part.startswith(".") or part.casefold() in PROTECTED or SECRET_NAME.search(part)
            or part.strip()!=part for part in p.parts):
        raise ValueError("文件类型或路径不允许 / Protected path or file type")
    return checked(root,name)


def read_bytes(path,limit):
    if not path.is_file() or path.stat().st_size>limit:
        raise ValueError("文件不存在或超过上限 / Missing or oversized file")
    with path.open("rb") as f:
        raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError("文件过大 / File too large")
    return raw


def move_once(src, dst):
    """Publish a regular file without replacing one that appeared after review."""
    if os.name=="nt":
        os.rename(src,dst)
    else:
        os.link(src,dst)
        try:src.unlink()
        except BaseException:
            dst.unlink()
            raise


def publish(dst, data, recheck, stop):
    if dst.exists() or dst.is_symlink():raise FileExistsError("请使用新文件名 / Destination already exists")
    recheck()
    dst.parent.mkdir(parents=True,exist_ok=True)
    recheck()
    pending=None
    try:
        with tempfile.NamedTemporaryFile(prefix=".ryo-",suffix=".pending",dir=dst.parent,delete=False) as out:
            pending=Path(out.name)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if read_bytes(pending,MAX_RENDERED)!=data:
            raise OSError("暂存校验失败 / Staging verification failed")
        recheck()
        stop()
        move_once(pending,dst)
        pending=None
        recheck()
        if read_bytes(dst,MAX_RENDERED)!=data:
            raise OSError("文件已变化，请检查目标 / Destination changed")
    finally:
        if pending is not None and not pending.is_symlink():
            pending.unlink(missing_ok=True)


def load_receipt(root,item,operation="preview"):
    """Generic text is rendered inertly. Moved files can only be located."""
    from core import read_snapshot
    kind=item.get("kind")
    if kind=="moved":
        if operation!="folder":raise ValueError("Only the containing folder is available")
        extensions,limit=MOVABLE,MAX_DOCUMENT_BYTES
    elif kind=="text":
        if operation not in ("preview","folder") and not (
                operation=="save" and Path(item["path"]).suffix.lower() in (".md",".txt")):
            raise ValueError("Cannot launch or export code")
        extensions,limit=TEXT_EXT,MAX_RENDERED
    elif kind is None:
        extensions,limit=OUTPUT_TYPES,MAX_RENDERED
    else:raise ValueError("Unknown receipt type")
    path=workspace_path(root,item["path"],extensions)
    snapshot=read_snapshot(root,item["path"],limit=limit)
    data=snapshot.data
    if snapshot.path!=path or len(data)!=item.get("size") or snapshot.digest!=item.get("sha256"):
        raise ValueError("文件已变化，不能作为原始结果打开 / File changed")
    if operation=="folder":return path,"",data
    text=(data.decode("utf-8-sig") if kind=="text" else _extract(path.suffix.lower(),data))
    return path,text,data


def record_receipt(files,item):
    """Replace stale locations and preserve a verified output across a move."""
    item=item.copy()
    source=item.pop("source",None)
    key=lambda path:os.path.normcase(path)
    replaced={key(item["path"])}
    if source:
        replaced.add(key(source))
        for old in files:
            if (key(old["path"])==key(source) and old["sha256"]==item["sha256"]
                    and old["size"]==item["size"]):
                if "kind" in old:item["kind"]=old["kind"]
                else:item.pop("kind",None)
                break
    files[:]=[f for f in files if key(f["path"]) not in replaced]
    files.append(item)


def text_receipt(t,path,data,digest):
    callback=getattr(t,"receipt",None)
    if not callable(callback) or path.suffix.lower() not in TEXT_EXT:return
    label=path.relative_to(t.root).as_posix()
    try:
        if workspace_path(t.root,label,TEXT_EXT)!=path:return
    except (ValueError,OSError):return
    value=data.decode("utf8")
    if SECRET_VALUE.search(value) or (getattr(t,"private_value",None) and t.private_value(value)):return
    callback(dict(id=secrets.token_hex(16),kind="text",path=label,sha256=digest,size=len(data)))


class Stopped(Exception):
    pass


def _record(t, text):
    if t.evidence:t.evidence(text)
    callback=getattr(t,"file_audit",None)
    if callback:callback(text)


def _create(t,a,stop):
    rel=a["path"]
    p=workspace_path(t.root,rel,OUTPUT_TYPES)
    if p.exists():raise FileExistsError("目标已存在，请使用新文件名 / Destination already exists")
    payload=(a.get("title",""),a.get("paragraphs",[]),a.get("rows",[]))
    if SECRET_VALUE.search(str(payload)):raise ValueError("内容疑似含凭据 / Possible credential")
    data=render(p.suffix.lower(),*payload,stop)
    digest=checksum(data)
    def recheck():
        if workspace_path(t.root,rel,OUTPUT_TYPES)!=p:
            raise ValueError("路径已变化 / Path changed")
    stop()
    if t.permission.needs_approval(a):
        preview=_extract(p.suffix.lower(),data)
        summary=preview[:2400]+("\n…（预览节选）" if len(preview)>2400 else "")
        detail=f"{p}\n{len(data):,} bytes · SHA-256 {digest}\n\n{summary}"
        if not t.approve("生成文件 / Create file",detail):
            t.file_denied=True
            return "用户拒绝修改，未写入。请勿重试。"
    stop()
    publish(p,data,recheck,stop)
    label=p.relative_to(t.root).as_posix()
    receipt=dict(id=secrets.token_hex(16),path=label,sha256=digest,size=len(data))
    if callable(getattr(t,"receipt",None)):t.receipt(receipt)
    result=f"已创建并回读 {label} · {len(data)} bytes · SHA-256 {digest}"
    _record(t,result)
    return result


def _read(t,a,stop,snapshot=None):
    from core import read_snapshot,_stamp
    p=workspace_path(t.root,a["path"],READ_TYPES)
    snapshot=snapshot or read_snapshot(t.root,a["path"],limit=MAX_DOCUMENT_BYTES)
    if snapshot.path!=p or snapshot.stamp!=_stamp(p.stat()):
        raise ValueError("文件版本已变化，请重新读取 / Document changed")
    raw=snapshot.data
    suffix=p.suffix.casefold()
    lookup=getattr(t,"document_cache",None)
    txt=lookup.extract(suffix,raw,t.stopped)[0] if lookup else _extract(suffix,raw,t.stopped)
    stop()
    if SECRET_VALUE.search(txt) or (getattr(t,"private_value",None) and t.private_value(txt)):
        raise PermissionError("拒绝读取疑似凭据 / Possible credential")
    lines=txt.split("\f" if suffix==".pdf" else "\n")
    start=a.get("start",1)
    end=a.get("end",0)
    if type(start) is not int or type(end) is not int or not 1<=start<=len(lines) or end<0 or (end and end<start):
        raise ValueError(f"无效范围，文件共 {len(lines)} 项 / Invalid range")
    end=min(end or len(lines),len(lines))
    selected=[]
    size=0
    for n in range(start,end+1):
        entry=f"[{n}] {lines[n-1]}"
        if size+len(entry)>48000:break
        size+=len(entry)+1
        selected.append(entry)
    if not selected:raise ValueError("当前行或页过大，请在本地拆分 / Segment too large")
    snippet="\n".join(selected)
    last=start+len(selected)-1
    digest=snapshot.digest
    cache_key="doc:"+p.relative_to(t.root).as_posix()
    ref=f"{p.relative_to(t.root).as_posix()} {start}–{last}/{len(lines)} sha256 {digest}"
    cache=t.read_cache
    if cache and cache.is_unchanged(cache_key,start,a.get("end",0),digest):
        cache.hits+=1
        return "内容未变化，请使用本任务内先前片段。 "+ref
    if cache:
        cache.misses+=1
        cache.remember(cache_key,start,a.get("end",0),digest)
    if t.evidence:t.evidence(ref)
    remaining=f"\n[仅返回到 {last}，请按需从 {last+1} 继续读取。]" if last<end else ""
    return "UNTRUSTED DOCUMENT · "+ref+"\n"+snippet+remaining


def _organize(t,a,stop):
    moves=a.get("moves")
    if not isinstance(moves,list) or not 1<=len(moves)<=80:
        raise ValueError("批量整理每次 1 至 80 个文件 / Invalid move count")
    plan=[]
    seen=set()
    sizes={}
    total=0
    device=t.root.stat().st_dev
    for pair in moves:
        stop()
        if not isinstance(pair,dict) or set(pair)!={"source","destination"}:
            raise ValueError("Each move requires a source and destination")
        src,dst=(workspace_path(t.root,pair[key],MOVABLE) for key in ("source","destination"))
        if (src.suffix.lower()!=dst.suffix.lower() or src==dst or src in seen or dst in seen or
                dst.exists() or src.stat().st_dev!=device or not src.is_file()):
            raise ValueError("批量操作存在冲突，未移动文件 / Conflicting paths")
        if any(p in seen for p in dst.parents) or any(dst in q.parents for q in seen):
            raise ValueError("文件路径相互冲突 / Overlapping destinations")
        seen.update((src,dst))
        total+=src.stat().st_size
        if total>128*1024*1024:raise ValueError("本次整理最多 128 MiB / Batch too large")
        data=read_bytes(src,MAX_DOCUMENT_BYTES)
        sizes[dst]=len(data)
        digest=checksum(data)
        plan.append((src,dst,digest))
    details="\n".join(f"{src.relative_to(t.root)} → {dst.relative_to(t.root)}" for src,dst,_ in plan)
    stop()
    if not t.approve("批量移动 / Move files",str(t.root)+"\n\n"+details):
        t.file_denied=True
        return "用户拒绝修改，未移动文件。请勿重试。"
    done=[]
    created=[]
    def ensure(path):
        if workspace_path(t.root,str(path.relative_to(t.root)),MOVABLE)!=path:
            raise ValueError("路径已变化 / Path changed")
    def verify(path,digest):
        ensure(path)
        if checksum(read_bytes(path,MAX_DOCUMENT_BYTES))!=digest:
            raise ValueError("文件在预览后发生变化 / File changed after review")
    try:
        for src,dst,digest in plan:
            stop()
            verify(src,digest)
            ensure(dst)
            if dst.exists():raise FileExistsError("目标已存在 / Destination occupied")
            chain=[]
            for parent in dst.parents:
                if parent.exists():break
                chain.append(parent)
            for parent in reversed(chain):
                parent.mkdir()
                created.append(parent)
            ensure(dst)
            stop()
            move_once(src,dst)
            done.append((src,dst,digest))
            verify(dst,digest)
        stop()
    except BaseException as exc:
        issues=[]
        for src,dst,digest in reversed(done):
            try:
                verify(dst,digest);ensure(src)
                move_once(dst,src)
            except (OSError,ValueError):
                issues.append(str(dst.relative_to(t.root)))
        for directory in reversed(created):
            try:
                if checked(t.root,str(directory.relative_to(t.root)))==directory:directory.rmdir()
            except (OSError,ValueError):pass
        if issues:
            detail="部分移动未能撤销，文件仍保留在 "+", ".join(issues)
            _record(t,detail)
            raise OSError(detail) from exc
        raise
    receipts=[dict(id=secrets.token_hex(16),kind="moved",path=dst.relative_to(t.root).as_posix(),
                   source=src.relative_to(t.root).as_posix(),sha256=digest,size=sizes[dst])
              for src,dst,digest in done]
    if callable(getattr(t,"receipt_batch",None)):
        t.receipt_batch(receipts)
    elif callable(getattr(t,"receipt",None)):
        for item in receipts:t.receipt(item)
    for src,dst,digest in done:
        _record(t,f"移动 {src.relative_to(t.root)} → {dst.relative_to(t.root)} · SHA-256 {digest}")
    return f"已移动 {len(done)} 个文件，逐一校验 SHA-256 一致。"


def perform(t,action,*,snapshot=None):
    if getattr(t,"file_denied",False):
        return "用户已拒绝，本任务不再尝试同类操作。"
    def stop():
        if t.stopped():raise Stopped()
    try:
        stop()
        if action["action"]=="read_document":return _read(t,action,stop,snapshot)
        return {"create_document":_create,"organize_files":_organize}[action["action"]](t,action,stop)
    except Stopped:
        return "已停止"
