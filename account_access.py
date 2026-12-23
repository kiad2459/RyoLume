"""Opt-in account-wide file scope. Never elevates Windows access or auto-approves egress."""
from pathlib import Path
import ctypes, os, stat, re
from core import Tools, MAX_FILE, sensitive
from permission_policy import PermissionPolicy, STRICT

PROTECTED={"appdata","programdata","windows","program files","program files (x86)",".azure",".kube",".gnupg",".config","cookies","vault","ntuser.dat","local state","login data","user data",".netrc",".npmrc",".pypirc"}
SECRET_NAME=re.compile(r"password|passwd|secret|credential|api[-_ ]?key|private[-_ ]?key|^token(s)?$",re.I)
SECRET_VALUE=re.compile(r"(?i)(?:api[_-]?key|password|secret|access[_-]?token)\s*[:=]\s*['\"][^'\"\s]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-[A-Za-z0-9_-]{16,}")

class AccountTools(Tools):
    def __init__(self,*args,endpoint=None,**kwargs):
        super().__init__(*args,**kwargs);self.endpoint=endpoint;self.external_decisions={}
    def external_path(self,raw):
        if not isinstance(raw,str) or not raw or "\x00" in raw:raise ValueError("Path required")
        p=Path(raw)
        if not p.is_absolute():
            if p.drive or ".." in p.parts:raise PermissionError("Use an explicit absolute local path")
            return None
        if os.name!="nt" or str(p).startswith("\\") or ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor))!=3:
            raise PermissionError("Only local fixed Windows disks are supported")
        for part in p.parts[1:]:
            if part in ("..",".") or part.endswith((" ",".")) or ":" in part or Path(part).is_reserved() or sensitive(part) or part.casefold() in PROTECTED or SECRET_NAME.search(part):
                raise PermissionError("Protected or ambiguous path")
        if p.is_relative_to(self.root):return p
        # Reject links and reparse points rather than following them across scope.
        current=Path(p.anchor)
        for part in p.parts[1:]:
            current=current/part
            try:
                st=current.lstat()
                if getattr(st,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",1024) or (stat.S_ISREG(st.st_mode) and st.st_nlink>1):
                    raise PermissionError("Reparse points and hard links are not supported")
            except FileNotFoundError:pass
        if p.resolve()!=p:raise PermissionError("Path changed while resolving")
        return p
    def act(self,action):
        name=action.get("action")
        if self.stopped():return "已停止"
        if self.access_guard and not self.access_guard(action):return "用户拒绝授权，未执行操作"
        if name in ("read_document","create_document","organize_files"):
            # These tools are workspace-only even under account file scope.
            return super().act(action)
        if name=="web_search":
            from public_search import authorized_search
            if not self.access_guard:return "Search requires an active scope"
            return authorized_search(self,action.get("query"))
        if name=="search_files":
            from core import resolve
            try:
                p=resolve(self.root,action.get("path"),True)
                if p.is_file() and p.stat().st_size<=MAX_FILE and SECRET_VALUE.search(p.read_text(encoding="utf-8-sig")):
                    return "访问拒绝：Likely credentials"
                return super().act(action)
            except (ValueError,OSError) as exc:return "访问拒绝："+str(exc)
        if name=="run_command":
            from workspace_reads import classify,repeatable
            if self.command_denied:return "用户拒绝执行，本任务不再运行命令"
            cmd=str(action.get("command",""))
            read=classify(cmd,self.root)
            # The desktop can show a joint command+transfer decision only for
            # the literal low-risk grammar, never for arbitrary shell output.
            combined=(self.command_guard and getattr(self,"joint_command_review",False) and repeatable(cmd.strip(" \t")))
            if self.endpoint and not self.endpoint.local and not read and not combined:
                if not self.approve("全机访问 · 命令结果发送授权",cmd+"\n命令可能访问工作区之外；本次命令输出可能发送到 "+self.endpoint.base+"。"):
                    self.command_denied=True
                    return "未授权发送命令输出；本次命令未执行。"
            if self.stopped():return "已停止"
            if read:
                from workspace_reads import execute
                result="EXIT 0\n"+execute(self,read)
            else:result=super().act(action)
            if SECRET_VALUE.search(str(result)):return "命令结果可能包含凭据，已阻止发送。"
            return result
        try:
            p=self.external_path(action.get("path"))
            if p is None or p.is_relative_to(self.root):
                from core import resolve
                relative=action.get("path") if p is None else str(p.relative_to(self.root))
                local=resolve(self.root,relative,allow_root=name=="list_files")
                if name in {"read_file","write_file"} and local.is_file() and local.stat().st_size<=MAX_FILE:
                    if SECRET_VALUE.search(local.read_text(encoding="utf-8-sig")):raise PermissionError("Likely credentials in file")
                if name=="write_file" and SECRET_VALUE.search(str(action.get("content",""))):raise PermissionError("Likely credential content")
                return super().act(dict(action,path=relative))
            if self.stopped():return "已停止"
            if name not in {"list_files","read_file","write_file"}:raise PermissionError("Unsupported operation")
            if name in {"list_files","read_file"} and self.endpoint and not self.endpoint.local:
                key=(name,str(p))
                decision=self.external_decisions.get(key)
                if decision is None:
                    decision=self.approve("全机访问 · 单独发送授权",str(p)+"\n"+name+"\n结果将发送到 "+self.endpoint.base+"；仅授权此任务中的该路径。")
                    self.external_decisions[key]=bool(decision)
                if not decision:return "未授权发送此路径，请勿重复请求或绕过。"
            if self.stopped() or self.external_path(str(p))!=p:return "已停止或路径发生变化"
            if name=="list_files":
                if not p.is_dir():raise ValueError("Not a directory")
                rows=[]
                for entry in sorted(p.iterdir(),key=lambda x:x.name.casefold()):
                    try:self.external_path(str(entry))
                    except (ValueError,OSError):continue
                    rows.append(("[DIR] " if entry.is_dir() else "[FILE] ")+entry.name)
                    if len(rows)>=150:break
                return "\n".join(rows) or "(空目录)"
            if not p.parent.is_dir():raise ValueError("Parent directory must already exist")
            if p.is_file():
                if p.stat().st_size>MAX_FILE:raise ValueError("File exceeds read limit")
                # Do not send likely secrets even when a path is generally readable.
                if SECRET_VALUE.search(p.read_text(encoding="utf-8-sig")):raise PermissionError("Likely credentials in file")
            if name=="write_file" and SECRET_VALUE.search(str(action.get("content",""))):raise PermissionError("Likely credential content")
            def approval(title,detail):
                return self.approve(title,detail) and not self.stopped() and self.external_path(str(p))==p
            tool=Tools(p.parent,approval,self.log,self.stopped,PermissionPolicy(STRICT))
            tool.evidence=self.evidence;tool.archive=self.archive
            return tool.act(dict(action,path=p.name))
        except (ValueError,OSError,UnicodeError) as exc:return "访问拒绝："+str(exc)
