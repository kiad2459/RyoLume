"""Windows Personal Agent 0.1: scoped tools, explicit approvals, bounded agent loop."""
from __future__ import annotations
import os, json, re, difflib, subprocess, tempfile, time, codecs, urllib.request, urllib.parse, hashlib
from pathlib import Path
from dataclasses import dataclass
import stat
from permission_policy import PermissionPolicy

MAX_FILE=120_000
MAX_OUTPUT=12_000
MAX_MODEL_READ=48_000
SKIP={".git",".venv","venv","node_modules","__pycache__",".ssh",".aws",".codex",".agents","credentials"}
def sensitive(part):
    lower=part.lower()
    return (lower in SKIP or lower.startswith(".env") or lower.endswith((".pem",".key",".pfx",".p12")) or lower in {"id_rsa","id_ed25519","credentials.json","secrets.json"})
def resolve(root, value, allow_root=False):
    if not isinstance(value,str) or not value or "\x00" in value:
        raise ValueError("必须提供相对路径")
    p=Path(value)
    if p.is_absolute() or p.drive or p.is_reserved() or any(part==".." or ":" in part or sensitive(part) for part in p.parts):
        raise ValueError("路径越界或包含敏感目录")
    candidate=(root/p).resolve()
    if not candidate.is_relative_to(root) or (candidate==root and not allow_root):
        raise ValueError("路径超出工作区")
    if any(sensitive(part) for part in candidate.relative_to(root).parts):
        raise ValueError("不允许访问敏感路径")
    return candidate

@dataclass(frozen=True)
class FileSnapshot:
    path: Path
    data: bytes
    digest: str
    stamp: tuple


def _stamp(info):
    # On Windows stat reports creation time where fstat can report change time.
    # A fresh SHA-256 is always computed, including when size/mtime are identical.
    return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)


def read_snapshot(root,value,*,limit=MAX_FILE):
    """One bounded open per observation, including the repeat guard's fingerprint."""
    from workspace_reads import checked
    p=checked(root,value)
    if not p.is_file() or p.stat().st_size>limit:
        raise ValueError("文件不存在或超过读取上限")
    with p.open("rb") as stream:
        before=os.fstat(stream.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or
                _stamp(before)!=_stamp(checked(root,value).stat())):
            raise ValueError("文件路径已变化，未读取内容")
        data=stream.read(min(limit,before.st_size)+1)
        after=os.fstat(stream.fileno())
    if (len(data)>limit or len(data)!=before.st_size or after.st_nlink!=1
            or _stamp(before)!=_stamp(after) or _stamp(after)!=_stamp(checked(root,value).stat())):
        raise ValueError("文件在读取期间变化，请核实后重试")
    return FileSnapshot(p,data,hashlib.sha256(data).hexdigest(),_stamp(after))


class ScopedFileCache:
    """In-task, scope-bound file read fingerprints. Never persisted or shared."""
    def __init__(self):
        self.entries={};self.hits=0;self.misses=0
    def is_unchanged(self,relative_path,start_line,end_line,fingerprint):
        return self.entries.get((relative_path,start_line,end_line))==fingerprint
    def remember(self,relative_path,start_line,end_line,fingerprint):
        self.entries[(relative_path,start_line,end_line)]=fingerprint
    def invalidate(self,relative_path):
        self.entries={k:v for k,v in self.entries.items() if k[0]!=relative_path}

