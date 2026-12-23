"""Explicit built-in tool plugins with loop and progress guardrails."""
from threading import RLock
from core import MAX_FILE
from loop_guard import LoopGuard

class ToolRegistry:
    def __init__(self,executor,log,stopped,limit=12,loop_guard=None):
        self.executor=executor;self.log=log;self.stopped=stopped
        self.limit=limit;self.count=0;self.lock=RLock();self.plugins={}
        self.loop_guard=loop_guard or LoopGuard()
    def register(self,name,function):
        if name in self.plugins:raise ValueError("Duplicate tool: "+name)
        self.plugins[name]=function
    def execute(self,action,external=None):
        # LangGraph can schedule multiple calls concurrently. Serialize approvals,
        # writes, repeat detection and loop state so one user decision is active.
        with self.lock:
            if getattr(self,"external_result",False):
                return "External result received. Summarize only. No further tools this task."
            if self.loop_guard.halted:return "任务已暂停："+self.loop_guard.reason
            if self.stopped():return "任务已停止；未执行操作。"
            if self.count>=self.limit:return "工具调用次数已到上限；未执行操作。"
            policy=getattr(self.executor,"permission",None)
            if policy:
                blocked=policy.blocked_reason(action)
                if blocked:return blocked
            if getattr(self.executor,"file_denied",False) or getattr(self.executor,"command_denied",False):
                return "用户已拒绝操作，本任务禁止改用其他工具重试。"
            guard=getattr(self.executor,"remote_guard",None)
            if external is None and callable(guard) and not guard(action):
                return "用户未授权发送本地工作区数据；不要重复请求或绕过。请仅使用已获授权的信息回答。"
            if self.stopped():return "任务已停止；未执行操作。"
            guard_action=action
            if action.get("action")=="read_file" and hasattr(self.executor,"root"):
                # Never let duplicate suppression hide a changed file.
                import hashlib
                from workspace_reads import checked
                try:
                    p=checked(self.executor.root,action["path"])
                    if p.is_file() and p.stat().st_size<=MAX_FILE:
                        guard_action=dict(action,revision=hashlib.sha256(p.read_bytes()).hexdigest())
                except (KeyError,ValueError,OSError):pass
            decision=self.loop_guard.before(guard_action)
            if decision:
                message,halt=decision;self.log(message);return message
            self.count+=1
            self.log("工具 "+str(self.count)+" · "+str(action.get("action","")))
            try:result=external() if external else self.executor.act(action)
            except (ValueError,KeyError,OSError,UnicodeError) as exc:result="操作失败："+str(exc)
            if action.get("action")=="web_search":self.external_result=True
            if external is None:
                from account_access import SECRET_VALUE
                if SECRET_VALUE.search(str(result)):
                    result="访问拒绝：结果可能含有凭据，已阻止发送。"
                if getattr(self.executor,"private_value",None) and self.executor.private_value(str(result)):
                    result="访问拒绝：结果包含当前连接凭据，已阻止发送。"
            note=self.loop_guard.after(action,result)
            if note:
                message,halt=note
                result=str(result)+"\n"+message
                self.log(message)
            self.log(str(result)[:12000])
            return str(result)[:MAX_FILE]
    def build(self):
        from langchain.tools import tool
        registry=self
        @tool
        def list_files(path: str=".") -> str:
            """List files and directories inside the selected project workspace. Use relative paths; in explicitly enabled full computer access mode, absolute local fixed-disk paths are also supported."""
            return registry.execute({"action":"list_files","path":path})
        @tool
        def read_file(path: str, start_line: int=1, end_line: int=0) -> str:
            """Read a UTF-8 source file; absolute local paths are available only in full computer access mode. Prefer a small task-relevant line window (1-based, inclusive start_line/end_line; end_line=0 means to end) for large files. Identical reads with unchanged content are skipped to avoid repeated context."""
            action={"action":"read_file","path":path}
            if start_line!=1:action["start_line"]=start_line
            if end_line:action["end_line"]=end_line
            return registry.execute(action)
        @tool
        def write_file(path: str, content: str) -> str:
            """Propose a complete text-file replacement or creation. The configured permission policy determines whether preview approval is required. Identical repeated writes are skipped."""
            return registry.execute({"action":"write_file","path":path,"content":content})
        @tool
        def run_command(command: str) -> str:
            """Propose a PowerShell command for the selected workspace. The configured permission policy determines approval; returns the actual exit code and output. Repeated identical commands without an intervening write are skipped by the progress guard."""
            return registry.execute({"action":"run_command","command":command})
        for item in (list_files,read_file,write_file,run_command):self.register(item.name,item)
        if getattr(self.executor,"access_guard",None):
            @tool
            def search_files(path: str, query: str) -> str:
                """Find matching file names in one directory or relevant lines in one relative workspace file. Prefer this over shell searches."""
                return registry.execute(dict(action="search_files",path=path,query=query))
            self.register(search_files.name,search_files)
            from permission_policy import FULL
            if self.executor.permission.mode==FULL:
                @tool
                def web_search(query: str) -> str:
                    """Search public web via Bing. Send only the user's public query. For /search, use the exact text following the space. No private context. Last tool of this task."""
                    return registry.execute(dict(action="web_search",query=query))
                self.register(web_search.name,web_search)
            from task_intent import register_files
            register_files(self)
        return list(self.plugins.values())
