"""Actual WebView2 no-provider local task and forced-local composer test."""
import json,tempfile,time,traceback
from pathlib import Path
from unittest.mock import patch
import webview
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge,html_content
from release_updates import UpdateService
from version_info import APP_VERSION

def run(report):
    checks={};metrics={}
    def check(name,value):
        checks[name]=bool(value)
        if not value:raise AssertionError(name)
    def wait(fn,label,timeout=10):
        stop=time.monotonic()+timeout
        while time.monotonic()<stop:
            try:
                if fn():return
            except Exception:pass
            time.sleep(.08)
        raise AssertionError("timeout: "+label)
    with tempfile.TemporaryDirectory(prefix="ryolume-local-quick-qa-") as temp:
        root=Path(temp);ws=root/"workspace";ws.mkdir()
        b=Bridge(root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        b._updates=UpdateService(APP_VERSION,b.data_dir/"updates",fetcher=lambda:[])
        b.add_workspace(str(ws))
        window=webview.create_window("RyoLume offline QA",html=html_content(b._config.get("appearance",{}),b.data_dir),js_api=b,width=1120,height=760,hidden=True,frameless=True,easy_drag=False,transparent=True)
        b._window=window
        def js(expr):return window.evaluate_js(expr)
        def await_js(expr,label,timeout=10):wait(lambda:js(expr),label,timeout)
        def click(id):js(f"document.getElementById({json.dumps(id)}).click();true")
        def value(id,value):js(f"(()=>{{const e=document.getElementById({json.dumps(id)});e.value={json.dumps(value,ensure_ascii=False)};e.dispatchEvent(new Event('input',{{bubbles:true}}));e.dispatchEvent(new Event('change',{{bubbles:true}}));return true}})()")
        def new_chat():click("newChat");await_js("!state.running && !$('input').value","new chat")
        def menu():
            js("document.querySelector('[data-menu=tools]').click();document.querySelector('#localTaskMenu').click();true")
        def qa():
            try:
                await_js("!!window.pywebview?.api && state?.ready && !!state.workspace && $('startupVeil').hidden","main ready",30)
                js("if($('releaseNoticeDialog').open)$('releaseNoticeDismiss').click();true")
                check("no_provider_or_credentials_at_start",not b._config["providers"] and js("currentProvider()===null"))
                value("mode","严格确认")
                with patch("desktop_shell.agent_run",side_effect=AssertionError("no model allowed")):
                    value("input","在工作区创建文本文件「offline.txt」，内容为「Local hello」")
                    click("send")
                    await_js("!!state.pendingApproval && $('approvalText').textContent.includes('offline.txt')","actual offline create approval")
                    check("offline_direct_create_waits_approval",not (ws/"offline.txt").exists())
                    click("accept")
                    await_js("!state.running && state.lastOutcome==='complete' && !!$('chat').querySelector('.result-card')","offline file created",15)
                    check("offline_direct_creation_zero_api",(ws/"offline.txt").read_bytes()==b"Local hello" and js("state.lastMetrics.api_calls===0 && state.lastMetrics.route==='local'"))
                    new_chat()
                    value("input","在工作区文件「offline.txt」中搜索「hello」");click("send")
                    await_js("!state.running && state.lastOutcome==='complete' && $('chat').innerText.includes('offline.txt:1')","offline search")
                    check("offline_direct_search_zero_api",js("state.lastMetrics.api_calls===0 && state.lastMetrics.route==='local'"))
                    new_chat();menu()
                    await_js("$('localTaskDialog').open","local quick dialog")
                    click("localTaskRun")
                    await_js("!state.running && state.lastOutcome==='complete' && $('chat').innerText.includes('offline.txt')","list from dialog")
                    check("menu_executes_local_without_model",js("state.lastMetrics.api_calls===0 && state.lastMetrics.route==='local'"))
                    new_chat();menu();value("localTaskKind","create");value("localTaskPath","second.txt");value("localTaskValue","one\ntwo")
                    click("localTaskRun")
                    await_js("!!state.pendingApproval && $('approvalText').textContent.includes('second.txt')","dialog creation approval")
                    click("reject")
                    await_js("!state.running && state.lastOutcome==='cancelled'","dialog write denied")
                    check("dialog_decline_preserves_workspace",not (ws/"second.txt").exists() and js("state.lastMetrics.api_calls===0"))
                    new_chat();menu();value("localTaskKind","create");value("localTaskPath","not-allowed.exe");value("localTaskValue","example")
                    click("localTaskRun")
                    await_js("$('localTaskDialog').open && !!$('localTaskError').textContent && !$('localTaskRun').disabled","invalid local form")
                    check("invalid_form_no_provider_redirect_or_write",not (ws/"not-allowed.exe").exists() and js("!state.running && $('settingsView').hidden && !$('input').value"))
                    click("localTaskCancel")
                    value("input","unfinished user draft");menu()
                    check("menu_protects_existing_draft",js("!$('localTaskDialog').open && $('input').value==='unfinished user draft'"))
                    value("input","ordinary question");js("send(false,true);true")
                    await_js("!checkingLocal","force local settles")
                    check("force_local_refuses_model_fallback",js("!state.running && $('settingsView').hidden"))
                    value("input","")
                js("window.__preflightMs=[];window.__preflightDone=false;(async()=>{for(let i=0;i<10;i++){const at=performance.now();await window.pywebview.api.can_answer_locally('Hello',taskOptions(false));window.__preflightMs.push(performance.now()-at)}window.__preflightDone=true})();true")
                await_js("window.__preflightDone===true","local bridge timings")
                times=js("window.__preflightMs")
                metrics["preflight_ms"]={"samples":times,"median":sorted(times)[len(times)//2]}
                check("ordinary_question_still_requires_model",not b._config["providers"])
                value("input","你好");click("send")
                await_js("!$('settingsView').hidden && document.querySelector('[data-section=providers]').classList.contains('active')","ordinary prompt provider gate")
                check("ordinary_prompt_does_not_false_local",not b._running)
                result={"status":"PASS","checks":checks,"metrics":metrics}
            except Exception as exc:result={"status":"FAIL","checks":checks,"metrics":metrics,"error":str(exc),"traceback":traceback.format_exc()}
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