class Endpoint:
    def __init__(self, base, model, key="", remote_ok=False, *, kind=None, provider_id="", model_metadata=None, request_timeout=90):
        self.base=base.rstrip("/")
        self.model=model.strip()
        self.key=key
        self.provider_id=provider_id
        self.model_metadata=model_metadata if isinstance(model_metadata,dict) else {}
        self.request_timeout=request_timeout
        u=urllib.parse.urlsplit(self.base)
        if u.username or u.password or u.query or u.fragment or not u.hostname:
            raise ValueError("API 地址不合法")
        self.local=u.hostname in {"localhost","127.0.0.1","::1"}
        if self.local and u.scheme not in {"http","https"}:
            raise ValueError("本地 API 地址不合法")
        if not self.local and (u.scheme!="https" or not remote_ok):
            raise ValueError("远程 API 必须使用 HTTPS，并明确允许向该服务发送任务内容")
        if not self.model: raise ValueError("请输入模型名称")
        self.kind=kind or ("deepseek" if u.hostname=="api.deepseek.com" else "openai_compatible")
    @classmethod
    def _models_payload(cls,base,key=""):
        endpoint=cls(base,"model-discovery",key,remote_ok=True)
        if not endpoint.local and not key:
            raise ValueError("请先填写此 API 对应的 Key")
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs): raise ValueError("拒绝 API 重定向")
        headers={"Accept":"application/json"}
        if endpoint.key: headers["Authorization"]="Bearer "+endpoint.key
        req=urllib.request.Request(endpoint.base+"/models",headers=headers,method="GET")
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}) if endpoint.local else urllib.request.ProxyHandler(),NoRedirect())
        with opener.open(req,timeout=12) as res:
            payload=json.loads(res.read(2_000_000))
        if not isinstance(payload,dict) or not isinstance(payload.get("data"),list):
            raise ValueError("API 未返回标准模型列表")
        return payload.get("data",[])
    @classmethod
    def list_models(cls, base, key=""):
        """Return actual IDs from this endpoint; no task or workspace data sent."""
        models=[]
        for row in cls._models_payload(base,key):
            if isinstance(row,dict):
                if isinstance(row.get("output_modalities"),list) and row["output_modalities"] and "text" not in row["output_modalities"]: continue
                value=row.get("id")
                if isinstance(value,str) and value.strip() and value not in models: models.append(value)
        if not models: raise ValueError("没有可用的文本模型")
        return models
    @classmethod
    def discover_models(cls, base, key=""):
        """Return actual text model ids plus conservative, non-secret metadata hints."""
        rows=[];seen=set()
        for row in cls._models_payload(base,key):
            if not isinstance(row,dict):continue
            if isinstance(row.get("output_modalities"),list) and row["output_modalities"] and "text" not in row["output_modalities"]:continue
            value=row.get("id")
            if not isinstance(value,str) or not value.strip() or len(value)>240 or any(ord(c)<32 for c in value) or value in seen:continue
            seen.add(value)
            from config_store import _meta
            meta=_meta(row)
            rows.append({"id":value,"metadata":meta})
            if len(rows)>=500:break
        if not rows:raise ValueError("没有可用的文本模型")
        return rows

    def __call__(self,messages):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs): raise ValueError("拒绝 API 重定向")
        payload=json.dumps({"model":self.model,"messages":messages,"stream":False},ensure_ascii=False).encode("utf-8")
        headers={"Content-Type":"application/json"}
        if self.key: headers["Authorization"]="Bearer "+self.key
        req=urllib.request.Request(self.base+"/chat/completions",data=payload,headers=headers,method="POST")
        with urllib.request.build_opener(urllib.request.ProxyHandler({}) if self.local else urllib.request.ProxyHandler(),NoRedirect()).open(req,timeout=90) as res:
            data=json.loads(res.read(2_000_000))
        out=data["choices"][0]["message"]["content"]
        if not isinstance(out,str): raise ValueError("模型未返回文本")
        return out

