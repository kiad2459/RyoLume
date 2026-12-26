"""Isolated real WebView, actual profile disk persistence across process restart."""
import json, sys, time
from pathlib import Path
import webview
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge, html_content, BRAND
from release_updates import UpdateService
from version_info import APP_VERSION
from tray_runtime import WindowsTray

def run(root,scenario,report):
    root=Path(root).resolve()
    marker=root/".synthetic-appearance-qa"
    if scenario=="reopen":
        if not marker.is_file() or marker.read_text("utf8")!="isolated fixture":raise ValueError("Reopen requires prior synthetic QA profile")
    else:
        if root.exists():raise ValueError("Choose fresh non-existing synthetic fixture directory")
        root.mkdir(parents=True);marker.write_text("isolated fixture","utf8")
    class DelayedBridge(Bridge):
        def save_preferences(self,payload):
            if payload.get("appearance") and scenario in ("delayed","native","tray"):time.sleep(.7)
            if payload.get("appearance") and scenario in ("failure","directfailure"):return {"error":"Synthetic write denied"}
            return super().save_preferences(payload)
    bridge=DelayedBridge(data_dir=root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
    bridge._updates=UpdateService(APP_VERSION,bridge.data_dir/"updates",fetcher=lambda:[])
    if scenario!="reopen":bridge.save_preferences({"general":{"close_behavior":"exit"}})
    w=webview.create_window("Isolated appearance QA",html=html_content(bridge._config.get("appearance",{}),bridge.data_dir),js_api=bridge,width=900,height=680,min_size=(700,520),hidden=True,text_select=True,frameless=True,easy_drag=False,transparent=True)
    bridge._window=w;result={}
    def setup():
        bridge._tray=WindowsTray(w.native,bridge,BRAND/"plume.ico",test=True)
        w.native.FormClosing+=bridge._tray.on_closing
    w.events.before_show+=setup
    def wait(pred,seconds=15):
        start=time.monotonic()
        while time.monotonic()-start<seconds:
            if pred():return True
            time.sleep(.1)
        return False
    def qa():
        try:
            assert wait(lambda:w.evaluate_js("!!window.pywebview?.api && state.ready && !!materialDraft"))
            if scenario=="reopen":
                result["rendered"]=w.evaluate_js("[materialDraft.material,materialDraft.glass_blur,materialDraft.glass_refraction,materialDraft.glass_scope]")
                return
            w.evaluate_js("openSettings('appearance');true")
            if scenario=="directfailure":
                w.evaluate_js("savePrefs({appearance:{theme:'dark'}},true);true")
            else:w.evaluate_js("""for(const [id,v] of [['materialSlider',17],['glassBlur',37],['glassRefraction',61],['glassScope','uniform']]){$(id).value=v;$(id).dispatchEvent(new Event('input',{bubbles:true}));}true""")
            result["draft"]=w.evaluate_js("[materialDraft.material,materialDraft.glass_blur,materialDraft.glass_refraction,materialDraft.glass_scope]")
            if scenario in ("delayed","native","tray"):
                w.evaluate_js("""$('glassBlur').dispatchEvent(new Event('change',{bubbles:true}));$('glassBlur').value=44;$('glassBlur').dispatchEvent(new Event('input',{bubbles:true}));true""")
            if scenario=="saved":
                w.evaluate_js("$('appearanceApply').click();true")
                assert wait(lambda:bridge._config_store.load()["appearance"]["material"]==17)
            if scenario=="native":
                from System import Action
                w.native.BeginInvoke(Action(w.native.Close))
            elif scenario=="tray":
                from System import Action
                w.native.BeginInvoke(Action(bridge._tray.quit_item.PerformClick))
            elif scenario=="menu":w.evaluate_js("setTimeout(()=>handleMenuAction('exit-app'),10);true")
            else:
                w.evaluate_js("setTimeout(()=>$('winClose').click(),10);true")
            if scenario in ("failure","directfailure"):
                time.sleep(2)
                result["remained_open"]=not w.events.closed.wait(0)
                result["not_saved"]=bridge._config_store.load()["appearance"]["material"]!=17
                if scenario=="directfailure":
                    result["failure_visible"]=w.evaluate_js("pendingDirectAppearance.has('theme') && !closeRequestBusy && $('toast').classList.contains('error') && /暂不关闭|Window kept open/.test($('toast').textContent)")
                    result["not_saved"]=bridge._config_store.load()["appearance"]["theme"]!="dark"
                else:result["failure_visible"]=w.evaluate_js("!!$('appearanceSaveState').textContent.match(/未保存|Not saved/)")
            else:result["closed"]=w.events.closed.wait(20)
        except Exception as e:result["error"]=repr(e)
        finally:
            if not w.events.closed.wait(0):
                try: bridge._tray.exiting=True;w.destroy()
                except Exception:pass
    webview.start(qa,gui="edgechromium",debug=False,private_mode=True)
    ap=bridge._config_store.load()["appearance"]
    result["disk"]=[ap[k] for k in ("material","glass_blur","glass_refraction","glass_scope")]
    Path(report).write_text(json.dumps(result,indent=2),encoding="utf8");print(result,flush=True)
    expected=[17,44 if scenario in ("delayed","native","tray") else 37,61,"uniform"]
    if scenario=="reopen":ok=result.get("rendered")==result["disk"]
    elif scenario in ("failure","directfailure"):ok=result.get("remained_open") and result.get("not_saved") and result.get("failure_visible")
    else:ok=result.get("closed") and result["disk"]==expected
    return 0 if ok and "error" not in result else 1
if __name__=="__main__":raise SystemExit(run(*sys.argv[1:]))
