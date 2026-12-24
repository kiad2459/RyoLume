"""Actual UI and real durable file effect, using an isolated simulated model failure."""
import json,tempfile,time,traceback
from pathlib import Path
from unittest.mock import patch
import webview
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge,html_content
from release_updates import UpdateService
from version_info import APP_VERSION
from permission_policy import STRICT,WORKSPACE
from agent_engine import IncompleteAnswer
from tool_plugins import ToolRegistry

def run(report):
    checks={}
    def check(name,value):
        checks[name]=bool(value)
        if not value:raise AssertionError(name)
    def wait(fn,label,timeout=15):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            try:
                if fn():return
            except Exception:pass
            time.sleep(.1)
        raise AssertionError("timeout: "+label)
    with tempfile.TemporaryDirectory(prefix="ryolume-recovery-qa-") as temp:
        root=Path(temp);ws=root/"workspace";ws.mkdir()
        b=Bridge(root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        b._updates=UpdateService(APP_VERSION,b.data_dir/"updates",fetcher=lambda:[])
        b.add_workspace(str(ws))
        assert b.save_provider({"id":"mock-provider","kind":"custom","name":"Synthetic test provider","base_url":"http://127.0.0.1:54321/v1","credential_mode":"none","selected_model":"fixture"})["ok"]
        window=webview.create_window("RyoLume recovery QA",html=html_content(b._config.get("appearance",{}),b.data_dir),js_api=b,width=1120,height=760,hidden=True,frameless=True,easy_drag=False,transparent=True)
        b._window=window
        def js(expr):return window.evaluate_js(expr)
        def aw(expr,label,timeout=15):wait(lambda:js(expr),label,timeout)
        def click(id):js(f"document.getElementById({json.dumps(id)}).click();true")
        def value(id,value):js(f"(()=>{{const e=document.getElementById({json.dumps(id)});e.value={json.dumps(value,ensure_ascii=False)};e.dispatchEvent(new Event('input',{{bubbles:true}}));e.dispatchEvent(new Event('change',{{bubbles:true}}));return true}})()")
        calls=[]
        goal="write a file output.txt and verify it"
        target=ws/"output.txt"
        action={"action":"write_file","path":"output.txt","content":"verified original"}
        def first(prompt,endpoint,tools,log,*args,**kwargs):
            calls.append("first")
            registry=ToolRegistry(tools,log,tools.stopped)
            registry.execute(action)
            raise IncompleteAnswer("Synthetic disconnection after real local file write")
        def second(prompt,endpoint,tools,log,*args,**kwargs):
            calls.append("second")
            if goal not in prompt:raise AssertionError("original goal not carried")
            registry=ToolRegistry(tools,log,tools.stopped)
            denied=registry.execute({"action":"write_file","path":"OUTPUT.TXT","content":"unexpected overwrite"})
            if "Do not replay" not in denied:raise AssertionError("changed-payload replay not blocked")
            if registry.execute({"action":"read_file","path":"output.txt"})!="verified original":raise AssertionError("actual readback failed")
            return "Verified existing output without repeating the write."
        def qa():
            try:
                aw("!!window.pywebview?.api && state?.ready && !!state.workspace && $('startupVeil').hidden","main ready",30)
                js("if($('releaseNoticeDialog').open)$('releaseNoticeDismiss').click();true")
                value("mode",STRICT)
                check("empty_checkpoint_card_hidden",js("$('recoveryCard').hidden"))
                with patch("desktop_shell.agent_run",side_effect=first):
                    value("input",goal);click("send")
                    aw("!!state.pendingApproval && $('approvalText').textContent.includes('output.txt')","actual write approval")
                    click("accept")
                    aw("!state.running && state.lastOutcome==='failed' && !$('recoveryCard').hidden && !$('resumeRecovery').hidden","actual recovery card after failure",20)
                check("actual_written_once",target.read_bytes()==b"verified original")
                before=target.stat().st_mtime_ns
                cid=js("state.conversation.id")
                cp=b._history.load(cid)["checkpoint"]
                original=b.data_dir/"task-journals"/(cp["task_id"]+".json")
                saved=original.read_bytes()
                check("card_only_summary_not_raw_file",js("!$('recoveryDetail').textContent.includes('output.txt') && $('recoveryDetail').textContent.includes('1')"))
                value("mode",WORKSPACE)
                aw("!$('recoveryCard').hidden && $('resumeRecovery').hidden && $('recoveryDetail').textContent.includes('切回')","scope change disables resume")
                check("different_permission_scope_blocked",len(calls)==1)
                value("mode",STRICT)
                aw("!$('resumeRecovery').hidden","restore original scope")
                original.write_text("invalid",encoding="utf8")
                js("refreshRecovery();true")
                aw("$('resumeRecovery').hidden && $('recoveryDetail').textContent.includes('无法安全恢复')","damaged journal refusal")
                check("corrupt_checkpoint_no_model",len(calls)==1)
                original.write_bytes(saved)
                js("refreshRecovery();true")
                aw("!$('resumeRecovery').hidden","restored valid journal")
                value("input","pending user draft");click("resumeRecovery")
                check("resume_button_protects_draft",js("$('input').value==='pending user draft'") and len(calls)==1)
                value("input","")
                with patch("desktop_shell.agent_run",side_effect=second):
                    click("resumeRecovery")
                    aw("!state.running && state.lastOutcome==='complete' && $('recoveryCard').hidden && $('chat').innerText.includes('Verified existing output')","verified resume",20)
                check("resume_never_rewrites_existing_target",target.read_bytes()==b"verified original" and target.stat().st_mtime_ns==before and calls==["first","second"])
                check("completion_clears_durable_checkpoint",b._history.load(cid)["checkpoint"] is None)
                value("input","/resume")
                with patch("desktop_shell.agent_run",side_effect=AssertionError("no further model call")):
                    click("send")
                    aw("!checkingLocal && !state.running","no checkpoint recovery")
                check("empty_checkpoint_no_replay_or_model",calls==["first","second"] and not b._running and js("$('recoveryCard').hidden"))
                result={"status":"PASS","checks":checks}
            except Exception as exc:result={"status":"FAIL","checks":checks,"error":str(exc),"traceback":traceback.format_exc()}
            finally:
                Path(report).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
                try:window.destroy()
                except Exception:pass
        webview.start(qa,gui="edgechromium",debug=False,private_mode=True)
    payload=json.loads(Path(report).read_text("utf8"))
    print(payload["status"],len(payload["checks"]))
    return 0 if payload["status"]=="PASS" else 1

if __name__=="__main__":
    import sys
    raise SystemExit(run(sys.argv[1]))