class Tools:
    def __init__(self, root, approve, log, stopped=lambda:False, permission=None, read_cache=None):
        self.root=Path(root).resolve()
        if not self.root.is_dir(): raise ValueError("请选有效的项目文件夹")
        self.approve=approve
        self.log=log
        self.stopped=stopped
        self.permission=permission or PermissionPolicy()
        self.read_cache=read_cache
        self.evidence=None
        self.archive=None
        self.command_guard=None
        self.command_denied=False
        self.access_guard=None
    def prepare_read(self,action):
        if self.stopped() or self.permission.blocked_reason(action):
            return None
        if self.access_guard and not self.access_guard(action):
            return None
        if self.stopped():
            return None
        if action["action"]=="read_document":
            from task_files import workspace_path,READ_TYPES,MAX_DOCUMENT_BYTES
            workspace_path(self.root,action["path"],READ_TYPES)
            return read_snapshot(self.root,action["path"],limit=MAX_DOCUMENT_BYTES)
        return read_snapshot(self.root,action["path"])

    def act(self,action,*,snapshot=None):
        name=action["action"]
        if self.stopped(): return "已停止"
        blocked=self.permission.blocked_reason(action)
        if blocked:return blocked
        if getattr(self,"file_denied",False):return "用户已拒绝操作，本任务不再尝试。"
        if self.access_guard and not self.access_guard(action):return "用户拒绝授权，未执行操作"
        from workspace_reads import checked
        if name in ("read_document","create_document","organize_files"):
            from task_files import perform
            return perform(self,action,snapshot=snapshot)
        if name=="search_files":
            from local_work import inspect_files
            checked(self.root,action["path"])
            return inspect_files(self.root,"find",[action["path"]],action["query"])
        if name=="list_files":
            base=checked(self.root,action["path"])
            if not base.is_dir(): raise ValueError("不是目录")
            entries=[]
            for p in sorted(base.iterdir(),key=lambda x:x.name.lower()):
                if sensitive(p.name): continue
                try: checked(self.root,str(p.relative_to(self.root)))
                except ValueError: continue
                entries.append(("[DIR] " if p.is_dir() else "[FILE] ")+p.name)
                if len(entries)>150:
                    entries[-1]="[目录内容较多，仅列出前 150 项。/ Showing the first 150 entries.]"
                    break
            return "\n".join(entries) or "(空目录)"
        if name=="file_info":
            item=read_snapshot(self.root,action["path"])
            text=item.data.decode("utf-8-sig")
            if "\0" in text:raise ValueError("请选择 UTF-8 文本文件")
            if self.evidence:self.evidence(f"{action['path']} sha256 {item.digest}")
            return (f"{action['path']} · {len(item.data)} bytes · {len(text.splitlines())} lines\n"
                    f"SHA-256  {item.digest}")
        if name=="read_file":
            p=checked(self.root,action["path"])
            snapshot=snapshot or read_snapshot(self.root,action["path"])
            if p!=snapshot.path or _stamp(p.stat())!=snapshot.stamp:
                raise ValueError("读取后文件发生变化，未发送过期内容")
            if self.stopped():return "已停止"
            fingerprint=snapshot.digest
            try:text=snapshot.data.decode("utf-8-sig")
            except UnicodeError as exc:raise ValueError("文件不是 UTF-8 文本") from exc
            # Check the whole file, including secrets split across the requested range.
            from account_access import SECRET_VALUE
            if SECRET_VALUE.search(text) or (getattr(self,"private_value",None) and self.private_value(text)):
                return "访问拒绝：文件可能包含凭据。"
            rel=p.relative_to(self.root).as_posix()
            start_line=action.get("start_line",1);end_line=action.get("end_line",0)
            if isinstance(start_line,bool) or not isinstance(start_line,int) or start_line<1:raise ValueError("start_line 必须是正整数")
            if isinstance(end_line,bool) or not isinstance(end_line,int) or end_line<0:raise ValueError("end_line 不能为负数")
            if self.evidence:self.evidence(f"{rel} L{start_line}-{end_line or 'EOF'} sha256 {fingerprint}")
            if self.read_cache and self.read_cache.is_unchanged(rel,start_line,end_line,fingerprint):
                self.read_cache.hits+=1
                return f"缓存提示：{rel}（从第 {start_line} 行起）未变化，sha256 {fingerprint[:16]}…；相同任务上下文已包含该读取结果，本次不重复发送内容。请使用已有内容，或读取其他行范围。"
            if self.read_cache:self.read_cache.misses+=1
            if start_line==1 and end_line==0:
                result=text
                if len(result)>MAX_MODEL_READ:
                    total_lines=text.count("\n")+(1 if text and not text.endswith("\n") else 0)
                    shown_lines=result[:MAX_MODEL_READ].count("\n")+1
                    next_start=min(total_lines,shown_lines+1)
                    result=result[:MAX_MODEL_READ]+f"\n[已截断：仅发送前 {MAX_MODEL_READ} 字符（约第 1-{shown_lines} 行 / 共 {total_lines} 行，总计 {len(text)} 字符）；下一页 start_line={next_start}，请用 start_line/end_line 或 outline_file 分窗读取。]"
            else:
                lines=text.splitlines(keepends=True);total=len(lines)
                if total==0:raise ValueError("文件没有可读取的行")
                if start_line>total:raise ValueError("start_line 超出文件行数")
                end=min(end_line,total) if end_line else total
                if end<start_line:raise ValueError("end_line 不能小于 start_line")
                snippet="".join(lines[start_line-1:end])
                if len(snippet)>MAX_MODEL_READ:
                    shown_in_snippet=snippet[:MAX_MODEL_READ].count("\n")
                    next_start=min(total,start_line+max(1,shown_in_snippet))
                    snippet=snippet[:MAX_MODEL_READ]+f"\n[片段已截断：下一页 start_line={next_start}，请缩小 start_line/end_line 范围；当前文件共 {total} 行。]"
                elif end<total and total>=50:
                    sep="" if snippet.endswith("\n") else "\n"
                    snippet=snippet+f"{sep}[更多内容：下一页 start_line={end+1} / 共 {total} 行]"
                result=f"[{rel} 第 {start_line}-{end} 行 / 共 {total} 行 · sha256 {fingerprint[:12]}]\n"+snippet
            if self.read_cache:self.read_cache.remember(rel,start_line,end_line,fingerprint)
            return result
        if name=="write_file":
            p=checked(self.root,action["path"])
            content=action["content"]
            if p.suffix.lower() in {".xlsx",".docx",".xlsm",".docm",".pdf",".png",".jpg",".jpeg",".webp"}:
                raise ValueError("二进制格式不能用文本工具写入，请使用正确的文档工具")
            if not isinstance(content,str):raise ValueError("文本参数无效")
            if len(content.encode("utf-8"))>MAX_FILE: raise ValueError("写入超过上限")
            if p.exists() and (not p.is_file() or p.stat().st_size>MAX_FILE):raise ValueError("目标无效或超过上限")
            original=p.read_bytes() if p.exists() else None
            prev=original.decode("utf-8-sig") if original is not None else ""
            diff="".join(difflib.unified_diff(prev.splitlines(True),content.splitlines(True),fromfile="before/"+action["path"],tofile="after/"+action["path"]))
            if prev==content and p.exists(): return "文件内容没有变化"
            if self.permission.needs_approval(action):
                if not self.approve("文件修改",str(p)+"\n\n"+(diff or "(空文件)")):
                    self.file_denied=True
                    return "用户拒绝修改；不要绕过"
            else:
                self.log("受信任工作区：自动批准文本修改 "+action["path"])
            if self.stopped(): return "已停止"
            p=checked(self.root,action["path"])
            # Refuse overwrite if file changed since the preview.
            now=p.read_bytes() if p.exists() and p.stat().st_size<=MAX_FILE else None
            if now!=original or (original is None and p.exists()):return "预览后文件发生变化，拒绝覆盖"
            p.parent.mkdir(parents=True,exist_ok=True)
            p=checked(self.root,action["path"])
            if self.stopped():return "已停止"
            expected=content.encode("utf-8")
            if original is None:
                with p.open("xb") as out:out.write(expected)
            else:
                with p.open("r+b") as out:
                    if out.read(MAX_FILE+1)!=original or os.fstat(out.fileno()).st_nlink>1:return "预览后文件发生变化，拒绝覆盖"
                    out.seek(0);out.write(expected);out.truncate()
            if checked(self.root,action["path"]).read_bytes()!=expected:raise OSError("写入后回读不一致")
            digest=hashlib.sha256(expected).hexdigest()
            if callable(getattr(self,"receipt",None)):
                from task_files import text_receipt
                text_receipt(self,p,expected,digest)
            if self.evidence:self.evidence(f"{action['path']} written sha256 {digest}")
            if self.read_cache:self.read_cache.invalidate(p.relative_to(self.root).as_posix())
            return "已写入 "+action["path"]
        if name=="edit_file":
            from local_work import edit_text_file
            return edit_text_file(
                self.root,
                action["path"],
                action.get("old_text",""),
                action.get("new_text",""),
                expected_occurrences=action.get("expected_occurrences",1),
                permission=self.permission,
                approve=self.approve,
                stopped=self.stopped,
                log=self.log,
                receipt=getattr(self,"receipt",None),
                evidence=self.evidence,
                read_cache=self.read_cache,
                executor=self,
            )
        if name=="outline_file":
            from local_work import outline_file as _outline
            return _outline(self.root, action["path"])
        if name=="repo_map":
            from local_work import repo_map as _repo_map
            return _repo_map(self.root, action.get("path","."), max_files=action.get("max_files",60))
        if name=="run_command":
            from workspace_reads import classify,execute,repeatable
            from permission_policy import LOW,FULL
            cmd=action["command"].strip(" \t")
            if not cmd.strip() or len(cmd)>8000:raise ValueError("命令为空或过长")
            if self.command_denied:return "用户已拒绝，本任务不再运行命令"
            read=classify(cmd,self.root) if self.permission.mode in (LOW,FULL) else None
            if read:
                self.log("工作区只读查询 · "+read.verb)
                if self.stopped():return "已停止"
                return "EXIT 0\n"+execute(self,read)
            detail="工作目录："+str(self.root)+"\n\n"+cmd+"\n\n命令拥有当前 Windows 用户权限，工作目录不是操作系统沙箱。"
            allowed=(self.command_guard(cmd,detail,repeatable(cmd)) if self.command_guard
                     else self.approve("执行 PowerShell 命令",detail))
            if not allowed:
                self.command_denied=True
                return "用户拒绝执行；不要绕过"
            if self.stopped(): return "已停止"
            return self.run(cmd)
        raise ValueError("未知操作")
    def run(self,cmd):
        from platform_adapter import HOST
        # Avoid passing provider credentials from the Python process to subprocesses.
        env={k:v for k,v in os.environ.items() if not any(t in k.upper() for t in ("API_KEY","TOKEN","SECRET","PASSWORD"))}
        try:
            with tempfile.TemporaryFile() as out:
                proc=subprocess.Popen(HOST.shell_command(cmd,self.root),
                    cwd=self.root,stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                start=time.monotonic()
                interrupted=False
                while proc.poll() is None:
                    if self.stopped() or time.monotonic()-start>60:
                        interrupted=True
                        try: subprocess.run(["taskkill.exe","/PID",str(proc.pid),"/T","/F"],capture_output=True,timeout=10,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                        except Exception: proc.kill()
                        try: proc.wait(timeout=5)
                        except subprocess.TimeoutExpired: proc.kill(); proc.wait()
                        break
                    time.sleep(.15)
                out.seek(0)
                if self.archive:
                    from context_pack import compress_log
                    status="命令已停止或超时" if interrupted else "EXIT "+str(proc.returncode)
                    log_id,full=self.archive(out,status)
                    if self.evidence:self.evidence(status+" · "+(log_id or "oversized"))
                    return full if len(full)<=3500 else compress_log(full)+"\n[本地日志 "+log_id+"]"
                data=out.read(MAX_OUTPUT*3)
                msg=data.decode("utf-8",errors="replace")[:MAX_OUTPUT]
                if len(data)>=MAX_OUTPUT*3: msg+="\n[输出截断]"
                return ("命令已停止或超时" if interrupted else "EXIT "+str(proc.returncode))+"\n"+msg
        except OSError as e: return "命令未启动："+str(e)
