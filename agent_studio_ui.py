"""Trusted local WebView interface for Agent Studio. No background startup or tools."""
from pathlib import Path
import threading
from agent_studio import AgentStudio,StudioError
from credential_store import CredentialManager,WindowsCredentialStore,InMemoryCredentialStore,CredentialError

ROOT=Path(__file__).resolve().parent

class StudioAPI:
    def __init__(self,studio, *, parent_lock=None, can_start=None):
        self._studio=studio;self._lock=threading.RLock();self._job=None;self._result=None;self._start_lock=parent_lock or threading.RLock();self._can_start=can_start or (lambda:True)
    def _safe(self,fn,*args):
        try:return {"ok":True,"value":fn(*args)}
        except (ValueError,CredentialError) as e:return {"ok":False,"error":str(e)}
        except Exception:return {"ok":False,"error":"Operation failed; see local diagnostics."}
    def initial(self):
        return self._safe(lambda:dict(agents=self._studio.list_agents(),groups=self._studio.list_groups(),busy=self.busy()))
    def create_agent(self,data):
        if not isinstance(data,dict):return {"ok":False,"error":"Invalid profile"}
        return self._safe(self._studio.create_agent,data.get("name"),data.get("mission"),data.get("skill"),data.get("provider"),data.get("role","specialist"),data.get("avatar"),data.get("artifact_tools",False))
    def update_agent(self,ident,data):
        if not isinstance(data,dict):return {"ok":False,"error":"Invalid profile"}
        return self._safe(self._studio.update_agent,ident,data.get("name"),data.get("mission"),data.get("skill"),data.get("provider"),data.get("role"),data.get("avatar"),data.get("artifact_tools"))
    def save_key(self,ident,secret):
        return self._safe(self._studio.set_key,ident,secret)
    def create_group(self,name,manager,members):return self._safe(self._studio.create_group,name,manager,members)
    def update_group(self,ident,name,manager,members):return self._safe(self._studio.update_group,ident,name,manager,members)
    def archive_agent(self,ident):return self._safe(self._studio.archive_agent,ident)
    def group(self,ident):return self._safe(self._studio.get_group,ident)
    def roster(self,ident):return self._safe(self._studio.roster,ident)
    def new_chat(self,ident):return self._safe(self._studio.new_private_chat,ident)
    def private_chats(self,ident):return self._safe(self._studio.list_private_chats,ident)
    def private_chat(self,ident,cid):return self._safe(self._studio.get_private_chat,ident,cid)
    def recipient(self,ident):return self._safe(lambda:self._studio._recipient(self._studio.get_agent(ident)))
    def busy(self):
        with self._lock:return self._job is not None and self._job.is_alive()
    def _start(self,fn,*args):
        with self._start_lock,self._lock:
            if not self._can_start():return {"ok":False,"error":"The application is updating or exiting."}
            if self.busy():return {"ok":False,"error":"A Studio job is still running"}
            self._result=None
            def run():
                result=self._safe(fn,*args)
                with self._lock:self._result=result
            self._job=threading.Thread(target=run,daemon=False)
            self._job.start()
            return {"ok":True}
    def prepare_agent_tool(self,ident,agent_id,filename,instruction):
        from studio_scoped_tools import prepare
        return self._safe(prepare,self._studio,ident,agent_id,filename,instruction)
    def start_agent_tool(self,ident,plan):
        from studio_scoped_tools import run
        return self._start(run,self._studio,ident,plan)
    def agent_tool_status(self,ident):
        from studio_scoped_tools import latest
        return self._safe(latest,self._studio,ident)
    def prepare_artifacts(self,ident):
        from studio_task_graph import build_plan
        return self._safe(build_plan,self._studio,ident)
    def artifact_status(self,ident):
        from studio_task_graph import status
        return self._safe(status,self._studio,ident)
    def start_artifacts(self,ident,approved_plan):
        from studio_task_graph import execute
        return self._start(execute,self._studio,ident,approved_plan)
    def start_group(self,ident,task,approved,max_calls,mode="discussion"):
        return self._start(self._studio.run_group,ident,task,approved,max_calls,None,mode)
    def start_private_chat(self,ident,cid,text,approved):
        return self._start(self._studio.chat_agent,ident,cid,text,approved)
    def job_status(self):
        with self._lock:return {"busy":self.busy(),"result":self._result}
    def cancel(self,ident):return self._safe(self._studio.cancel,ident)

def html():return (ROOT/"agent_studio_ui.html").read_text("utf8")
def launch(studio, *, hidden=False,parent_lock=None,can_start=None):
    import webview
    api=StudioAPI(studio,parent_lock=parent_lock,can_start=can_start)
    window=webview.create_window("LumeGlide · 智能体工作室",html=html(),js_api=api,width=1130,height=780,min_size=(740,540),hidden=hidden)
    def closing():
        if api.busy():return False
    window.events.closing+=closing
    return window,api
