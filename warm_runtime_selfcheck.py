"""Real GUI validation of optional tool warmup; all data synthetic and local."""
import json
import tempfile
import time
import traceback
from pathlib import Path
from unittest.mock import patch

import webview
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge,html_content
from release_updates import UpdateService
from version_info import APP_VERSION
from benchmarks.tool_runtime_import import rss_bytes

def run(report):
    checks={};metrics={}
    def check(name,value):
        checks[name]=bool(value)
        if not value:raise AssertionError(name)
    def wait(predicate,name,timeout=30):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            try:
                if predicate():return
            except Exception:pass
            time.sleep(.12)
        raise AssertionError(name+" timeout")
    with tempfile.TemporaryDirectory(prefix="ryolume-warmup-qa-") as temp:
        p=Path(temp);ws=p/"workspace";ws.mkdir()
        bridge=Bridge(data_dir=p/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        bridge._updates=UpdateService(APP_VERSION,bridge.data_dir/"updates",fetcher=lambda:[])
        bridge.add_workspace(str(ws))
        w=webview.create_window("RyoLume warmup QA",html=html_content(bridge._config.get("appearance",{}),bridge.data_dir),js_api=bridge,width=1120,height=760,hidden=True,frameless=True,transparent=True)
        bridge._window=w
        def qa():
            try:
                wait(lambda:w.evaluate_js("state?.ready && !$('startupVeil')?.classList.contains('startup-running')"),"boot")
                time.sleep(2.5)
                check("default_no_background_import",getattr(bridge,"_warm_runtime",None) is None and not bridge.warm_runtime_info()["enabled"])
                check("default_checkbox_off",w.evaluate_js("!$('prefWarmTools').checked"))
                metrics["before_rss"]=rss_bytes()
                with patch("desktop_shell.agent_run",side_effect=AssertionError("unexpected model call")) as agent:
                    w.evaluate_js("(()=>{const el=$('prefWarmTools');el.checked=true;el.dispatchEvent(new Event('change'));return true;})()")
                    wait(lambda:bridge.warm_runtime_info()["state"]=="ready","actual tool import",90)
                    wait(lambda:w.evaluate_js("$('warmRuntimeStatus').innerText.includes('已准备')||$('warmRuntimeStatus').innerText.includes('ready')"),"actual UI status")
                    metrics["warmup_ms"]=bridge.warm_runtime_info()["elapsed_ms"]
                    metrics["after_rss"]=rss_bytes()
                    check("preference_persisted",bridge._config["general"]["warm_tool_runtime"] is True)
                    check("prepared_real_dependencies",bridge.warm_runtime_info()["local_only"] and metrics["warmup_ms"]>=0)
                    check("no_task_or_model",not bridge._running and not bridge.list_task_metrics(20).get("tasks") and not agent.called)
                    w.evaluate_js("(()=>{const el=$('prefWarmTools');el.checked=false;el.dispatchEvent(new Event('change'));return true;})()")
                    wait(lambda:bridge._config["general"]["warm_tool_runtime"] is False,"disable")
                    check("disable_keeps_current_cache",bridge.warm_runtime_info()["state"]=="ready")
                    reopened=Bridge(data_dir=p/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
                    check("next_start_no_warmup",not reopened.warm_runtime_info()["enabled"] and reopened.warm_runtime_info()["state"]=="idle")
                status="PASS";extra={}
            except Exception as exc:
                status="FAIL";extra={"error":str(exc),"traceback":traceback.format_exc()}
            finally:
                Path(report).write_text(json.dumps({"status":status,"checks":checks,"metrics":metrics,**extra},ensure_ascii=False,indent=2),encoding="utf8")
                try:w.destroy()
                except Exception:pass
        webview.start(qa,gui="edgechromium",debug=False,private_mode=True)
    result=json.loads(Path(report).read_text("utf8"))
    return 0 if result["status"]=="PASS" else 1

if __name__=="__main__":
    import sys
    raise SystemExit(run(sys.argv[1]))
