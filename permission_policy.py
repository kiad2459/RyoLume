"""Local execution permissions. Not an operating-system sandbox."""
from dataclasses import dataclass
import json, os, threading
from pathlib import Path

STRICT="严格确认"
WORKSPACE="受信任工作区"
LOW="低打扰"
PLAN="只读规划"
FULL="全机访问"
MODES=(STRICT,WORKSPACE,LOW,PLAN,FULL)
DEFAULT_MODES=(STRICT,WORKSPACE,LOW,PLAN)
from workspace_reads import classify

@dataclass(frozen=True)
class PermissionPolicy:
    mode: str=STRICT
    def __post_init__(self):
        if self.mode not in MODES:raise ValueError("未知权限档位")
    def needs_approval(self, action, root=None):
        name=action.get("action")
        if name in {"list_files","read_file","read_document","search_files","outline_file","repo_map"}:return False
        if name in {"write_file","edit_file","run_command","create_document","organize_files"} and self.mode==PLAN:return False
        if name in ("write_file","edit_file","create_document"):
            return self.mode == STRICT
        if name=="run_command":
            return not (self.mode in (LOW,FULL) and classify(action.get("command"),root))
        return True
    def blocked_reason(self, action):
        """Return a reason when a mode forbids an operation outright.

        Read-only planning is deliberately not an approval mode: allowing a user
        to approve a write would turn it back into a write-capable session.
        """
        if self.mode==PLAN and action.get("action") in {"write_file","edit_file","run_command","create_document","organize_files"}:
            return "只读规划模式：仅允许列目录和读取文件，已阻止写入或执行命令。"
        return ""
    @property
    def description(self):
        if self.mode==FULL:return "按工作区和供应商一次授权；允许当前账户可访问的本地固定磁盘文本路径。当前工作区常规文本编辑与白名单只读命令免重复确认；外部修改、敏感传输和其他命令仍需明确确认，不自动提权。"
        if self.mode==STRICT:return "每次写文件和执行命令都确认。"
        if self.mode==WORKSPACE:return "允许在当前工作区自动创建/修改文本文件和新文档；每条 PowerShell 命令仍须确认。"
        if self.mode==LOW:return "允许当前工作区文本读写、创建新文档和经参数与路径校验的只读查询自动执行；其他命令仍须确认。"
        return "只读分析：可列目录、读文件；写入和命令直接拒绝，不提供批准入口。"

class SessionConsent:
    def __init__(self,path=None):
        self.path=Path(path) if path else None
        self.remote=set();self.execution=set();self.full_scope=set();self._lock=threading.RLock()
        if self.path:
            try:
                raw=json.loads(self.path.read_text(encoding="utf8"))
                for e in raw.get("remote",[])[:500]:
                    if isinstance(e,list) and len(e)==2 and all(isinstance(x,str) and len(x)<=2000 for x in e):self.remote.add(tuple(e))
            except (OSError,ValueError,TypeError,AttributeError):pass
    def _save(self):
        if not self.path:return
        tmp=self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"remote":sorted(self.remote)},ensure_ascii=False),encoding="utf8")
        os.replace(tmp,self.path)
    def clear(self):
        with self._lock:self.remote.clear();self.execution.clear();self.full_scope.clear();self._save()
    def remote_allowed(self,endpoint,workspace,remember):
        with self._lock:return remember and (endpoint,workspace) in self.remote
    def grant_remote(self,endpoint,workspace,remember):
        if remember:
            with self._lock:self.remote.add((endpoint,workspace));self._save()
    def execution_allowed(self,workspace,mode):
        with self._lock:return mode in (STRICT,PLAN) or (workspace,mode) in self.execution
    def grant_execution(self,workspace,mode):
        if mode not in (STRICT,PLAN):
            with self._lock:self.execution.add((workspace,mode))
    def full_allowed(self,endpoint,workspace):
        with self._lock:return (endpoint,workspace) in self.full_scope
    def grant_full(self,endpoint,workspace):
        with self._lock:
            self.full_scope.add((endpoint,workspace));self.execution.add((workspace,FULL))
    def list_grants(self):
        with self._lock:
            items=[{"kind":"remote","endpoint":e,"workspace":w,"label":"远程数据传输"} for e,w in sorted(self.remote)]
            items += [{"kind":"execution","workspace":w,"mode":m,"label":"本地执行权限"} for w,m in sorted(self.execution)]
            return items
    def revoke(self,kind,key):
        with self._lock:
            if kind=="remote":self.remote.discard(tuple(key));self._save()
            elif kind=="execution":
                self.execution.discard(tuple(key))
                if key[1]==FULL:self.full_scope={x for x in self.full_scope if x[1]!=key[0]}
            else:raise ValueError("未知授权类型")
    def revoke_all(self):self.clear()
    def revoke_endpoint(self,endpoint):
        with self._lock:self.remote={x for x in self.remote if x[0]!=endpoint};self.full_scope={x for x in self.full_scope if x[0]!=endpoint};self._save()
