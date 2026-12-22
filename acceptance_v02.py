"""Deterministic V0.2 Alpha acceptance tasks. Uses temporary folders only.

No live model API is contacted. Provider-protocol behaviour is covered by the
local WebView and unit/integration suites; live model quality remains unverified.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import tempfile
import threading
import time

from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from agent_engine import execute_graph
from core import Tools
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge

class ScriptedModel(FakeMessagesListChatModel):
    def bind_tools(self,tools,**kwargs):return self

def tool_call(name,**args):
    return AIMessage(content="",tool_calls=[{"name":name,"args":args,"id":"e2e_"+name+"_"+str(len(str(args)))}])

def run_scripted(name,root,responses):
    logs=[];approvals=[]
    model=ScriptedModel(responses=responses)
    tools=Tools(root,lambda title,detail:approvals.append({"title":title,"detail":detail}) or True,logs.append)
    start=time.perf_counter()
    result=execute_graph(name,model,tools,logs.append,lambda:False)
    return {"result":result,"logs":"\n".join(logs),"approvals":len(approvals),"elapsed_ms":round((time.perf_counter()-start)*1000,1)}

class Harness:
    def __init__(self,data_dir):
        self.bridge=Bridge(data_dir=data_dir,credential_backend=InMemoryCredentialStore());self.backlog=[]
    def wait(self,kind,timeout=15,task_id=None):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.backlog+=self.bridge.poll()
            for i,e in enumerate(self.backlog):
                if e.get("kind")==kind and (task_id is None or e.get("task_id")==task_id):
                    return self.backlog.pop(i)
            time.sleep(.03)
        raise AssertionError("missing "+kind+" backlog="+repr(self.backlog[-8:]))
    def begin(self,workspace,conversation,command):
        r=self.bridge.start_task(command,{"workspace":str(workspace),"mode":"严格确认"},conversation,True)
        if not r.get("ok"):raise AssertionError("start failed "+repr(r))
        approval=self.wait("approval",task_id=r["task_id"])
        return r["task_id"],approval

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",default="docs/evidence/v0.2-alpha/e2e-acceptance.json");args=parser.parse_args()
    results=[];start=time.perf_counter()
    py="& '"+sys.executable+"'"
    with tempfile.TemporaryDirectory(prefix="plume-v02-e2e-") as tmp:
        base=Path(tmp)
        # 1. File analysis
        w=base/"file-analysis";w.mkdir();(w/"sample.py").write_text("def add(a, b):\n    return a + b\n",encoding="utf-8",newline="\n")
        out=run_scripted("分析工作区的文件和 sample.py 内容",w,[tool_call("list_files",path="."),tool_call("read_file",path="sample.py"),AIMessage(content="分析完成：sample.py 定义了 add(a, b)。")])
        check=("sample.py" in out["logs"] and "def add" in out["logs"] and "分析完成" in out["result"])
        results.append({"name":"file_analysis","status":"PASS" if check else "FAIL","observed":{"has_sample_file":"sample.py" in out["logs"],"read_source":"def add" in out["logs"],"result":out["result"],"tools_approved":out["approvals"]}})
        assert check,"file_analysis"
        # 2. Small Python program generation and real execution
        w=base/"generate";w.mkdir();script=w/"hello_plume.py"
        out=run_scripted("创建并验证一个小型 Python 程序",w,[tool_call("write_file",path="hello_plume.py",content='print("PLUME_E2E_GENERATION")\n'),tool_call("run_command",command=py+" .\\hello_plume.py"),AIMessage(content="已创建并验证 hello_plume.py。")])
        check=(script.is_file() and "PLUME_E2E_GENERATION" in out["logs"] and "EXIT 0" in out["logs"] and "已创建并验证" in out["result"])
        results.append({"name":"small_python_program","status":"PASS" if check else "FAIL","observed":{"file_written":script.is_file(),"exit_0":"EXIT 0" in out["logs"],"stdout":"PLUME_E2E_GENERATION" in out["logs"],"result":out["result"]}})
        assert check,"small_python_program"
        # 3. Deliberate failure, diagnose with a real test run, repair, retest
        w=base/"repair";w.mkdir();target=w/"calc.py";cmd=py+" .\\calc.py"
        out=run_scripted("让 calc.py 的测试先失败，再修复并复测",w,[
            tool_call("write_file",path="calc.py",content="assert 2 + 2 == 5\n"),
            tool_call("run_command",command=cmd),
            tool_call("write_file",path="calc.py",content="assert 2 + 2 == 4\nprint('PLUME_E2E_REPAIR')\n"),
            tool_call("run_command",command=cmd),
            AIMessage(content="第一次测试退出 1；修复后退出 0，测试通过。")])
        check=("EXIT 1" in out["logs"] and "EXIT 0" in out["logs"] and "PLUME_E2E_REPAIR" in out["logs"] and "assert 2 + 2 == 4" in target.read_text(encoding="utf-8"))
        results.append({"name":"fail_then_repair","status":"PASS" if check else "FAIL","observed":{"first_exit_1":"EXIT 1" in out["logs"],"repaired_exit_0":"EXIT 0" in out["logs"],"repaired_file":target.read_text(encoding="utf-8").strip(),"result":out["result"]}})
        assert check,"fail_then_repair"
        # 4. PowerShell approval through the actual Bridge
        data=base/"bridge-data";w=base/"bridge-work";w.mkdir();harness=Harness(data);ws=harness.bridge.add_workspace(str(w));conv=harness.bridge.create_conversation(str(w))["conversation"]["id"]
        task_id,approval=harness.begin(w,conv,"Write-Output 'PLUME_E2E_APPROVAL'")
        accepted=harness.bridge.answer(approval["id"],True);reply=harness.wait("reply",task_id=task_id);done=harness.wait("done",task_id=task_id)
        check=("执行 PowerShell 命令" in approval["title"] and "PLUME_E2E_APPROVAL" in approval["value"] and accepted.get("ok") and "PLUME_E2E_APPROVAL" in reply["value"] and "EXIT 0" in reply["value"] and done["state"]=="complete")
        results.append({"name":"powershell_command_approval","status":"PASS" if check else "FAIL","observed":{"approval_title":approval["title"],"preview_contains_command":"PLUME_E2E_APPROVAL" in approval["value"],"decision":"approved","exit_0":"EXIT 0" in reply["value"],"task_state":done["state"]}})
        assert check,"powershell approval"
        # 5. Stop a running command, then recover with the next task in the same window
        task_id,approval=harness.begin(w,conv,"Start-Sleep -Seconds 20; Write-Output 'SHOULD_NOT_APPEAR'");harness.bridge.answer(approval["id"],True)
        time.sleep(.45);started=time.monotonic();harness.bridge.stop();done=harness.wait("done",timeout=20,task_id=task_id);elapsed=time.monotonic()-started
        stopped_reply=harness.wait("reply",task_id=task_id)
        clean=("SHOULD_NOT_APPEAR" not in stopped_reply["value"])
        task_id2,approval2=harness.begin(w,conv,"Write-Output 'PLUME_E2E_RECOVERY'");harness.bridge.answer(approval2["id"],True);reply2=harness.wait("reply",task_id=task_id2);done2=harness.wait("done",task_id=task_id2)
        check=(done["state"]=="cancelled" and elapsed<10 and clean and "EXIT 0" in reply2["value"] and "PLUME_E2E_RECOVERY" in reply2["value"] and done2["state"]=="complete")
        results.append({"name":"stop_and_recovery","status":"PASS" if check else "FAIL","observed":{"cancelled_state":done["state"],"stop_ack_ms":round(elapsed*1000,1),"stopped_output_absent":clean,"recovered":done2["state"]=="complete" and "PLUME_E2E_RECOVERY" in reply2["value"]}})
        assert check,"stop_and_recovery"
        # record the temp data directory was isolated and task metrics exist
        records=harness.bridge.list_task_metrics(20).get("tasks",[])
    report={"status":"PASS","scope":"deterministic offline acceptance; temporary workspaces only","elapsed_ms":round((time.perf_counter()-start)*1000,1),"tasks":results,"task_metric_records_saved":len(records),"live_model_validation":{"status":"NOT_RUN","reason":"No real provider key or quota was used. Model protocol tested against local loopback fixtures."}}
    Path(args.out).parent.mkdir(parents=True,exist_ok=True);Path(args.out).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
