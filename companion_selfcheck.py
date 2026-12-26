"""Real two-window WebView2 companion check against an isolated profile.
No model, account, private workspace, physical pointer or production profile is used.
"""
import json
import faulthandler
import tempfile
import time
import traceback
from pathlib import Path
from unittest.mock import patch

import webview
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge, html_content
from desktop_companion import native_bounds, bounded_position, move_native
from release_updates import UpdateService
from version_info import APP_VERSION

def run(report):
    faulthandler.enable();faulthandler.dump_traceback_later(55,repeat=False)
    checks={}
    def check(name, condition):
        checks[name]=bool(condition);print(name,checks[name],flush=True)
        Path(report).write_text(json.dumps({"status":"RUNNING","checks":checks},indent=2),encoding="utf8")
        if not condition:raise AssertionError(name)
    def wait(predicate, label, timeout=20):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            try:
                if predicate():return True
            except Exception:pass
            time.sleep(.15)
        raise AssertionError("timeout: "+label)
    with tempfile.TemporaryDirectory(prefix="ryolume-companion-qa-") as temp:
        root=Path(temp);ws=root/"workspace";ws.mkdir()
        bridge=Bridge(data_dir=root/"profile",credential_backend=InMemoryCredentialStore(),seed_bundle=False)
        bridge._updates=UpdateService(APP_VERSION,bridge.data_dir/"updates",fetcher=lambda:[])
        bridge.add_workspace(str(ws))
        window=webview.create_window("LumeGlide companion QA",html=html_content(bridge._config.get("appearance",{}),bridge.data_dir),js_api=bridge,width=1120,height=760,min_size=(700,520),hidden=True,text_select=True,frameless=True,easy_drag=False,transparent=True)
        bridge._window=window
        def qa():
            host=None
            try:
                wait(lambda:window.evaluate_js("!!window.pywebview?.api && state?.ready && !!state.workspace"),"main ready")
                check("optional_initially_disabled",not bridge.companion_info()["enabled"])
                wait(lambda:window.evaluate_js("!$('companionMenuBtn').disabled"),"footer companion enabled")
                window.evaluate_js("$('moreBtn').click();$('companionMenuBtn').click();true")
                wait(lambda:bridge._companion is not None and bridge._companion.window is not None,"footer creates companion")
                check("native_secondary_creation",True)
                host=bridge._companion;child=host.window
                wait(lambda:window.evaluate_js("$('menu-more').hidden && $('companionMenuBtn').getAttribute('aria-checked')==='true'"),"footer state synchronized")
                check("footer_companion_opens_and_marks_enabled",True)
                wait(lambda:host.context is not None,"main draft context synced")
                wait(lambda:child.evaluate_js("!!window.pywebview?.api && !!document.querySelector('#figure')"),"child ready",30)
                check("native_secondary_distinct",native_bounds(child)[0]!=native_bounds(window)[0])
                check("official_placeholder_only",child.evaluate_js("!!document.querySelector('#officialCompanionMark') && !document.querySelector('#eyes')"))
                check("companion_not_duplicate",bridge.set_companion_enabled(True).get("ok") and host.window is child)
                check("transparent_dom",child.evaluate_js("getComputedStyle(document.documentElement).backgroundColor==='rgba(0, 0, 0, 0)' && getComputedStyle(document.body).backgroundColor==='rgba(0, 0, 0, 0)'"))
                wait(lambda:host.native_clear,"native clear composition",10)
                from System import Action
                backing={}
                def read_backing():backing.update(alpha=int(child.native.webview.DefaultBackgroundColor.A),color=str(child.native.BackColor))
                child.native.Invoke(Action(read_backing))
                check("native_clear_backing_applied",host.native_clear and backing=={"alpha":0,"color":"Color [Black]"})
                check("native_configuration_preserves_hwnd",host.child_created_hwnd is not None and host.child_created_hwnd==host.child_configured_hwnd==native_bounds(child)[0])
                import ctypes
                from ctypes import wintypes as W
                style_api=ctypes.WinDLL("user32",use_last_error=True);style_api.GetWindowLongW.argtypes=[W.HWND,ctypes.c_int];style_api.GetWindowLongW.restype=ctypes.c_long
                ex_style=style_api.GetWindowLongW(native_bounds(child)[0],-20)
                check("native_companion_toolwindow_no_taskbar",bool(ex_style&0x80) and not bool(ex_style&0x40000) and bool(ex_style&0x08000000))
                bridge._config["general"]["language"]="en"
                bridge._config["appearance"]["theme"]="dark";bridge._config["appearance"]["accent_color"]="#DC79A4"
                wait(lambda:child.evaluate_js("document.documentElement.lang==='en' && document.getElementById('openMain').textContent==='Open chat' && document.documentElement.dataset.theme==='dark' && document.documentElement.style.getPropertyValue('--accent')==='#DC79A4'"),"English and theme sync")
                check("english_theme_and_accent_synced",True)
                bridge._config["general"]["language"]="zh-CN";bridge._config["appearance"]["theme"]="system";bridge._config["appearance"]["accent_color"]="#6B5BA8"
                wait(lambda:child.evaluate_js("document.documentElement.lang==='zh-CN' && document.getElementById('openMain').textContent==='打开对话'"),"Chinese controls")
                check("chinese_controls_synced",True)
                # Use actual DOM pointer events and timers: native dblclick alone
                # cannot distinguish a possible third click. No physical cursor motion.
                child.evaluate_js("""window.qaPointer=(type,x=30,y=30)=>$('figure').dispatchEvent(new PointerEvent(type,{bubbles:true,pointerId:73,button:0,screenX:x,screenY:y}));window.qaTap=()=>{qaPointer('pointerdown');qaPointer('pointerup')};true""")
                with patch.object(window,"show",wraps=window.show) as shown:
                    check("single_tap_visible_local_feedback",child.evaluate_js("qaTap();root.dataset.gesture==='tap'"))
                    wait(lambda:child.evaluate_js("root.dataset.gesture==='idle'"),"single-tap settles")
                    check("single_tap_does_not_open_main",shown.call_count==0)
                    child.evaluate_js("qaTap();qaTap();$('figure').dispatchEvent(new MouseEvent('dblclick',{bubbles:true,cancelable:true}));true")
                    wait(lambda:shown.call_count==1,"main restored by double click")
                    check("double_click_same_main_window",bridge._companion is host and shown.call_count==1)
                    wait(lambda:child.evaluate_js("root.dataset.gesture==='idle'"),"double-tap settles")
                    check("triple_click_feedback",child.evaluate_js("qaTap();qaTap();qaTap();root.dataset.gesture==='rapid'"))
                    wait(lambda:child.evaluate_js("root.dataset.gesture==='idle' && tapCount===0"),"rapid sequence settles")
                    check("triple_click_never_opens_again",shown.call_count==1)
                    child.evaluate_js("qaTap();qaTap();window.dispatchEvent(new Event('blur'));true")
                    time.sleep(.55)
                    check("blur_cancels_pending_open",shown.call_count==1 and child.evaluate_js("clickTimer===null && tapCount===0 && root.dataset.gesture==='idle'"))
                with patch("desktop_companion.cursor_position",return_value=(100,100)):
                    child.evaluate_js("qaPointer('pointerdown');true")
                    wait(lambda:child.evaluate_js("root.dataset.gesture==='held'"),"hold picks up")
                    check("long_hold_pickup_without_move",host.drag is None)
                    check("dragging_lean_right",child.evaluate_js("qaPointer('pointermove',50,30);root.dataset.gesture==='dragging' && parseFloat(root.style.getPropertyValue('--gesture-tilt'))>0"))
                    check("dragging_lean_left",child.evaluate_js("qaPointer('pointermove',15,30);parseFloat(root.style.getPropertyValue('--gesture-tilt'))<0"))
                    child.evaluate_js("qaPointer('pointerup',15,30);true")
                    wait(lambda:child.evaluate_js("root.dataset.gesture==='idle' && !ending"),"release settles")
                    check("release_settles_and_clears_native_drag",host.drag is None)
                child.evaluate_js("qaPointer('pointerdown');window.dispatchEvent(new Event('blur'));true")
                time.sleep(.5)
                check("cancelled_long_hold_has_no_timer",child.evaluate_js("holdTimer===null && root.dataset.gesture==='idle'"))
                child.evaluate_js("document.getElementById('toggleTop').click();true")
                wait(lambda:not host.prefs["topmost"],"unpin companion")
                check("unpin_actual_control",not host.prefs["topmost"] and not child.on_top)
                child.evaluate_js("document.getElementById('toggleTop').click();true")
                wait(lambda:host.prefs["topmost"],"pin companion")
                check("pin_actual_control",host.prefs["topmost"] and bool(child.on_top))

                check("restricted_bridge",child.evaluate_js("typeof window.pywebview.api.offer_files==='function' && !('run_task' in window.pywebview.api) && !('list_config' in window.pywebview.api)"))
                import base64,io
                from PIL import Image,ImageDraw
                fixture=Image.new("RGBA",(48,64),(0,0,0,0))
                ImageDraw.Draw(fixture).ellipse((6,10,42,54),fill=(110,85,170,200))
                buf=io.BytesIO();fixture.save(buf,"PNG")
                payload=json.dumps(base64.b64encode(buf.getvalue()).decode("ascii"))
                child.evaluate_js("""(()=>{const bytes=Uint8Array.from(atob("""+payload+"""),x=>x.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([bytes],'fixture-avatar.png',{type:'image/png'}));const input=document.querySelector('#iconUpload');input.files=dt.files;input.dispatchEvent(new Event('change',{bubbles:true}));return true})()""")
                wait(lambda:child.evaluate_js("document.querySelector('#companion').classList.contains('custom') && document.querySelector('#customAvatar').getAttribute('href').startsWith('data:image/png;base64,')"),"custom avatar actual upload")
                check("avatar_not_clipped",child.evaluate_js("!document.querySelector('#customAvatar').hasAttribute('clip-path')"))
                ident=host.snapshot()["avatar"]
                with Image.open(io.BytesIO(base64.b64decode(host.avatar(ident).split(",",1)[1]))) as pic:
                    check("avatar_alpha_preserved",pic.getpixel((0,0))[3]==0 and pic.getpixel((24,32))[3]==200)
                check("reset_actual_avatar",host.reset_avatar().get("ok"))
                wait(lambda:child.evaluate_js("!document.querySelector('#companion').classList.contains('custom')"),"reset avatar")
                child.evaluate_js("document.querySelector('#stateAvatars').click();true")
                check("six_configurable_state_rows",child.evaluate_js("!document.querySelector('#statePanel').hidden && document.querySelectorAll('#stateRows .state-row').length===6"))
                child.evaluate_js("$('stateBack').click();$('interactionAvatars').click();true")
                check("five_local_interaction_rows",child.evaluate_js("!$('interactionPanel').hidden && document.querySelectorAll('#interactionRows .state-row').length===5 && $('stateRows').children.length===6"))
                child.evaluate_js("""(()=>{uploadState='gesture:tap';hideMenu();const bytes=Uint8Array.from(atob("""+payload+"""),x=>x.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([bytes],'fixture-tap.png',{type:'image/png'}));const input=$('iconUpload');input.files=dt.files;input.dispatchEvent(new Event('change',{bubbles:true}));return true})()""")
                wait(lambda:host.snapshot()["interaction_avatars"].get("tap"),"local interaction image staged")
                check("interaction_art_not_legacy_pack",not host.snapshot()["custom_states"])
                wait(lambda:child.evaluate_js("!!snap.interaction_avatars?.tap"),"interaction image synced")
                child.evaluate_js("qaTap();true")
                wait(lambda:child.evaluate_js("root.classList.contains('custom')"),"gesture image shown")
                wait(lambda:child.evaluate_js("root.dataset.gesture==='idle' && !root.classList.contains('custom')"),"task image fallback after gesture")
                check("local_interaction_image_roundtrip",host.reset_interaction_avatar("tap").get("ok"))

                child.evaluate_js("""(()=>{uploadState='thinking';hideMenu();const bytes=Uint8Array.from(atob("""+payload+"""),x=>x.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([bytes],'fixture-thinking.png',{type:'image/png'}));const input=document.querySelector('#iconUpload');input.files=dt.files;input.dispatchEvent(new Event('change',{bubbles:true}));return true})()""")
                wait(lambda:host.snapshot().get("custom_states")==["thinking"],"thinking variant staged")
                check("idle_without_state_override_uses_default",not host.snapshot()["avatar"])


                bridge._emit("state","preparing",task_id="qa");bridge._emit("state","waiting_model",task_id="qa")
                wait(lambda:child.evaluate_js("document.querySelector('#companion').dataset.phase==='waiting_model'"),"waiting phase")
                wait(lambda:child.evaluate_js("document.querySelector('#companion').classList.contains('custom')"),"thinking avatar real switch")
                check("thinking_variant_selected",host.snapshot()["avatar_variant"]=="thinking" and host.snapshot()["avatar"]==host.prefs["state_avatars"]["thinking"])

                bridge._emit("delta","SYNTHETIC_PRIVATE_SENTINEL",task_id="qa")
                wait(lambda:child.evaluate_js("document.querySelector('#companion').dataset.phase==='writing'"),"writing phase")
                wait(lambda:child.evaluate_js("!document.querySelector('#companion').classList.contains('custom')"),"working fallback")
                check("other_phase_fallback",host.snapshot()["avatar_variant"]=="working" and not host.snapshot()["avatar"])

                check("private_delta_not_shared",not child.evaluate_js("document.body.innerText.includes('SYNTHETIC_PRIVATE_SENTINEL')"))
                bridge._emit("done","SYNTHETIC_PRIVATE_SENTINEL",task_id="qa",state="complete")
                wait(lambda:child.evaluate_js("document.querySelector('#companion').dataset.phase==='complete'"),"done phase")
                # Actual HWND movement via the restricted bridge; emulate pointer delta
                # without moving the physical user cursor.
                _,(x,y,w,h)=native_bounds(child)
                target=bounded_position(x-100,y-70,w,h)
                if target==(x,y):target=bounded_position(x+100,y+70,w,h)
                with patch("desktop_companion.cursor_position",side_effect=[(100,100),(100+target[0]-x,100+target[1]-y)]):
                    check("native_drag_start",host.drag_start().get("ok"))
                    check("native_drag_move",host.drag_move().get("ok"))
                    check("native_drag_persists",host.drag_end().get("ok"))
                check("actual_native_position",native_bounds(child)[1][:2]==target)
                saved=json.loads(host.prefs_file.read_text(encoding="utf8"))
                check("saved_actual_position",(saved["x"],saved["y"])==target)
                check("lock_blocks_drag",host.toggle_lock()["value"] and not host.drag_start().get("ok"))
                host.toggle_lock()
                # Actual JS FileReader + Python bridge + main attachment parser. The
                # synthetic event contains only this disposable fixture string.
                child.evaluate_js("""(()=>{const dt=new DataTransfer();dt.items.add(new File(['local companion fixture'],'fixture.txt',{type:'text/plain'}));document.querySelector('#companion').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:dt}));return true})()""")
                wait(lambda:window.evaluate_js("activeAttachments().some(a=>a.name==='fixture.txt')"),"main staged attachment",30)
                wait(lambda:(host.snapshot().get("drop_feedback") or {}).get("status")=="accepted","actual parser feedback")
                check("attachment_staged_without_send",len(bridge._attachments)==1 and not bridge._running)
                child.evaluate_js("document.querySelector('#stateAvatars').click();true")
                wait(lambda:child.evaluate_js("!document.querySelectorAll('#stateRows .state-row .reset')[1].disabled"),"state reset enable")
                child.evaluate_js("document.querySelectorAll('#stateRows .state-row .reset')[1].click();true")
                wait(lambda:host.snapshot().get("custom_states")==[],"state reset persisted")
                check("reset_variant_via_actual_ui",not host.prefs["state_avatars"])
                from companion_pack import encode
                # Use synthetic art only. The native save-dialog choice is stubbed
                # to a disposable location; actual file writes and DOM/FileReader
                # import run via the real secondary WebView2 window.
                pack=encode({"default":buf.getvalue(),"idle":buf.getvalue()})
                pack_b64=json.dumps(base64.b64encode(pack).decode("ascii"))
                def choose_pack():
                    child.evaluate_js("""(()=>{document.querySelector('#menu').hidden=false;menuOpen=true;document.querySelector('#packMenu').click();const bytes=Uint8Array.from(atob("""+pack_b64+"""),x=>x.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([bytes],'fixture.lumecompanion',{type:'application/json'}));const input=document.querySelector('#packUpload');input.files=dt.files;input.dispatchEvent(new Event('change',{bubbles:true}));return true})()""")
                prefs_before=host.prefs.copy()
                choose_pack()
                wait(lambda:child.evaluate_js("!document.querySelector('#packConfirm').hidden && document.querySelector('#packName').textContent==='fixture.lumecompanion'"),"pack confirmation")
                check("pack_pending_does_not_modify",host.prefs==prefs_before)
                child.evaluate_js("document.querySelector('#cancelPack').click();true")
                check("pack_cancel_preserves_original",host.prefs==prefs_before and child.evaluate_js("document.querySelector('#packConfirm').hidden"))
                choose_pack()
                child.evaluate_js("document.querySelector('#confirmPack').click();true")
                wait(lambda:host.snapshot()["custom_states"]==["idle"] and bool(host.prefs["avatar"]),"pack imported through actual FileReader")
                check("pack_only_art_attributes_change",all(host.prefs[k]==prefs_before[k] for k in ("x","y","enabled","topmost","locked")))
                check("pack_import_uses_actual_alpha",host.prefs["avatar"]==host.prefs["state_avatars"]["idle"])
                dst=root/"private-fixture.lumecompanion"
                with patch.object(child,"create_file_dialog",return_value=(str(dst),)) as dialog:
                    child.evaluate_js("document.querySelector('#menu').hidden=false;menuOpen=true;document.querySelector('#packMenu').click();document.querySelector('#exportPack').click();true")
                    wait(lambda:dst.is_file() and dst.stat().st_size>0,"actual pack export")
                    wait(lambda:child.evaluate_js("document.querySelector('#status').textContent.includes('形象包已保存')"),"export feedback")
                    check("pack_export_native_save_selection",dialog.call_count==1)
                packed=json.loads(dst.read_text("utf8"))
                check("pack_export_image_only",set(packed)=={"format","version","images"} and set(packed["images"])=={"default","idle"})
                check("pack_no_private_task_or_workspace",not any(v in dst.read_text("utf8") for v in ("SYNTHETIC_PRIVATE_SENTINEL","workspace","topmost","locked","history","credentials")))

                check("no_model_request",not bridge.list_task_metrics(20).get("tasks",[]))
                check("close_companion_only",host.hide().get("ok"))
                wait(lambda:host.window is child and not host.visible and not child.native.Visible,"child hidden")
                check("hidden_pauses_animation_and_polling",child.evaluate_js("document.body.classList.contains('paused') && !companionShown && pollTimer===null"))
                encoded=base64.b64encode(b"disabled drop fixture").decode()
                check("hidden_rejects_file_offer",not host.offer_files([{"name":"disabled.txt","encoded":encoded}]).get("ok"))
                check("main_still_alive",bool(window.evaluate_js("!!document.getElementById('composer')")))
                wait(lambda:window.evaluate_js("$('companionMenuBtn').getAttribute('aria-checked')==='false' && !$('companionMenuBtn').disabled"),"footer tracks hidden companion")
                check("footer_companion_tracks_hide",True)
                window.evaluate_js("$('moreBtn').click();$('companionMenuBtn').click();true")
                wait(lambda:host.visible,"footer re-enables companion")
                check("can_reenable_same_host",bridge._companion is host and host.window is child)
                wait(lambda:host.visible and child.native.Visible and child.evaluate_js("companionShown && !document.body.classList.contains('paused') && pollTimer!==null"),"re-enabled same window ready",25)
                check("reenable_resume_animation_polling",True)
                host.shutdown()
                wait(lambda:host.window is None,"shutdown closes companion")
                check("parent_shutdown_preserves_opt_in",json.loads(host.prefs_file.read_text("utf8"))["enabled"])
                check("pending_disposed_on_shutdown",host.pending is None and host.active_offer is None)

                result={"status":"PASS","checks":checks}
            except Exception as exc:
                result={"status":"FAIL","checks":checks,"error":str(exc),"traceback":traceback.format_exc()}
            finally:
                Path(report).write_text(json.dumps(result,indent=2),encoding="utf8")
                if host:host.shutdown()
                try:window.destroy()
                except Exception:pass
        webview.start(qa,gui="edgechromium",debug=False,private_mode=True)
    faulthandler.cancel_dump_traceback_later()
    result=json.loads(Path(report).read_text(encoding="utf8"))
    print(result["status"], len(result["checks"]))
    return 0 if result["status"]=="PASS" else 1

if __name__=="__main__":
    import sys
    raise SystemExit(run(sys.argv[1]))
