"""Deterministic, explicitly user-authored creation of a new local text file."""
from __future__ import annotations

import hashlib
import os
from pathlib import PureWindowsPath

SUFFIXES={".txt",".md",".csv",".tsv"}

def valid_name(name):
    if not isinstance(name,str) or not 1<=len(name)<=120:return False
    rel=PureWindowsPath(name)
    return (not rel.anchor and rel.name==name and not rel.is_reserved()
            and name[0]!="." and not name.endswith((" ","."))
            and not any(ord(c)<32 or c in '<>:"/\\|?*' for c in name)
            and rel.suffix.casefold() in SUFFIXES)

def valid_text(content):
    if not isinstance(content,str):return False
    try:
        return (len(content.encode("utf8","strict"))<=8192
                and not any(ord(c)<32 and c not in "\t\r\n" for c in content))
    except UnicodeError:return False

def create_text(tools,name,content):
    from workspace_reads import checked
    from account_access import SECRET_NAME
    from task_files import text_receipt
    from rate_limit import AgentCancelled
    if not valid_name(name) or not valid_text(content) or SECRET_NAME.search(name):
        raise ValueError("Invalid local text-file name or contents.")
    chinese=getattr(tools,"local_result_label","")!="Local result"
    action={"action":"write_file","path":name,"content":content}
    blocked=tools.permission.blocked_reason(action)
    if blocked:raise PermissionError(blocked)
    guard=getattr(tools,"access_guard",None)
    if guard and not guard({"action":"create_text","path":name}):
        raise PermissionError("This exact local creation was not authorized.")
    if tools.stopped():raise AgentCancelled("Cancelled")
    expected=content.encode("utf8")
    target=checked(tools.root,name)
    if target.exists():
        if target.is_file() and target.stat().st_size==len(expected) and target.read_bytes()==expected:
            digest=hashlib.sha256(expected).hexdigest()
            if callable(getattr(tools,"evidence",None)):tools.evidence(f"{name} existing exact match sha256 {digest}")
            text_receipt(tools,target,expected,digest)
            return ((f"文件已存在且内容完全相同，未重复写入：{name}" if chinese else f"File already exists with identical content; not rewritten: {name}")+f" (SHA-256: {digest})")
        raise ValueError("文件已存在，未覆盖。 / The file already exists; nothing overwritten.")
    if tools.permission.needs_approval(action):
        if not tools.approve("创建本地文本文件 / Create new local text file",str(target)+"\n\n"+content):
            tools.file_denied=True;raise AgentCancelled("Local text creation declined")
    if tools.stopped():raise AgentCancelled("Cancelled")
    if guard and not guard({"action":"create_text","path":name}):
        raise PermissionError("Authorization revoked.")
    target=checked(tools.root,name)
    # Exclusive create: no overwrite, no append, no driver/shell/remote I/O.
    try:
        with target.open("xb") as out:
            if os.fstat(out.fileno()).st_nlink!=1:raise OSError("Unexpected file link.")
            out.write(expected);out.flush();os.fsync(out.fileno())
    except FileExistsError:raise ValueError("The file appeared after confirmation; nothing overwritten.") from None
    target=checked(tools.root,name)
    if target.read_bytes()!=expected:raise OSError("Written file could not be verified.")
    digest=hashlib.sha256(expected).hexdigest()
    text_receipt(tools,target,expected,digest)
    if callable(getattr(tools,"evidence",None)):tools.evidence(f"{name} created and read back sha256 {digest}")
    if getattr(tools,"read_cache",None):tools.read_cache.invalidate(name)
    return ((f"已创建并回读验证 {name}（{len(expected)} 字节）。" if chinese else f"Created and read back {name} ({len(expected)} bytes).")+f" SHA-256: {digest}")
