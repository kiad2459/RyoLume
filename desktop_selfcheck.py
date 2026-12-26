"""Real WebView2 interface acceptance. Runs against a temporary data/workspace."""
from __future__ import annotations
import json
import os
from pathlib import Path
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def _scrub_report(report,bridge):
    import re
    paths=[]
    try:paths.append((str(bridge.data_dir),"<TEMP_DATA>"))
    except Exception:pass
    try:paths.extend((str(w),"<TEMP_WORKSPACE>") for w in (bridge._config.get("workspaces") or []))
    except Exception:pass
    # The original and UI-normalized forms can differ only by case on Windows.
    paths=sorted([(p,l) for p,l in paths if p],key=lambda x:-len(x[0]))
    try:home_name=Path.home().name
    except Exception:home_name=""
    def scrub(value):
        if isinstance(value,str):
            for path,label in paths:
                value=re.sub(re.escape(path),label,value,flags=re.I)
            return value.replace(home_name,"<USER>") if home_name else value
        if isinstance(value,list):return [scrub(x) for x in value]
        if isinstance(value,dict):return {k:scrub(v) for k,v in value.items()}
        return value
    return scrub(report)

def _wait(window, expr, timeout=18, label=''):
    end=time.monotonic()+timeout
    last=''
    while time.monotonic()<end:
        try:
            got=window.evaluate_js("(() => { try { return !!("+expr+"); } catch(e) { window.__PLUME_SELF_CHECK_ERROR__=String(e); return false; } })()")
            if got:return True
        except Exception as exc:last=str(exc)
        time.sleep(.12)
    try:
        excerpt=window.evaluate_js("document.body.innerText.slice(0,1200)")
        errs=window.evaluate_js("JSON.stringify(window.__PLUME_JS_ERRORS__||[])+' '+String(window.__PLUME_SELF_CHECK_ERROR__||'')")
    except Exception:excerpt='';errs=''
    if label=="local scope":
        import sys
        stacks=[]
        for tid, frame in sys._current_frames().items():
            if tid==threading.get_ident():continue
            stacks.append([f"{Path(f.filename).name}:{f.lineno}:{f.name}" for f in traceback.extract_stack(frame)[-18:]])
        errs=str(errs)+" | cold tool stacks: "+repr(stacks)
    raise AssertionError("等待界面超时："+(label or expr)+" | "+last+" | "+str(excerpt)+" | "+str(errs))

def _get(window,expr):
    raw=window.evaluate_js("JSON.stringify("+expr+")")
    return json.loads(raw) if raw else None

def _run_selfcheck(window,bridge):
    report_path=Path(os.environ.get("PLUME_WEBVIEW_REPORT") or (Path(os.environ.get("TEMP") or ".")/"plume_webview_full_check.json"))
    stage_path=report_path.with_suffix('.stage')
    def stage(value):
        try:stage_path.write_text(value,encoding="utf-8")
        except OSError:pass
    stage("starting")
    from version_info import APP_VERSION
    checks={};metrics={};server_holder={}
    release_stream=threading.Event(); allow_first_text=threading.Event(); allow_first_text.set()
    def check(name,condition,detail=None):
        checks[name]={"ok":bool(condition)}
        if detail is not None:checks[name]["detail"]=detail
        if not condition:raise AssertionError("检查失败："+name+" "+str(detail or ""))
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def _send(self,status,payload,headers=None):
            raw=json.dumps(payload,ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            for k,v in (headers or {}).items():self.send_header(k,v)
            self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
        def do_GET(self):
            if self.path.endswith("/models"):
                server_holder["models_calls"]=server_holder.get("models_calls",0)+1
                return self._send(200,{"data":[{"id":"ui-test-model","input_modalities":["text","image"],"context_length":16000,"supported_parameters":["tools","max_tokens","stream"]},{"id":"fixture-second"}]})
            self._send(404,{"error":"not found"})
        def do_POST(self):
            try:n=int(self.headers.get("Content-Length","0"));body=json.loads(self.rfile.read(n)) if n else {}
            except Exception:body={}
            server_holder["chat_calls"]=server_holder.get("chat_calls",0)+1
            payload={"id":"ui-chat","object":"chat.completion","created":1,"model":"ui-test-model",
                     "choices":[{"index":0,"message":{"role":"assistant","content":"UI_MODEL_RESPONSE"},"finish_reason":"stop"}],
                     "usage":{"prompt_tokens":12,"completion_tokens":4,"total_tokens":16,"prompt_tokens_details":{"cached_tokens":6}}}
            if server_holder.get("sequence"):
                seq=server_holder["sequence"]
                action,params=seq.pop(0)
                payload["choices"][0].update(finish_reason="tool_calls",message=dict(role="assistant",content=None,tool_calls=[
                    dict(id="call_"+str(len(seq)),type="function",function=dict(name=action,arguments=json.dumps(params)))]))
            elif server_holder.get("exercise"):
                payload["choices"][0]["message"]["content"]="SEQUENCE_OK"
                server_holder["command_runs"]=sum("INLINE_TOOL_OK" in str(m.get("content")) and "EXIT 0" in str(m.get("content"))
                    for m in body.get("messages",[]) if m["role"]=="tool")
            if server_holder.get("workbook") and not payload["choices"][0]["message"].get("tool_calls"):
                valid=any("SHA-256" in str(m.get("content")) for m in body.get("messages",[]) if m.get("role")=="tool")
                server_holder["workbook_verified"]=valid
                payload["choices"][0]["message"]["content"]="三条行程已整理，交通费合计 **286 元**。\n\n我已核对工作簿中的日期、路线和金额。" if valid else "校验未通过"
            if server_holder.get("team"):
                system=body.get("messages",[{}])[0].get("content","")
                role="planner" if "read-only task planner" in system else "reviewer" if "read-only reviewer" in system else "executor"
                server_holder.setdefault("team_roles",[]).append([role,bool(body.get("tools"))])
                payload["choices"][0]["message"]["content"]={"planner":"TEAM_PLAN","executor":"TEAM_EXECUTION","reviewer":"TEAM_REVIEW"}[role]
            if server_holder.get("document"):
                server_holder["outside_selection"]="LINE_PRIVATE" in str(body.get("messages"))
                server_holder["doc_only"]=not body.get("tools") and "FIXTURE_TEXT" in str(body.get("messages"))
                payload["choices"][0]["message"]["content"]="## 文档摘要\n\n这份计划分为两个阶段。\n\n1. **准备**：核对材料。\n2. **提交**：生成文件 \x60report.txt\x60。"
            if server_holder.get("images"):
                text=str(body.get("messages"))
                server_holder["got_image"]=("data:image/png;base64," in text and "image_url" in text and
                    "END_OK" in text and "HIDDEN_RESULT" not in text and "HIDDEN_COLUMN" not in text and
                    not body.get("tools") and "stream_options" not in body)
                payload["choices"][0]["message"]["content"]="图片及表格已读取。"
            if server_holder.get("hold_stream"):
                server_holder["stream_requested"]=body.get("stream") is True and not body.get("tools")
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.end_headers()
                def chunk(delta, finish=None):
                    data=dict(id="ui-stream",object="chat.completion.chunk",model="ui-test-model",created=1,
                              choices=[dict(index=0,delta=delta,finish_reason=finish)])
                    self.wfile.write(("data: "+json.dumps(data)+"\n\n").encode())
                    self.wfile.flush()
                try:
                    chunk(dict(reasoning_content="PRIVATE_REASONING"))
                    if not allow_first_text.wait(10):return
                    chunk(dict(content="**先到的正文**"))
                    if release_stream.wait(12):
                        chunk(dict(content="，随后是结论。"),"stop")
                        self.wfile.write(b"data: [DONE]\n\n")
                except OSError:pass
                return
            if server_holder.get("empty"):
                payload["choices"][0]["message"]["content"]=" "
            self._send(200,payload)
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base="http://127.0.0.1:"+str(server.server_port)+"/v1"
    try:
        _wait(window,"window.pywebview && document.getElementById('versionFoot').textContent==='"+APP_VERSION+"' && document.getElementById('sidebarWorkspace').textContent.trim()!=='选择工作区'",25,"boot")
        _wait(window,"document.getElementById('send').disabled===false",8,"composer ready")
        info=_get(window,"({title:document.title,version:document.getElementById('versionFoot').textContent,tabs:document.querySelectorAll('.settings-tab').length,panels:document.querySelectorAll('.settings-section').length,drag:!!document.querySelector('.pywebview-drag-region'),vector:Array.from(document.images).some(function(i){return (i.src||'').indexOf('data:image/svg+xml')>=0;}),dpr:window.devicePixelRatio,innerWidth:innerWidth,innerHeight:innerHeight})")
        metrics["initial"]=info
        check("window_title",info.get("title")=="LumeGlide",info.get("title"))
        _wait(window,"document.getElementById('startupVeil').hidden",12,"startup ready")
        check("splash_releases_after_initialization",True)
        _wait(window,"$('releaseNoticeDialog').open",4,"version announcement")
        check("release_notice_shows_actual_version",window.evaluate_js("$('releaseNoticeVersion').textContent.includes(state.boot.app_version) && $('releaseNoticeNotes').children.length>0"))
        window.evaluate_js("$('releaseNoticeClose').click();true")
        check("release_notice_close_does_not_suppress",bridge.release_notice() is not None and window.evaluate_js("showReleaseNotice()"))
        window.evaluate_js("$('releaseNoticeDismiss').click();true")
        _wait(window,"!$('releaseNoticeDialog').open",5,"release notice preference")
        check("release_notice_suppressed_this_version",bridge.release_notice() is None and bridge._config_store.load()["dismissed_release_notice"]==APP_VERSION and not window.evaluate_js("showReleaseNotice()"))
        window.evaluate_js("$('announcementQuick').click();true")
        _wait(window,"$('releaseNoticeDialog').open",3,"manual announcement after dismissal")
        check("manual_announcement_after_dismissal",window.evaluate_js("$('releaseNoticeVersion').textContent.includes(state.boot.app_version)"))
        window.evaluate_js("$('releaseNoticeClose').click();true")
        check("startup_signature_has_no_card",window.evaluate_js("getComputedStyle(document.querySelector('.startup-card'),'::before').content==='none'"))
        expected_beta=APP_VERSION.casefold().endswith("beta")
        check("beta_startup_and_sidebar_marks",window.evaluate_js("(()=>{const a=document.querySelector('#startupVeil .beta-badge'),b=document.querySelector('.brand .beta-badge');return !!a && !!b && a.textContent==='Beta' && b.textContent==='Beta' && document.querySelector('#startupVeil').getAttribute('aria-label').includes('Beta') && document.querySelector('.brand').getAttribute('aria-label').includes('Beta')})()")==expected_beta)
        check("beta_sidebar_badge_fits",not expected_beta or window.evaluate_js("(()=>{const a=document.querySelector('.brand'),b=a.querySelector('.beta-badge'),s=a.querySelector('svg'),r=a.getBoundingClientRect();return b.getBoundingClientRect().right<=r.right+1 && s.getBoundingClientRect().right<=b.getBoundingClientRect().left+1 && b.getBoundingClientRect().width>20})()"))
        _wait(window,"!$('updateDot').hidden && $('updateBtn').title.includes('999.0.0')",12,"local release fixture")
        check("update_badge_next_to_settings",window.evaluate_js("$('menu-more').contains($('settingsBtn')) && $('menu-more').contains($('updateBtn')) && $('menu-more').hidden && !$('moreUpdateDot').hidden && !!$('moreBtn').getClientRects().length"))
        check("sidebar_more_three_actions",window.evaluate_js("Array.from($('menu-more').querySelectorAll('.menu-item'),x=>x.id).join(',')==='settingsBtn,companionMenuBtn,updateBtn'"))
        window.evaluate_js("window.__moreRect=$('versionFoot').getBoundingClientRect().toJSON();$('moreBtn').click();true")
        _wait(window,"!$('menu-more').hidden && $('moreBtn').getAttribute('aria-expanded')==='true'",3,"left footer opens")
        time.sleep(.2)
        check("sidebar_more_opens_upward_no_layout_jump",window.evaluate_js("(()=>{const p=$('menu-more').getBoundingClientRect(),b=$('moreBtn').getBoundingClientRect(),v=$('versionFoot').getBoundingClientRect();return p.bottom<=b.top&&p.left>=document.querySelector('#sidebar').getBoundingClientRect().left&&p.right<=document.querySelector('#sidebar').getBoundingClientRect().right&&Math.abs(v.x-window.__moreRect.x)<1&&Math.abs(v.y-window.__moreRect.y)<1})()"))
        check("sidebar_more_keyboard_initial_focus",window.evaluate_js("document.activeElement===$('settingsBtn')"))
        _wait(window,"!$('companionMenuBtn').disabled",5,"native companion menu readiness")
        window.evaluate_js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}));true")
        check("sidebar_more_keyboard_next",window.evaluate_js("document.activeElement===$('companionMenuBtn')"))
        window.evaluate_js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));true")
        check("sidebar_more_keyboard_close",window.evaluate_js("$('menu-more').hidden && $('moreBtn').getAttribute('aria-expanded')==='false' && document.activeElement===$('moreBtn')"))
        _wait(window,"!$(\'updateNudge\').hidden && $(\'updateNudgeText\').textContent.includes(\'999.0.0.01beta\')",5,"proactive update notification")
        check("update_notification_clickable",window.evaluate_js("$(\'updateNudgeOpen\').click();$(\'updateDialog\').open"))
        window.evaluate_js("$(\'updateClose\').click();true")
        check("dual_channel_availability_notification",window.evaluate_js("!$('updateDot').hidden && !$('updateBetaDot').hidden && !$('moreUpdateDot').hidden && !$('moreBetaDot').hidden && $('moreBtn').title.includes('999.0.0.01beta') && $('updateBtn').title.includes('999.0.0.01beta')"))
        window.evaluate_js("$('moreBtn').click();$('updateBtn').click();true")
        check("update_dialog_has_verified_download",window.evaluate_js("$('updateDialog').open && $('updateStatus').textContent.includes('999.0.0') && !$('updateDownload').hidden && $('updateNotes').textContent==='Local update fixture'"))
        check("update_markdown_safely_rendered",window.evaluate_js("(()=>{const old=updateState.notes;updateState.notes='# Changes\\n- **Faster**\\n- Fixed\\n<script>alert(1)</script>';renderUpdate();const n=$('updateNotes'),ok=!!n.querySelector('h1')&&!!n.querySelector('li strong')&&!n.querySelector('script')&&!n.textContent.includes('# Changes')&&!n.textContent.includes('**Faster**');updateState.notes=old;renderUpdate();return ok})()"))
        check("both_update_versions_visible",window.evaluate_js("$('updateStable').textContent.includes('999.0.0') && $('updateBeta').textContent.includes('999.0.0.01beta')"))
        window.evaluate_js("$('updateDownload').click()")
        _wait(window,"!$('updateFolder').hidden && $('updateDownload').hidden && $('updateCancel').hidden",6,"local installer checksum")
        check("update_download_validated",bridge._updates.verified_folder()==bridge.data_dir/"updates")
        check("download_progress_fills_on_verified_completion",window.evaluate_js("$(\'updateProgress\').value===100 && $(\'updatePercent\').textContent===\'100%\' && !$(\'updateTransfer\').hidden"))
        check("update_does_not_execute",bridge._updates.downloaded.read_bytes()==b"test")
        window.evaluate_js("$('updateClose').click()")
        check("update_dialog_closes",window.evaluate_js("!$('updateDialog').open"))
        window.evaluate_js("$('updateBtn').click();$('updateBeta').click();true")
        _wait(window,"!updateBusy && $('updateStatus').textContent.includes('999.0.0.01beta')",8,"beta update channel")
        check("update_beta_channel_opt_in",bridge._config["update_channel"]=="beta" and window.evaluate_js("$('updateBeta').getAttribute('aria-pressed')==='true' && !$('updateDownload').hidden"))
        window.evaluate_js("$('updateStable').click();true")
        _wait(window,"!updateBusy && $('updateStatus').textContent.includes('999.0.0') && !$('updateStatus').textContent.includes('01beta')",8,"stable update channel")
        check("update_stable_channel_reselection",bridge._config["update_channel"]=="stable" and window.evaluate_js("$('updateStable').getAttribute('aria-pressed')==='true'"))
        window.evaluate_js("$('updateClose').click();true")
        error=getattr(bridge,"_startup_center_error",None)
        check("dpi_aware_startup_center",error is not None and max(error)<=2,error)
        draft=_get(window,"(()=>{const c=document.getElementById('composerWrap').getBoundingClientRect(),h=document.querySelector('.welcome h1').getBoundingClientRect(),f=document.querySelector('.runtime-footer').getBoundingClientRect();window.__draftComposer=document.getElementById('composerWrap');return {mode:document.querySelector('main').classList.contains('new-draft'),gap:c.top-h.bottom,space:f.top-c.bottom};})()")
        check("new_draft_welcome_and_composer_centered",draft["mode"] and -2<=draft["gap"]<=50 and draft["space"]>35,draft)
        check("attachment_button_visible",window.evaluate_js("document.getElementById('attach').getBoundingClientRect().width>0"))
        check("attachment_at_left_of_model",window.evaluate_js("(()=>{const a=$('attach').getBoundingClientRect(),b=$('modelChip').getBoundingClientRect();return a.left<b.left && a.right<=b.left})()"))

        class ClipboardFixture:
            def __init__(self):self.text="fixture paste"
            def read(self):return self.text
            def write(self,value):self.text=value;return True
        clipboard=ClipboardFixture();bridge._clipboard=clipboard
        window.evaluate_js("$('input').value='copy this';$('input').dispatchEvent(new Event('input',{bubbles:true}));true")
        window.evaluate_js("(()=>{const i=$('input');i.focus();i.setSelectionRange(0,4);i.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:100,clientY:100}));return true})()")
        _wait(window,"$('textContextMenu').matches(':popover-open')",3,"right click input")
        check("branded_context_menu_icons_shortcuts",window.evaluate_js("$('textContextMenu').querySelectorAll('button svg').length===4 && $('textPaste').querySelector('kbd').textContent==='Ctrl+V'"))
        from System import Action
        native_context=[]
        def read_native_context():
            native_context.append(bool(window.native.webview.CoreWebView2.Settings.AreDefaultContextMenusEnabled))
        window.native.webview.Invoke(Action(read_native_context))
        check("native_browser_context_menu_disabled",native_context==[False])

        check("composer_context_menu_actions",window.evaluate_js("!$('textCopy').disabled && !$('textPaste').disabled && !$('textCut').disabled && !$('textSelectAll').disabled"))
        window.evaluate_js("$('textCopy').click();true")
        _wait(window,"!$('textContextMenu').matches(':popover-open')",3)
        deadline=time.monotonic()+3
        while clipboard.text!="copy" and time.monotonic()<deadline:time.sleep(.03)
        check("context_copy_to_clipboard",clipboard.text=="copy")
        clipboard.text="pasted"
        window.evaluate_js("(()=>{const i=$('input');i.setSelectionRange(0,4);i.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:100,clientY:100}));$('textPaste').click();return true})()")
        _wait(window,"$('input').value==='pasted this'",5,"right click paste")
        check("context_paste_retains_input",True)
        window.evaluate_js("$('input').value='';$('input').dispatchEvent(new Event('input',{bubbles:true}));true")
        bridge._clipboard=None
        window.evaluate_js("addAttachmentFiles([new File(['fixture content'],'fixture.txt',{type:'text/plain'})]); true")
        _wait(window,"document.querySelector('#attachmentList .attachment-name')?.textContent==='fixture.txt'",12,"attachment import")
        check("attachment_chip_visible",window.evaluate_js("!document.getElementById('attachmentList').hidden"))
        window.evaluate_js("document.querySelector('.attachment-remove').click(); true")
        _wait(window,"document.getElementById('attachmentList').hidden",8,"attachment remove")
        check("attachment_removed",window.evaluate_js("activeAttachments().length===0"))
        check("typing_keeps_same_centered_composer",window.evaluate_js("(()=>{const i=document.getElementById('input');i.value='draft check';i.dispatchEvent(new Event('input',{bubbles:true}));const ok=document.querySelector('main').classList.contains('new-draft')&&window.__draftComposer===document.getElementById('composerWrap');i.value='';i.dispatchEvent(new Event('input',{bubbles:true}));return ok})()"))
        check("single_window_svg_ink",window.evaluate_js("document.querySelectorAll('#startupLetters path').length===10 && document.querySelector('#startupPen svg path')!==null && document.querySelector('#startupVeil img')===null && [...document.querySelectorAll('#startupLetters path')].every(p=>Number(p.style.strokeDashoffset)===0)"))
        check("sidebar_inline_vector",window.evaluate_js("document.querySelector('.brand svg path')!==null && document.querySelector('.brand img')===null && getComputedStyle(document.querySelector('.brand svg')).shapeRendering.toLowerCase()==='geometricprecision'"))
        check("personal_assistant_positioning",window.evaluate_js("document.getElementById('titlebarCaption').textContent===''"))
        check("six_settings_sections",info.get("tabs")==6 and info.get("panels")==6,info)
        check("same_handwritten_wordmark",window.evaluate_js("Array.from(document.querySelectorAll('.brand svg path')).filter(p=>!p.closest('.brand-orbit')).map(p=>p.getAttribute('d')).join()===Array.from(document.querySelectorAll('#startupLetters path')).map(p=>p.getAttribute('d')).join()"))
        check("startrack_startup_sidebar",window.evaluate_js("document.querySelectorAll('#startupInk .orbit-flow').length===2 && document.querySelectorAll('#sidebar .brand .orbit-flow').length===2"))
        check("final_e_continuous_orbit_geometry",window.evaluate_js("(()=>{const svg=$('startupInk'),p=brandInkPaths(svg);if(p.length!==12)return false;const end=a=>a.getPointAtLength(a.getTotalLength()),start=a=>a.getPointAtLength(0),near=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y)<.1;return near(end(p[9]),start(p[10]))&&near(end(p[10]),start(p[11]))&&p[11].getPointAtLength(p[11].getTotalLength()).x>p[11].getPointAtLength(0).x})()"))
        window.evaluate_js("(()=>{const svg=document.querySelector('#sidebar .brand svg').cloneNode(true);svg.removeAttribute('id');svg.classList.remove('brand-writing','brand-stamping');svg.style.cssText='position:absolute;left:-600px;top:0;width:424px;height:165px;pointer-events:none';document.body.append(svg);window.__brandInkProbe=svg;window.__brandInkProbeDone=false;animateBrandWordmark(svg,{duration:520}).then(()=>window.__brandInkProbeDone=true);return true})()")
        check("orbit_flow_and_stamp_wait_for_ink",window.evaluate_js("(()=>{const p=window.__brandInkProbe;return p.classList.contains('brand-writing')&&!p.classList.contains('brand-stamping')&&[...p.querySelectorAll('.orbit-flow,.orbit-star')].every(x=>Number(getComputedStyle(x).opacity)===0)})()"))
        _wait(window,"window.__brandInkProbe.classList.contains('brand-stamping')",3,"independent star stamp after writing")
        check("star_stamp_after_continuous_ink",window.evaluate_js("(()=>{const s=window.__brandInkProbe,ps=brandInkPaths(s);return ps.every(p=>Math.abs(parseFloat(getComputedStyle(p).strokeDashoffset))<.05)&&s.querySelector('.orbit-star-main').getAnimations().length>0})()"))
        _wait(window,"window.__brandInkProbeDone && !window.__brandInkProbe.classList.contains('brand-writing')",3,"brand settled")
        check("orbit_lighting_restored_after_stamp",window.evaluate_js("Number(getComputedStyle(window.__brandInkProbe.querySelector('.orbit-flow')).opacity)===1"))
        window.evaluate_js("window.__brandInkProbe.remove();delete window.__brandInkProbe;true")
        check("startrack_infinite_animation",window.evaluate_js("Array.from(document.querySelectorAll('#sidebar .brand .orbit-tone')).length===22 && Array.from(document.querySelectorAll('#sidebar .brand .orbit-tone')).every(e=>getComputedStyle(e).animationIterationCount==='infinite') && Array.from(document.querySelectorAll('#sidebar .brand .orbit-flow')).every(e=>getComputedStyle(e).strokeDasharray==='none')"))
        check("full_access_is_opt_in",window.evaluate_js("!!Array.from(document.getElementById('mode').options).find(o=>o.value==='全机访问') && !Array.from(document.getElementById('prefPermission').options).find(o=>o.value==='全机访问') && document.getElementById('mode').value!=='全机访问'"))
        check("custom_titlebar_drag_region",info.get("drag") is True)
        check("vector_logo",info.get("vector") is True)
        normal_fit=_get(window,"(function(){var c=document.getElementById('composer').getBoundingClientRect(),s=document.getElementById('send').getBoundingClientRect();return {iw:innerWidth,ih:innerHeight,sw:document.documentElement.scrollWidth,composerRight:c.right,sendBottom:s.bottom};})()")
        metrics["normal_window"]=normal_fit
        check("normal_window_fits",normal_fit["sw"]<=normal_fit["iw"]+1 and normal_fit["composerRight"]<=normal_fit["iw"]+1 and normal_fit["sendBottom"]<=normal_fit["ih"]+1,normal_fit)
        check("window_controls_are_svg",window.evaluate_js("document.querySelectorAll('.window-actions button svg').length===3 && document.getElementById('sidebarToggle').querySelector('svg')!==null"))
        window.evaluate_js("document.querySelector('.menu-trigger[data-menu=\"view\"]').click()")
        _wait(window,"!document.getElementById('menu-view').hidden",5,"View menu")
        window.evaluate_js("document.querySelector('#menu-view [data-menu-action=\"appearance\"]').click()")
        _wait(window,"!document.getElementById('settingsView').hidden && !document.querySelector('.settings-section[data-panel=\"appearance\"]').hidden",5,"menu opens appearance")
        check("titlebar_menu_action_is_functional",True)
        window.evaluate_js("Array.from(document.querySelectorAll('.accent-choice')).find(b=>b.dataset.accentChoice==='#2446A8').click();true")
        _wait(window,"state.config.appearance.accent_color==='#2446A8' && document.documentElement.dataset.accent==='#2446A8'",6,"accent setting persists")
        check("accent_contrast_and_startup_sync",window.evaluate_js("(()=>{const r=document.documentElement,c=getComputedStyle(r).getPropertyValue('--accent').trim(),p=getComputedStyle(r).getPropertyValue('--primary').trim();return brandContrast(p,'#FFFFFF')>=4.5 && getComputedStyle($('startupVeil')).color===getComputedStyle(document.querySelector('.beta-badge')).color && c!=='#6B5BA8'})()"))
        check("accent_stored_in_local_profile",bridge._config_store.load()["appearance"]["accent_color"]=="#2446A8")
        window.evaluate_js("Array.from(document.querySelectorAll('.accent-choice')).find(b=>b.dataset.accentChoice==='#6B5BA8').click();true")
        _wait(window,"state.config.appearance.accent_color==='#6B5BA8'",5,"restore default accent")
        stage("personalization")
        check("fresh_default_solid",bridge._config_store.load()["appearance"]["material"]==100 and bridge._config_store.load()["appearance"]["native_acrylic"] is False)
        window.evaluate_js("$('glassDesktop').click();true")
        _wait(window,"state.config.appearance.material===50 && !state.config.appearance.native_acrylic",8,"glass enabled on demand")
        # Settings must be a transparent material, without duplicated chat underneath.
        check("settings_glass_columns_flush",window.evaluate_js("(()=>{const n=document.querySelector('.settingsNav').getBoundingClientRect(),b=$('settingsBody').getBoundingClientRect();return Math.abs(n.right-b.left)<2&&parseFloat(getComputedStyle($('settingsBody')).paddingLeft)<=14})()"))
        check("settings_transparent_shell",_get(window,"getComputedStyle($('settingsView')).backgroundColor")== "rgba(0, 0, 0, 0)" and _get(window,"getComputedStyle($('shell')).visibility")=="hidden")
        glass_card=_get(window,"getComputedStyle(document.querySelector('.settingsShell')).backgroundImage")
        check("settings_reflective_card",glass_card.startswith("linear-gradient"),glass_card)
        check("settings_single_material_no_stacked_alpha",window.evaluate_js("Array.from(document.querySelectorAll('#settingsView .settingsNav,#settingsView .settingsBody,#settingsView .settings-section:not([hidden]) .card')).every(e=>getComputedStyle(e).backgroundColor==='rgba(0, 0, 0, 0)')"))
        check("opacity_linear_settings",_get(window,"(()=>{const saved=materialDraft.material,vals=[0,23,50,77,100].map(v=>{materialDraft.material=v;renderMaterial(materialDraft,materialImages);return Number(getComputedStyle(document.documentElement).getPropertyValue('--material-alpha'))});materialDraft.material=saved;renderMaterial(materialDraft,materialImages);return JSON.stringify(vals)===JSON.stringify([0,.23,.5,.77,1])})()"))
        check("blur_linear_independent",_get(window,"(()=>{const old=materialDraft.glass_blur;let a=[0,25,50,75,100].map(v=>{materialDraft.glass_blur=v;renderMaterial(materialDraft,materialImages);return parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--material-blur'))});materialDraft.glass_blur=old;renderMaterial(materialDraft,materialImages);return JSON.stringify(a)===JSON.stringify([0,6,12,18,24])})()"))
        # The real settings page must retain geometry when the material hits 100%.
        check("opacity_stable_layout",window.evaluate_js("(()=>{const saved=materialDraft.material;let a=[0,63,100,63].map(v=>{materialDraft.material=v;renderMaterial(materialDraft,materialImages);let r=$('panel-appearance').getBoundingClientRect();return [Math.round(r.left),Math.round(r.width),document.documentElement.dataset.wallpaper]});materialDraft.material=saved;renderMaterial(materialDraft,materialImages);return a.every(x=>JSON.stringify(x)===JSON.stringify(a[0]))})()"))
        check("appearance_save_sticky_right",window.evaluate_js("(()=>{let r=$('appearanceApply').getBoundingClientRect(),s=$('settingsBody').getBoundingClientRect();return r.bottom<=s.bottom+1 && r.top>=s.top && r.right>s.left+s.width/2})()"))
        window.evaluate_js("(()=>{for(const [id,n] of [['materialSlider',63],['glassBlur',100],['glassRefraction',100],['materialSlider',50]]){let e=$(id);e.value=n;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}return true})()")
        _wait(window,"state.config.appearance.material===50 && state.config.appearance.glass_blur===100 && state.config.appearance.glass_refraction===100",8,"completed appearance drag auto-save")
        saved=bridge._config_store.load()["appearance"]
        check("appearance_drag_saved_on_disk",tuple(saved[k] for k in ("material","glass_blur","glass_refraction"))==(50,100,100))
        window.evaluate_js("(()=>{for(const [id,n] of [['glassBlur',50],['glassRefraction',70]]){let e=$(id);e.value=n;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}return true})()")
        _wait(window,"state.config.appearance.glass_blur===50 && state.config.appearance.glass_refraction===70",8)
        check("optical_entry_visible_with_or_without_helper",window.evaluate_js("!$('opticalControls').hidden"))

        # Generated image only; never read a user background or activate a microphone.
        import base64,io
        from PIL import Image
        buf=io.BytesIO();Image.new("RGB",(180,120),(110,49,145)).save(buf,"PNG")
        imported=bridge.import_appearance_image(base64.b64encode(buf.getvalue()).decode())
        check("local_wallpaper_import",bool(imported.get("id") and imported.get("palette")))
        window.evaluate_js("materialDraft.background_mode='global';materialDraft.backgrounds.global="+json.dumps(imported["id"])+";materialImages.global="+json.dumps(imported["uri"])+";materialDraft.material=25;renderAppearanceControls();true")
        check("continuous_glass_midpoint",_get(window,"Number(getComputedStyle(document.documentElement).getPropertyValue('--material-alpha'))")==.25)
        check("real_preview_refraction",_get(window,"Number($('ryoDisplacement').getAttribute('scale'))")>0)
        window.evaluate_js("$('materialSlider').value='57';$('materialSlider').dispatchEvent(new Event('input',{bubbles:true}));true")
        check("continuous_glass_non_discrete",_get(window,"Number(getComputedStyle(document.documentElement).getPropertyValue('--material-alpha'))")==.57)
        window.evaluate_js("$('glassBlur').value='0';$('glassBlur').dispatchEvent(new Event('input',{bubbles:true}));true")
        check("independent_blur_zero",_get(window,"parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--material-blur'))")==0)
        window.evaluate_js("$('glassBlur').value='100';$('glassBlur').dispatchEvent(new Event('input',{bubbles:true}));true")
        check("independent_blur_adjustment",_get(window,"parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--material-blur'))")>10)
        window.evaluate_js("$('glassBlur').value='50';$('glassBlur').dispatchEvent(new Event('input',{bubbles:true}));true")
        check("refraction_reduces_continuously",0<_get(window,"Number($('ryoDisplacement').getAttribute('scale'))")<18)
        window.evaluate_js("$('nickname').value='测试称呼';$('nickname').dispatchEvent(new Event('input'));$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.material===57 && state.config.appearance.nickname==='测试称呼'",6)
        check("material_preferences_saved",bridge._config_store.load()["appearance"]["backgrounds"]["global"]==imported["id"])
        # Exercise a synthetic user-selected local theme file through the real file input.
        fixture_theme={"format":"ryolume-theme-v1","name":"UI test","accent_color":"#E889AD","signature":{"viewbox":[0,0,100,60],"stroke":4,"paths":["M4 48 Q20 3 48 40 L92 18","M3 55 H96"]}}
        window.evaluate_js("(()=>{const f=$('themePresetFile'),d=new DataTransfer();d.items.add(new File(["+json.dumps(json.dumps(fixture_theme))+"],'fixture.ryolume-theme.json',{type:'application/json'}));f.files=d.files;f.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
        _wait(window,"!!materialDraft.signature_id && !!document.querySelector('#sidebar .personal-signature path')",8,"private signature preview")
        check("signature_settings_preview",window.evaluate_js("$('signaturePreviewInk').querySelector('path').getAttribute('d')==='M4 48 Q20 3 48 40 L92 18'"))
        check("signature_svg_rendered_locally",_get(window,"document.querySelector('#sidebar .personal-signature path').getAttribute('d')==='M4 48 Q20 3 48 40 L92 18'"))
        check("signature_original_rail_only",window.evaluate_js("""(()=>{
          return !$('signatureFlowRow').hidden&&$('signatureFlow').checked&&['#sidebar .personal-signature','#signaturePreviewInk svg'].every(sel=>{
           const svg=document.querySelector(sel),p=svg.querySelectorAll('path'),g=svg.querySelector('linearGradient');
           return p.length===2&&!p[0].hasAttribute('stroke')&&p[1].getAttribute('d')==='M3 55 H96'&&
             g?.querySelectorAll('stop').length===11&&p[1].getAttribute('stroke')==='url(#'+g.id+')'&&
             g.getAttribute('gradientUnits')==='userSpaceOnUse'&&getComputedStyle(p[1]).strokeDasharray==='none';
          });
        })()"""))
        check("signature_ambiguous_tracks_static",window.evaluate_js("""(()=>{
           const probe=document.querySelector('#sidebar .personal-signature').cloneNode(true);
           const paths=probe.querySelectorAll('path');probe.querySelector('defs').remove();
           paths[1].removeAttribute('class');paths[1].removeAttribute('stroke');
           paths[1].parentNode.append(paths[1].cloneNode());
           document.body.append(probe);
           try{
            const two=!applySignatureWave(probe,'preview');probe.querySelectorAll('path')[2].remove();
            paths[1].setAttribute('d','M3 12 H96');const top=!applySignatureWave(probe,'preview');
            paths[1].setAttribute('d','M3 55 H60 L40 53 H96');const retraced=!applySignatureWave(probe,'preview');
            paths[1].remove();return two&&top&&retraced&&!applySignatureWave(probe,'preview')&&!probe.querySelector('defs');
           }finally{probe.remove()}
        })()"""))
        window.evaluate_js("$('signatureFlow').click();true")
        _wait(window,"state.config.appearance.signature_flow===false",6,"save disabled underline wave")
        check("signature_flow_optional",not bridge._config_store.load()["appearance"]["signature_flow"] and window.evaluate_js(
            "getComputedStyle(document.querySelector('#sidebar .signature-tone')).animationName==='none'&&getComputedStyle(document.querySelector('#sidebar .signature-rail')).stroke===getComputedStyle(document.querySelector('#sidebar .personal-signature')).color"))
        window.evaluate_js("$('signatureFlow').click();true")
        _wait(window,"state.config.appearance.signature_flow===true",6,"restore underline wave")
        window.evaluate_js("$('appearanceApply').click();true")
        _wait(window,"!!state.config.appearance.signature_id && state.config.appearance.accent_color==='#E889AD'",6)
        check("private_theme_persists",bridge._config_store.load()["appearance"]["signature_id"]==_get(window,"state.config.appearance.signature_id"))

        check("signature_library_default_example_custom",_get(window,"$('signatureLibrary').querySelectorAll('.signature-card').length===3&&$('signatureLibrary').querySelectorAll('.signature-card-actions').length===1"))
        saved_signature=bridge._config_store.load()["appearance"]["signature_id"]
        window.evaluate_js("$('signatureLibrary').querySelectorAll('.signature-card-main')[0].click();true")
        _wait(window,"state.config.appearance.signature_id==='' && !document.querySelector('#sidebar .personal-signature')",6,"switch built-in default")
        window.evaluate_js("$('signatureLibrary').querySelectorAll('.signature-card-main')[1].click();true")
        _wait(window,"state.config.appearance.signature_id===state.config.appearance.signature_presets[0].id && !!document.querySelector('#sidebar .personal-signature')",6,"switch official example")
        window.evaluate_js("$('signatureLibrary').querySelectorAll('.signature-card-main')[2].click();true")
        _wait(window,"state.config.appearance.signature_id==="+json.dumps(saved_signature)+" && document.querySelector('#sidebar .personal-signature')?.dataset.id==="+json.dumps(saved_signature),6,"restore custom from library")
        check("signature_library_switch_persisted",bridge._config_store.load()["appearance"]["signature_id"]==saved_signature)
        window.evaluate_js("$('appearanceReset').click();$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.background_mode==='default' && state.config.appearance.material===100 && !state.config.appearance.native_acrylic",6)
        check("appearance_reset_default",bridge._config_store.load()["appearance"]["nickname"]=="")
        # Regression: material is independent from the wallpaper slot.
        # Opt in to glass after resetting to the intentionally opaque default.
        window.evaluate_js("$('glassDesktop').click();true")
        _wait(window,"state.config.appearance.material===50",8,"glass enabled after reset")
        window.evaluate_js("materialDraft.native_acrylic=false;$('materialSlider').value='6';$('materialSlider').dispatchEvent(new Event('input',{bubbles:true}));$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.background_mode==='default' && state.config.appearance.material===6",6)
        check("default_canvas_glass_surface",_get(window,"getComputedStyle($('composer'),'::before').maskImage").count("linear-gradient")>=2)
        check("default_canvas_glass_titlebar",_get(window,"getComputedStyle($('titlebar')).backdropFilter")!="none")
        check("default_canvas_glass_footer",_get(window,"getComputedStyle(document.querySelector('#sidebar .sidebar-foot')).borderTopColor") in ("rgba(0, 0, 0, 0)","transparent"))
        _wait(window,"document.documentElement.dataset.nativeGlass==='clear'",6,"native default clear")
        check("native_clear_on_low_opacity",True)
        # Actual helper idle lifecycle; never request or choose a desktop source during self-check.
        if bridge.optical_status().get("available"):
            _wait(window,"!$('opticalControls').hidden && !$('opticalToggle').disabled",8,"optical helper available")
            # No capture source selected: verify visible guidance on the real
            # WebView and recover eligibility without requiring a restart.
            window.evaluate_js("window.__opticalDraftFixture={...materialDraft};materialDraft.material=100;renderAppearanceControls();true")
            check("optical_disable_opacity_hint",_get(window,"$('opticalToggle').disabled&&!$('opticalEligibility').hidden&&$('opticalEligibility').textContent.includes('低于 100%')"))
            window.evaluate_js("materialDraft.material=6;materialDraft.glass_blur=0;materialDraft.glass_refraction=0;renderAppearanceControls();true")
            check("optical_disable_zero_strength_hint",_get(window,"$('opticalToggle').disabled&&!$('opticalEligibility').hidden&&$('opticalEligibility').textContent.includes('大于 0%')"))
            window.evaluate_js("materialDraft.glass_refraction=70;materialDraft.background_mode='global';renderAppearanceControls();true")
            check("optical_disable_image_hint",_get(window,"$('opticalToggle').disabled&&!$('opticalEligibility').hidden&&$('opticalEligibility').textContent.includes('默认·桌面')"))
            window.evaluate_js("materialDraft=window.__opticalDraftFixture;delete window.__opticalDraftFixture;renderAppearanceControls();true")
            check("optical_eligible_restores_controls",_get(window,"!$('opticalToggle').disabled&&$('opticalEligibility').hidden"))
            check("optical_startup_default_off_no_grant",_get(window,"$('opticalAuto').disabled && !$('opticalAuto').checked && !opticalState.remembered"))
            check("optical_consent_auto_rejected_without_grant","error" in bridge.optical_auto(True))
            check("recording_demo_disabled_without_a_verified_frame",_get(window,"$('opticalDemo').disabled && $('opticalDemoBadge').hidden") and "error" in bridge.optical_demo(True))
            window.evaluate_js("$('opticalToggle').click();true")
            _wait(window,"opticalState.state==='selecting' && !$('opticalStop').hidden",9,"native helper awaiting user source")
            import ctypes
            from ctypes import wintypes
            h=window.native.Handle.ToInt64();aff=wintypes.DWORD()
            ctypes.windll.user32.GetWindowDisplayAffinity.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
            check("optical_before_picker_no_exclusion",bool(ctypes.windll.user32.GetWindowDisplayAffinity(h,ctypes.byref(aff))) and aff.value==0)
            window.evaluate_js("$('opticalStop').click();true")
            _wait(window,"opticalState.state==='idle' && $('opticalStop').hidden",12,"native helper stops without selection")
            check("optical_real_helper_idle_stop",bridge.optical_status()["state"]=="idle" and bool(ctypes.windll.user32.GetWindowDisplayAffinity(h,ctypes.byref(aff))) and aff.value==0)

        window.evaluate_js("materialDraft.material=52;materialDraft.glass_blur=80;materialDraft.native_acrylic=true;renderAppearanceControls();true")
        _wait(window,"['acrylic','clear'].includes(document.documentElement.dataset.nativeGlass)",6)
        time.sleep(.2)
        system_glass=_get(window,"document.documentElement.dataset.nativeGlass")
        check("native_acrylic_or_clear_fallback",system_glass in ["acrylic","clear"],system_glass)
        window.evaluate_js("$('pureDesktop').click();$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.material===0 && state.config.appearance.glass_blur===0 && state.config.appearance.glass_refraction===0 && !state.config.appearance.native_acrylic",6)
        _wait(window,"document.documentElement.dataset.nativeGlass==='clear'",6)
        check("native_clear_after_acrylic",True)
        check("pure_desktop_preset",_get(window,"document.documentElement.dataset.wallpaper==='desktop' && Number(getComputedStyle(document.documentElement).getPropertyValue('--material-alpha'))===0"))

        window.evaluate_js("$('appearanceReset').click();$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.background_mode==='default' && state.config.appearance.material===100 && !state.config.appearance.native_acrylic",6)

        check("voice_control_present_without_recording",_get(window,"$('voiceInput').getAttribute('aria-pressed')")== "false")
        check("local_voice_idle",bridge.voice_status()["state"]=="idle")
        window.evaluate_js("document.getElementById('settingsBack').click()")
        _wait(window,"document.getElementById('settingsView').hidden",5)
        window.evaluate_js("openAttachmentCategories();true")
        check("category_includes_video",_get(window,"$('attachmentCategories').innerText.includes('视频关键帧')"))
        check("media_categories_keyboard",window.evaluate_js("""(()=>{
          const el=$('attachmentCategories'),key=k=>document.activeElement.dispatchEvent(
            new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true}));
          const box=el.getBoundingClientRect();
          key('End');const last=document.activeElement===el.lastElementChild;
          key('ArrowDown');const first=document.activeElement===el.firstElementChild;
          key('Escape');
          return first&&last&&el.hidden&&document.activeElement===$('attach')&&box.bottom<=innerHeight+1&&
            box.top>=0&&box.left>=0&&box.right<=innerWidth+1&&$('attachmentPicker').dataset.all.includes('.webm');
        })()"""))
        window.evaluate_js("openAttachmentCategories();true")
        window.evaluate_js("openAttachmentCategories();true")


        window.resize(700,520);time.sleep(.45)
        small=_get(window,"(function(){var s=document.getElementById('send').getBoundingClientRect(),c=document.getElementById('composer').getBoundingClientRect(),t=document.getElementById('titlebar').getBoundingClientRect();return {iw:innerWidth,ih:innerHeight,sw:document.documentElement.scrollWidth,sendBottom:s.bottom,composerRight:c.right,composerBottom:c.bottom,titlebarBottom:t.bottom};})()")
        metrics["small_700x520"]=small
        check("small_700x520_fits",small["sw"]<=small["iw"]+1 and small["sendBottom"]<=small["ih"]+1 and small["composerRight"]<=small["iw"]+1 and small["composerBottom"]<=small["ih"]+1 and small["titlebarBottom"]<=small["ih"]+1,small)
        window.evaluate_js("document.getElementById('settingsBtn').click()")
        _wait(window,"!document.getElementById('settingsView').hidden",5,"settings open")
        sections=["general","providers","permissions","workspaces","appearance","diagnostics"]
        widths={}
        for sec in sections:
            window.evaluate_js("document.querySelector('.settings-tab[data-section]') && document.querySelectorAll('.settings-tab')[0] && null")
            window.evaluate_js("document.querySelector("+json.dumps(".settings-tab[data-section='"+sec+"']")+").click()")
            _wait(window,"document.querySelector('.settings-section[data-panel=\""+sec+"\"]') && !document.querySelector('.settings-section[data-panel=\""+sec+"\"]').hidden",5,"settings "+sec)
            time.sleep(.15)
            m=_get(window,"(function(){var b=document.getElementById('settingsBody'),p=document.querySelector('.settings-section:not([hidden])'),v=document.getElementById('settingsView').getBoundingClientRect();return {sw:b.scrollWidth,cw:b.clientWidth,pw:p.scrollWidth,pc:p.clientWidth,bottom:v.bottom,ih:innerHeight};})()")
            widths[sec]=m
            check("settings_fit_"+sec,m["sw"]<=m["cw"]+2 and m["pw"]<=m["pc"]+2 and m["bottom"]<=m["ih"]+1,m)
        metrics["settings_700x520"]=widths

        # Language, density, sidebar visibility and default workspace live checks.
        def ui_set(element_id,value):
            window.evaluate_js("(function(){var e=document.getElementById("+json.dumps(element_id)+");e.value="+json.dumps(value,ensure_ascii=False)+";e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='general']\").click()")
        _wait(window,"!document.querySelector('.settings-section[data-panel=\"general\"]').hidden",5)
        ui_set("prefLanguage","en")
        _wait(window,"document.documentElement.lang==='en' && document.querySelector('.settings-nav-title').textContent==='Settings' && document.querySelector(\".settings-tab[data-section='general']\").textContent.indexOf('General')>=0",6,"English locale")
        check("english_language_changes_actual_ui",window.evaluate_js("document.documentElement.lang==='en' && document.getElementById('prefLanguage').value==='en' && document.getElementById('prefLanguage').closest('.settingRow').innerText.indexOf('English')>=0"))
        time.sleep(.25)
        cjk=json.loads(window.evaluate_js(r"JSON.stringify((function(){var out=[],w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT),n;while(n=w.nextNode()){var p=n.parentElement;if(!p||p.closest('script,style,textarea,pre,.bubble,.log-entry,.history-item,#convTitle,.path-line,#approvalText,#confirmText,#usageDetailBody'))continue;var t=n.nodeValue.trim();if(/[\u4e00-\u9fff]/.test(t)&&t!==String.fromCodePoint(32440,35874))out.push(t);}return Array.from(new Set(out));})())"))
        metrics["english_untranslated_text_nodes"]=cjk
        check("english_covers_visible_ui_strings",cjk==[],cjk)
        ui_set("prefLanguage","zh-CN")
        _wait(window,"document.documentElement.lang==='zh-CN' && document.querySelector('.settings-nav-title').textContent==='设置' && document.querySelector(\".settings-tab[data-section='general']\").textContent.indexOf('通用')>=0",6,"restore Chinese locale")
        check("language_switches_back_to_chinese",True)
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='appearance']\").click()")
        _wait(window,"!document.querySelector('.settings-section[data-panel=\"appearance\"]').hidden",5)
        before_gap=window.evaluate_js("getComputedStyle(document.querySelector('#chat')).gap")
        ui_set("prefDensity","compact")
        _wait(window,"document.documentElement.dataset.density==='compact'",5,"compact density")
        after_gap=window.evaluate_js("getComputedStyle(document.querySelector('#chat')).gap")
        metrics["density_gap"]={"before":before_gap,"after":after_gap}
        check("density_changes_actual_layout",before_gap!=after_gap)
        ui_set("prefDensity","comfortable")
        _wait(window,"document.documentElement.dataset.density==='comfortable'",5,"comfortable density")
        check("density_persists_to_config",bridge._config["appearance"]["density"]=="comfortable")
        window.evaluate_js("(function(){var e=document.getElementById('prefSidebar');e.checked=false;e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        _wait(window,"document.body.classList.contains('sidebar-hidden')",5,"sidebar checkbox hides sidebar")
        window.evaluate_js("(function(){var e=document.getElementById('prefSidebar');e.checked=true;e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        _wait(window,"!document.body.classList.contains('sidebar-hidden')",5,"sidebar checkbox shows sidebar")
        check("sidebar_setting_changes_layout_and_config",bridge._config["appearance"]["sidebar_visible"] is True)
        window.evaluate_js("document.getElementById('sidebarToggle').click()")
        _wait(window,"document.body.classList.contains('sidebar-hidden')",5,"sidebar hide")
        _wait(window,"$(\'sidebar\').getBoundingClientRect().width<1 && document.body.classList.contains(\'sidebar-settled\')",4,"sidebar transition completes")
        hidden_width=window.evaluate_js("document.getElementById('sidebar').getBoundingClientRect().width")
        check("sidebar_toggle_hides_sidebar",hidden_width<1,hidden_width)
        window.evaluate_js("document.getElementById('sidebarToggle').click()")
        _wait(window,"!document.body.classList.contains('sidebar-hidden')",5,"sidebar show")
        _wait(window,"$(\'sidebar\').getBoundingClientRect().width>100",6,"sidebar expands")
        check("sidebar_transition_and_accessibility",window.evaluate_js("!$(\'sidebar\').inert && !document.body.classList.contains(\'sidebar-hidden\')"))
        check("workspace_entry_removed_from_composer",window.evaluate_js("!document.querySelector('.composer-tools #workspaceBtn') && $('workspaceSidebarBtn').getClientRects().length>0 && !$('workspaceBtn').getClientRects().length"))
        window.evaluate_js("$('sidebarToggle').click();true")
        _wait(window,"document.body.classList.contains('sidebar-hidden') && $('workspaceBtn').getClientRects().length>0",5,"workspace titlebar fallback")
        check("workspace_titlebar_when_sidebar_closed",True)
        _wait(window,"document.body.classList.contains('sidebar-settled')",5,"sidebar collapsed")
        pos=_get(window,"""(()=>{
          const box=e=>e.getBoundingClientRect(),mid=r=>r.top+r.height/2;
          const btn=box($('workspaceBtn')),nav=[...document.querySelectorAll('#titlebar .menubar .menu-trigger')].map(box);
          const brand=box(document.querySelector('.titlebar-brand'));
          return {width:innerWidth,dpi:devicePixelRatio,offset:Math.max(...nav.map(r=>Math.abs(mid(btn)-mid(r)))),
            fits:nav.length===5&&btn.width<=132.1&&btn.left>=nav.at(-1).right-.1&&(!brand.width||brand.left>=btn.right-.1)};
        })()""")
        metrics["workspace_titlebar"]=pos
        check("workspace_centered_on_menu",pos["fits"] and pos["offset"]<=.55,pos)
        check("workspace_label_change_no_layout_jump",window.evaluate_js("""(()=>{
          const name=$('workspaceName'),original=name.textContent,button=$('workspaceBtn'),brand=document.querySelector('.titlebar-brand');
          const snapshot=()=>[button.getBoundingClientRect().width,brand.getBoundingClientRect().left,$('themeQuick').getBoundingClientRect().left];
          try{name.textContent='A';const before=snapshot();name.textContent='Extremely long workspace name that should never move titlebar';const after=snapshot();
          return before.every((n,i)=>Math.abs(n-after[i])<.6)&&(getComputedStyle(name).display==='none'||name.scrollWidth>name.clientWidth)}finally{name.textContent=original}
        })()"""))
        window.resize(1120,760)
        _wait(window,"innerWidth>=900 && getComputedStyle($('workspaceName')).display!=='none'",5,"wide workspace label")
        check("workspace_long_name_truncates_without_title_movement",window.evaluate_js("""(()=>{
          const name=$('workspaceName'),original=name.textContent,button=$('workspaceBtn'),brand=document.querySelector('.titlebar-brand');
          const snapshot=()=>[button.getBoundingClientRect().width,brand.getBoundingClientRect().left,$('themeQuick').getBoundingClientRect().left];
          try{name.textContent='A';const before=snapshot();name.textContent='Extremely long workspace name that should never move titlebar';const after=snapshot();
          return before.every((n,i)=>Math.abs(n-after[i])<.6)&&name.scrollWidth>name.clientWidth}finally{name.textContent=original}
        })()"""))
        window.resize(700,520)
        _wait(window,"innerWidth<=780",5,"restore narrow QA geometry")
        arrow="new DOMMatrix(getComputedStyle($('workspaceBtn').querySelector('.dropdown-chevron')).transform).d"
        _wait(window,arrow+"<-.99",3,"closed top workspace points up")
        window.evaluate_js("$('workspaceBtn').click();true")
        _wait(window,"$('choice').matches(':popover-open') && "+arrow+">.99",3,"open top workspace points down")
        check("workspace_expands_below_titlebar",window.evaluate_js("""$('choice').dataset.opens==='down' &&
          $('choice').getBoundingClientRect().top >= $('workspaceBtn').getBoundingClientRect().bottom &&
          $('choice').getBoundingClientRect().bottom<=innerHeight+1"""))
        window.evaluate_js("$('choice').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));true")
        _wait(window,"!$('choice').matches(':popover-open') && "+arrow+"<-.99",3,"top workspace closed")
        check("workspace_escape_restores_focus",window.evaluate_js("document.activeElement===$('workspaceBtn') && $('workspaceBtn').getAttribute('aria-expanded')==='false'"))
        window.evaluate_js("$('sidebarToggle').click();true")
        _wait(window,"!document.body.classList.contains('sidebar-hidden')",5,"sidebar restored")

        check("sidebar_toggle_shows_sidebar",window.evaluate_js("document.getElementById('sidebar').getBoundingClientRect().width>100"))
        original_ws=bridge._config.get("last_workspace") or bridge._config["workspaces"][0]
        alt_ws=Path(bridge.data_dir)/"workspace-alt";alt_ws.mkdir(exist_ok=True)
        window.evaluate_js("window.switchWorkspace("+json.dumps(str(alt_ws),ensure_ascii=False)+",true); true")
        _wait(window,"document.getElementById('workspaceName').textContent==="+json.dumps(alt_ws.name),8,"switch to alt workspace")
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='general']\").click()")
        _wait(window,"!document.querySelector('.settings-section[data-panel=\"general\"]').hidden",5)
        _wait(window,"document.getElementById('prefDefaultWorkspace').options.length>=2",5,"workspace select options")
        ui_set("prefDefaultWorkspace",original_ws)
        _wait(window,"document.getElementById('workspaceName').textContent.toLowerCase()==="+json.dumps("工作区"),8,"default workspace applies")
        check("default_workspace_setting_switches_actual_workspace",bridge._config["last_workspace"]==original_ws and window.evaluate_js("document.getElementById('workspaceName').textContent.toLowerCase()==="+json.dumps("工作区")))
        metrics["workspace_ui"]={"original":original_ws,"alt":str(alt_ws)}

        # Provider editor using a local mock endpoint (no external network).
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='providers']\").click()")
        _wait(window,"document.querySelector('.settings-tab[data-section=\"providers\"]').classList.contains('active')",5)
        window.evaluate_js("document.getElementById('addProvider').click()")
        _wait(window,"!document.getElementById('providerEditor').hidden",5,"provider editor")
        def set_value(element_id,value):
            window.evaluate_js("(function(){var e=document.getElementById("+json.dumps(element_id)+");e.value="+json.dumps(value,ensure_ascii=False)+";e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        import secrets
        secret="fixture-"+secrets.token_hex(16)
        set_value("pfKind","custom");set_value("pfName","UI Test Provider");set_value("pfBase",base);set_value("pfCred","session");set_value("pfSecret",secret)
        window.evaluate_js("document.getElementById('pfTest').click()")
        _wait(window,"document.getElementById('pfModel').value==='ui-test-model' && document.getElementById('pfMessage').innerText.indexOf('已拉取')>=0",15,"discover models")
        check("provider_probe_is_not_save",not bridge._config["providers"])
        window.evaluate_js("document.getElementById('pfSave').click()")
        _wait(window,"document.getElementById('providerList').innerText.indexOf('UI Test Provider')>=0",8,"provider save")
        _wait(window,"document.getElementById('pfSecret').value===''",5,"secret field clears after save")
        check("secret_not_in_visible_dom",window.evaluate_js("document.body.innerText.indexOf("+json.dumps(secret)+")===-1 && document.getElementById('pfSecret').value===''"))
        caps=_get(window,"({model:document.getElementById('pfModel').value,reasoningDisabled:document.getElementById('pfReasoning').disabled,maxOutDisabled:document.getElementById('pfMaxOut').disabled,caps:document.getElementById('pfCaps').innerText})")
        metrics["provider_capabilities"]=caps
        check("capability_gate_disables_reasoning",caps["reasoningDisabled"] is True and "已禁用" in caps["caps"])
        check("adaptive_output_policy_default",caps["maxOutDisabled"] is True and window.evaluate_js("document.getElementById('pfOutputPolicy').value==='adaptive' && !document.getElementById('pfOutputPolicy').disabled"))
        window.evaluate_js("document.getElementById('pfOutputPolicy').value='fixed';document.getElementById('pfOutputPolicy').dispatchEvent(new Event('change'));true")
        check("capability_gate_allows_output",window.evaluate_js("!document.getElementById('pfMaxOut').disabled"))
        window.evaluate_js("document.getElementById('pfOutputPolicy').value='adaptive';document.getElementById('pfOutputPolicy').dispatchEvent(new Event('change'));true")
        check('first_saved_provider_active',bool(bridge._config['selected_provider']))
        _wait(window,"document.getElementById('modelChipText').textContent==='ui-test-model'",8,"select provider")
        check("provider_card_visible",window.evaluate_js("document.getElementById('providerList').innerText.indexOf('当前')>=0"))
        window.evaluate_js("document.getElementById('settingsBack').click()")
        _wait(window,"document.getElementById('settingsView').hidden",5)

        def capture(name):
            from System import Action
            from System.IO import MemoryStream,File
            from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat as F
            time.sleep(.35)
            stream=MemoryStream()
            tasks=[]
            view=window.native.webview
            def begin():
                tasks.append(view.CoreWebView2.CapturePreviewAsync(F.Png,stream))
            view.Invoke(Action(begin))
            for _ in range(200):
                if tasks[0].IsCompleted:break
                time.sleep(.05)
            tasks[0].Wait(100)
            File.WriteAllBytes(str(report_path.parent/(name+".png")),stream.ToArray())
            stream.Dispose()
        window.resize(1120,760)
        window.show();time.sleep(3)
        window.evaluate_js("document.getElementById('modelChip').click()")
        _wait(window,"document.getElementById('choice').matches(':popover-open')",3,'model list')
        capture("models")
        # Capture actual workspace with synthetic local wallpaper and real glass settings.
        from PIL import ImageDraw
        wallpaper=Image.new("RGB",(1120,760));paint=ImageDraw.Draw(wallpaper)
        for x in range(1120):
            t=x/1119;paint.line((x,0,x,760),fill=(int(35+135*t),int(62+105*t),int(93+90*t)))
        for x,y,r,col in ((240,260,185,(40,115,145)),(780,390,210,(189,146,184)),(990,95,100,(223,181,147))):
            paint.ellipse((x-r,y-r,x+r,y+r),fill=col)
        b=io.BytesIO();wallpaper.save(b,"PNG");wall=bridge.import_appearance_image(base64.b64encode(b.getvalue()).decode())
        window.evaluate_js("dismiss(false);materialDraft.background_mode='global';materialDraft.backgrounds.global="+json.dumps(wall["id"])+";materialImages.global="+json.dumps(wall["uri"])+";materialDraft.material=12;renderAppearanceControls();$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.material===12 && document.documentElement.dataset.wallpaper==='global'",8)
        _wait(window,"!!$('composer').querySelector('.glass-refraction-edge') && !$('composer').querySelector('.glass-refraction-edge').hidden",8)
        check("glass_actual_composer_layer",_get(window,"getComputedStyle($('composer').querySelector('.glass-refraction-edge')).filter").startswith("url("))
        check("glass_soft_edge_vector_mask",_get(window,"getComputedStyle($('composer'),'::before').maskImage").count("linear-gradient")>=2)
        check("glass_tinted_primary",_get(window,"getComputedStyle($('newChat')).backgroundImage").startswith("linear-gradient"))
        check("glass_footer_no_hard_separator",_get(window,"getComputedStyle(document.querySelector('#sidebar .sidebar-foot')).borderTopColor") in ("rgba(0, 0, 0, 0)","transparent"))
        check("glass_titlebar_translucent",_get(window,"getComputedStyle($('titlebar')).backdropFilter")!="none")
        check("global_wallpaper_continuous_canvas","url(" in _get(window,"getComputedStyle(document.body).backgroundImage"))
        check("global_canvas_not_occluded",_get(window,"getComputedStyle($('app')).backgroundColor") in ("rgba(0, 0, 0, 0)","transparent"))
        window.evaluate_js("updateReasoningGlassTone(0);window.__lowGlass=$('composer').style.getPropertyValue('--effort-glass-ink');updateReasoningGlassTone(1);window.__highGlass=$('composer').style.getPropertyValue('--effort-glass-ink');true")
        check("glass_reasoning_tones_contrast",_get(window,"window.__lowGlass!==window.__highGlass && brandContrast(window.__lowGlass,$('composer').style.getPropertyValue('--effort-glass-bg'))>=4.5 && brandContrast(window.__highGlass,$('composer').style.getPropertyValue('--effort-glass-bg'))>=4.5"))
        window.evaluate_js("materialDraft.background_rendering=false;updateRenderPolicy(false,false);true")
        check("foreground_loss_pauses_animation",_get(window,"document.documentElement.dataset.renderPaused==='true'"))
        window.evaluate_js("materialDraft.background_rendering=true;updateRenderPolicy(false,false);true")
        check("background_rendering_user_override",_get(window,"document.documentElement.dataset.renderPaused==='false'"))
        window.evaluate_js("materialDraft.background_rendering=false;updateRenderPolicy(true,false);true")
        check("glass_shadow_continuous",_get(window,"parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--glass-shadow-radius'))")>12)
        capture("liquid-glass-wallpaper")
        window.evaluate_js("materialDraft.material=52;renderAppearanceControls();$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.material===52",8)
        capture("frosted-glass-wallpaper")
        window.evaluate_js("$('appearanceReset').click();$('appearanceApply').click();true")
        _wait(window,"state.config.appearance.background_mode==='default'",6)
        window.evaluate_js("$('modelChip').click()")
        _wait(window,"$('choice').matches(':popover-open')",5)

        window.evaluate_js("document.querySelectorAll('#choice button[role=option]')[1].click()")
        _wait(window,"document.getElementById('modelChipText').innerText.includes('fixture-second')",5)
        window.evaluate_js("document.getElementById('modelChip').click();document.querySelectorAll('#choice button[role=option]')[1].click()")
        _wait(window,"document.getElementById('modelChipText').innerText.includes('ui-test-model')",5)
        check("model_switch",bridge._config["providers"][0]["selected_model"]=="ui-test-model")
        # Preserve earlier unknown-capability gate; then explicitly declare the fixture's adjustable levels.
        cfg=bridge._config_store.load()
        cfg["providers"][0]["model_metadata"]["ui-test-model"]["effort"]={"supported_levels":["low","medium","high"],"default_level":"medium"}
        bridge._save_config(cfg)
        window.evaluate_js("applyConfig("+json.dumps(bridge._config,ensure_ascii=False)+");true")
        _wait(window,"quickCaps.length===3 && !!persistentScope()",8,"fixture adjustable persistent capability")

        _wait(window,"!$('persistentRow').hidden && !$('persistentToggle').disabled",5,"persistent available")
        window.evaluate_js("$('persistentToggle').click();true")
        _wait(window,"$('persistentDialog').open",4,"persistent budget modal")
        window.evaluate_js("$('persistentRequests').value='35';$('persistentConfirm').click();true")
        _wait(window,"!$('persistentDialog').open",4)
        check("persistent_explicit_budget",window.evaluate_js("$('persistentToggle').getAttribute('aria-pressed')==='true' && taskOptions().persistent.max_model_requests===35"))
        window.evaluate_js("$('persistentToggle').click();true")
        check("persistent_disable",window.evaluate_js("$('persistentToggle').getAttribute('aria-pressed')==='false' && !taskOptions().persistent"))
        check("persistent_supported_endpoint_only",window.evaluate_js("Number($('effortSlider').max)===quickCaps.length && quickCaps.length===3 && $('persistentToggle').getBoundingClientRect().width<=33"))
        window.evaluate_js("(()=>{const r=$('effortSlider');r.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));r.value=r.max;r.dispatchEvent(new Event('input',{bubbles:true}));r.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
        check("persistent_last_notch_reuses_confirmed_budget",window.evaluate_js("!$('persistentDialog').open && $('persistentToggle').getAttribute('aria-pressed')==='true' && taskOptions().persistent.max_model_requests===35 && $('quickEffort').value==='high'"))
        window.evaluate_js("chooseEffortIndex(1);true")
        check("persistent_lower_effort_disables",window.evaluate_js("!taskOptions().persistent && $('quickEffort').value==='medium'"))
        set_value("input","Agent draft")
        window.evaluate_js("document.getElementById('manual').click()")
        check("terminal_blank",window.evaluate_js("document.getElementById('input').value===''"))
        window.evaluate_js("document.getElementById('manual').click()")
        check("draft_restored",window.evaluate_js("document.getElementById('input').value==='Agent draft'"))

        window.evaluate_js("""(()=>{
          window.__reviewEvents=[];
          for(const type of ['blur','scroll','resize','focus','pointerdown']){
            window.addEventListener(type,e=>window.__reviewEvents.push([type,e.target.id||e.target.nodeName||'window']),true)
          }
          document.getElementById('modePick').click();return true
        })()""")
        capture("permissions")
        focus_state=_get(window,"({open:$('choice').matches(':popover-open'),option:$('choice').contains(document.activeElement),events:window.__reviewEvents.slice(-10)})")
        check("permission_popup_keeps_focus",focus_state["open"] and focus_state["option"],focus_state)
        check("all_custom_dropdowns",window.evaluate_js("Array.from(document.querySelectorAll('select')).every(s=>s.hidden&&document.getElementById(s.id+'Pick'))"))
        check("permission_selection",window.evaluate_js("document.querySelector('#choice [aria-selected=true]').innerText.includes('逐项审批')"))

        check("permission_order",window.evaluate_js("document.querySelector('#choice').firstChild.textContent.startsWith('只读模式')"))
        window.evaluate_js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'End',bubbles:true}))")
        check("keyboard_end",window.evaluate_js("document.activeElement.textContent.startsWith('全机访问')"))
        window.evaluate_js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
        check("keyboard_focus_restored",window.evaluate_js("document.activeElement.id==='modePick'"))
        check("full_access_warning_visible",window.evaluate_js("(()=>{const s=document.getElementById('mode'),old=s.value;s.value='全机访问';const visible=!document.querySelector('.full-warning').hidden;s.value=old;return visible&&document.querySelector('.full-warning').hidden})()"))
        window.resize(700,520)
        time.sleep(.4)
        check("full_access_label_not_clipped_at_700",window.evaluate_js("(()=>{const s=document.getElementById('mode'),old=s.value;s.value='全机访问';const b=document.getElementById('modePick'),t=b.querySelector('.pick-label'),w=b.querySelector('.full-warning'),p=t.getBoundingClientRect(),q=w.getBoundingClientRect(),send=document.getElementById('send').getBoundingClientRect(),c=document.getElementById('composer').getBoundingClientRect();const good=t.textContent==='全机访问'&&t.scrollWidth<=t.clientWidth+1&&w.clientWidth>=14&&p.right<=q.left+1&&send.right<=c.right+1;s.value=old;return good})()"))
        def hit(id):
            window.evaluate_js("document.getElementById('"+id+"').click()")
        hit("memoryButton")
        _wait(window,"!!document.getElementById('noteAdd')",5,"memory open")
        check("memory_default_off",window.evaluate_js("!document.getElementById('memoryOn').checked"))
        hit("noteAdd")
        set_value("noteText","项目文档使用中文，示例保留原始命令。")
        set_value("noteTags","项目文档")
        hit("kindproject")
        hit("noteSave")
        _wait(window,"!!document.querySelector('#library article b')",5,"saved memory")
        check("confirmed_only",window.evaluate_js("document.querySelector('#library article').innerText.includes('示例保留')"))
        capture("memory")
        hit("liboptions")
        _wait(window,"!!document.getElementById('threshold')",5)
        set_value("threshold","6500")
        hit("saveMemoryOptions")
        _wait(window,"!document.getElementById('library').open && document.getElementById('library').childElementCount===0",5)
        hit("memoryButton")
        _wait(window,"!!document.getElementById('noteAdd')",5)
        hit("liboptions")
        _wait(window,"!!document.getElementById('threshold')",5)
        check("memory_options_persisted",window.evaluate_js("document.getElementById('threshold').value==='6500'"))
        capture("budget")
        hit("libDone")
        # A real local model-protocol request through the UI, no real provider/key.
        set_value("input","请回复 UI 验证")
        window.evaluate_js("document.getElementById('send').click()")
        _wait(window,"document.getElementById('chat').innerText.indexOf('UI_MODEL_RESPONSE')>=0 && document.getElementById('send').disabled===false",25,"UI model task")
        _wait(window,"!document.querySelector('main').classList.contains('new-draft') && document.getElementById('composerWrap').getAnimations().length===0",6,"composer docking")
        dock=_get(window,"(()=>{const c=document.getElementById('composerWrap').getBoundingClientRect(),f=document.querySelector('.runtime-footer').getBoundingClientRect();return {gap:f.top-c.bottom,same:window.__draftComposer===document.getElementById('composerWrap'),welcome:!!document.querySelector('.welcome')};})()")
        check("sent_message_docks_same_composer",dock["same"] and not dock["welcome"] and abs(dock["gap"])<=5,dock)
        check("plain_chat_hides_framework_startup",window.evaluate_js("!document.getElementById('chat').innerText.includes('LangChain Agent 启动') && !document.querySelector('#chat .log-group')"))
        _wait(window,"document.getElementById('history').querySelectorAll('.history-item').length>=1",6,"history after task")
        usage_text=json.loads(window.evaluate_js("JSON.stringify({tokens:document.getElementById('rsTokens').textContent,cache:document.getElementById('rsCache').textContent,model:document.getElementById('modelChipText').textContent,speed:document.getElementById('rsSpeed').textContent,cost:document.getElementById('rsCost').textContent})"))
        metrics["runtime_status_after_model_task"]=usage_text
        check("actual_context_tokens_and_capacity",window.evaluate_js("document.getElementById('rsContext').textContent==='12 / 16K' && document.getElementById('rsContextRing').dataset.tooltip.includes('16,000') && document.getElementById('rsContextRing').dataset.known==='true'"))
        check("cache_ring_reports_actual_progress",window.evaluate_js("document.querySelector('#rsCacheRing .ring-fill').getAttribute('stroke-dasharray')==='50 100' && document.getElementById('rsCacheRing').dataset.tooltip.includes('50.0%')"))
        check("all_status_metrics_visible",window.evaluate_js("[...document.querySelectorAll('#runtimeStatus .rs-item')].every(el=>getComputedStyle(el).display!=='none')"))
        check("runtime_status_reports_reported_usage",usage_text.get("tokens")=="16" and usage_text.get("cache")=="50.0%" and usage_text.get("speed")=="—" and usage_text.get("cost")=="—" and usage_text.get("model")=="ui-test-model",usage_text)
        window.evaluate_js("document.getElementById('statusDetailsBtn').click()")
        _wait(window,"document.getElementById('usageDialog').open",5,"usage detail dialog")
        ud_text=window.evaluate_js("document.getElementById('usageDialog').innerText")
        ud_rect=_get(window,"(function(){var d=document.getElementById('usageDialog'),r=d.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,iw:innerWidth,ih:innerHeight};})()")
        metrics["usage_dialog"]={"excerpt":ud_text[:500],"rect":ud_rect}
        check("usage_detail_dialog_shows_real_values","16" in ud_text and "API 调用" in ud_text and "50.0%" in ud_text and "未知" in ud_text,ud_text[:400])
        check("usage_detail_dialog_fits_window",ud_rect["left"]>=0 and ud_rect["top"]>=0 and ud_rect["right"]<=ud_rect["iw"]+1 and ud_rect["bottom"]<=ud_rect["ih"]+1,ud_rect)
        window.evaluate_js("document.getElementById('usageDialogClose').click()")
        _wait(window,"!document.getElementById('usageDialog').open",5,"close usage details")
        _wait(window,"document.getElementById('renameBtn').disabled===false",5)
        window.evaluate_js("document.getElementById('renameBtn').click()")
        _wait(window,"document.getElementById('renameDialog').open",5,"rename dialog")
        set_value("renameInput","UI 验收对话")
        window.evaluate_js("document.getElementById('renameSubmit').click()")
        _wait(window,"document.getElementById('convTitle').textContent==='UI 验收对话'",8,"rename result")
        check("rename_updates_title",window.evaluate_js("document.getElementById('convTitle').textContent==='UI 验收对话'"))
        window.evaluate_js("document.getElementById('newChat').click()")
        _wait(window,"document.getElementById('convTitle').textContent==='新对话'",5,"new chat")
        set_value("search","UI 验收对话")
        _wait(window,"document.getElementById('history').querySelectorAll('.history-item').length>=1",8,"history search")
        window.evaluate_js("document.querySelector('#history .history-item').click()")
        _wait(window,"document.getElementById('convTitle').textContent==='UI 验收对话' && document.getElementById('chat').innerText.indexOf('UI_MODEL_RESPONSE')>=0",10,"reopen history")
        check("history_search_reopen_preserves_reply",True)

        # Appearance live updates at the smallest window, including font 18 + dark.
        window.evaluate_js("document.getElementById('settingsBtn').click()")
        _wait(window,"!document.getElementById('settingsView').hidden",5)
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='appearance']\").click()")
        _wait(window,"!document.querySelector('.settings-section[data-panel=\"appearance\"]').hidden",5)
        window.evaluate_js("document.querySelector('.theme-choice[data-theme=\"dark\"]').click()")
        _wait(window,"document.documentElement.dataset.theme==='dark'",6,"dark theme")
        set_value("prefFont","18")
        _wait(window,"parseFloat(getComputedStyle(document.body).fontSize)>=17.5 && parseFloat(getComputedStyle(document.body).fontSize)<=18.5",6,"font 18")
        check("theme_dark_and_font18_applied",True)
        dark_widths={}
        for sec in sections:
            window.evaluate_js("document.querySelector("+json.dumps(".settings-tab[data-section='"+sec+"']")+").click()")
            _wait(window,"document.querySelector('.settings-section[data-panel=\""+sec+"\"]') && !document.querySelector('.settings-section[data-panel=\""+sec+"\"]').hidden",5)
            time.sleep(.12)
            m=_get(window,"(function(){var b=document.getElementById('settingsBody'),p=document.querySelector('.settings-section:not([hidden])');return {sw:b.scrollWidth,cw:b.clientWidth,pw:p.scrollWidth,pc:p.clientWidth};})()")
            dark_widths[sec]=m
            check("dark_font18_settings_fit_"+sec,m["sw"]<=m["cw"]+2 and m["pw"]<=m["pc"]+2,m)
        metrics["dark_font18_settings_700x520"]=dark_widths
        window.evaluate_js("document.getElementById('settingsBack').click()")
        _wait(window,"document.getElementById('settingsView').hidden",5)
        window.evaluate_js("(function(){var m=document.getElementById('mode');m.value='严格确认';m.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        window.evaluate_js("document.getElementById('manual').click()")
        time.sleep(3);capture("terminal")
        check("compact_status_visible",window.evaluate_js("document.getElementById('runtimeStatus').getBoundingClientRect().bottom <= innerHeight+1 && document.getElementById('send').getBoundingClientRect().right<=innerWidth"))
        set_value("input","Write-Output 'PLUME_WEBVIEW_OK'")
        window.evaluate_js("document.getElementById('send').click()")
        _wait(window,"!document.getElementById('approval').hidden",10,"terminal approval in composer")
        check("command_intent",window.evaluate_js("document.querySelector('#composer #approvalText').textContent.includes('PLUME_WEBVIEW_OK') && !document.querySelector('dialog[open]')"))
        capture("terminal-approval")
        time.sleep(.2)
        dlg=_get(window,"(function(){var d=document.getElementById('approval'),r=d.getBoundingClientRect(),a=document.getElementById('accept').getBoundingClientRect(),j=document.getElementById('reject').getBoundingClientRect(),t=document.getElementById('approvalText');return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,iw:innerWidth,ih:innerHeight,acceptBottom:a.bottom,rejectBottom:j.bottom,text:t.textContent,textHeight:t.clientHeight,textScroll:t.scrollHeight};})()")
        metrics["approval_700x520_dark_font18"]=dlg
        check("approval_shows_precise_command","PLUME_WEBVIEW_OK" in dlg["text"],dlg["text"][:200])
        check("approval_dialog_fits_700x520_dark_font18",dlg["left"]>=0 and dlg["top"]>=0 and dlg["right"]<=dlg["iw"]+1 and dlg["bottom"]<=dlg["ih"]+1 and dlg["acceptBottom"]<=dlg["ih"]+1 and dlg["rejectBottom"]<=dlg["ih"]+1 and dlg["textHeight"]>40,dlg)
        window.evaluate_js("document.getElementById('accept').click()")
        _wait(window,"document.getElementById('chat').innerText.indexOf('PLUME_WEBVIEW_OK')>=0 && document.getElementById('send').disabled===false",20,"manual task approved")
        check("manual_command_exit_and_output","EXIT 0" in window.evaluate_js("document.getElementById('chat').innerText") and "PLUME_WEBVIEW_OK" in window.evaluate_js("document.getElementById('chat').innerText"))
        check("activity_timeline",bool(window.evaluate_js("document.querySelectorAll('.activity-glyph').length>0")))
        window.evaluate_js("document.getElementById('settingsBtn').click()")
        _wait(window,"!document.getElementById('settingsView').hidden",5)
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='appearance']\").click()")
        _wait(window,"!document.querySelector('.settings-section[data-panel=\"appearance\"]').hidden",5)
        window.evaluate_js("document.querySelector('.theme-choice[data-theme=\"light\"]').click()")
        _wait(window,"document.documentElement.dataset.theme==='light'",5,"light theme")
        set_value("prefFont","14")
        _wait(window,"parseFloat(getComputedStyle(document.body).fontSize)<=14.5",6,"font 14")
        check("appearance_restores_light_font14",True)

        # Permissions & audit panels use real bridge consent records.
        ws=bridge._config.get("last_workspace") or (bridge._config.get("workspaces") or [""])[0]
        with bridge._lock:bridge._consent.grant_execution(ws,"受信任工作区")
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='permissions']\").click()")
        _wait(window,"document.querySelectorAll('#grantsList .grant-item').length>=1",6,"grants listed")
        grant_text=window.evaluate_js("document.getElementById('grantsList').innerText")
        metrics["grant_ui"]=grant_text
        check("grant_list_renders_session_authorization","本地执行权限" in grant_text and "工作区编辑" in grant_text,grant_text[:200])
        window.evaluate_js("document.getElementById('revokeAllGrants').click()")
        _wait(window,"document.querySelectorAll('#grantsList .grant-item').length===0",6,"grants revoked")
        window.evaluate_js("document.getElementById('auditDetails').querySelector('summary').click()")
        _wait(window,"document.querySelectorAll('#auditList .audit-item').length>=1",6,"audit records")
        audit_text=window.evaluate_js("document.getElementById('auditList').innerText")
        check("audit_records_visible","执行 PowerShell 命令" in audit_text,audit_text[:180])
        window.evaluate_js("document.querySelector(\".settings-tab[data-section='diagnostics']\").click()")
        _wait(window,"document.getElementById('diagList').querySelectorAll('dt').length>=8 && document.querySelectorAll('#taskMetricsList .audit-item').length>=2",8,"diagnostics task metrics")
        diag_text=window.evaluate_js("document.getElementById('diagList').innerText")
        task_text=window.evaluate_js("document.getElementById('taskMetricsList').textContent")
        metrics["task_metrics_ui_excerpt"]=task_text[:700]
        check("diagnostics_have_real_environment","配置版本" in diag_text and "凭据后端" in diag_text,diag_text[:200])
        check("task_metrics_panel_has_records","API 1 次" in task_text and "16 tokens" in task_text and "费用未知" in task_text,task_text[:400])
        about=window.evaluate_js("document.getElementById('aboutFacts').textContent")
        metrics["about_facts_excerpt"]=about[:700]
        check("about_identity_license_dependencies_and_no_fake_links","许可证" in about and "MIT" in about and "纸谢" in about and "langchain==1.7.1" in about and "项目主页" in about and "https://github.com/kiad2459/RyoLume" in about and "更新渠道" in about,about[:500])
        check("diagnostics_include_real_build_identity","构建标识" in diag_text and APP_VERSION in diag_text,diag_text[:200])
        all_text=window.evaluate_js("document.body.innerText")
        check("secret_not_in_visible_ui",secret not in all_text)
        window.resize(1120,760);time.sleep(3)
        def click(el):
            window.evaluate_js("document.getElementById('"+el+"').click()")
        click('settingsBack')
        window.evaluate_js("document.querySelector('.menu-trigger[data-menu=tools]').click();true")
        _wait(window,"!$('menu-tools').hidden",3,"Tools menu")
        click('manual')
        capture('usage')
        click('extensions')
        _wait(window,"document.getElementById('extPanel').open",5)
        click('exampleMcp')
        # The real local SDK may cold-import while WebView2 and the optical
        # renderer are alive. Exercise the documented per-server timeout
        # setting; do not change the production default or skip discovery.
        ui_set("mcTimeout","90")
        click('mcSave')
        _wait(window,"document.querySelector('#extPanel section .badge')!==null",5)
        check("mcp_fixture_explicit_timeout",any(v.get("timeout")==90 for v in bridge._hub.servers.values()))
        window.evaluate_js("document.querySelector('#extPanel section .actions button').click()")
        _wait(window,"!document.getElementById('approval').hidden",5)
        mcp_started=time.monotonic()
        click('accept')
        _wait(window,"!!document.querySelector('#extPanel details')",110,'MCP discovery')
        metrics["mcp_discovery_ms"]=round((time.monotonic()-mcp_started)*1000)
        window.evaluate_js("document.querySelector('#extPanel details').open=true")
        check("mcp_tool_schema",window.evaluate_js("document.getElementById('extPanel').innerText.includes('Plain text')"))
        capture('mcp')
        window.evaluate_js("document.querySelector('#extPanel .actions .primary:not(#addMcp)').click()")
        _wait(window,"!document.getElementById('approval').hidden",5)
        click('accept')
        _wait(window,"document.querySelector('#extPanel .badge').textContent==='已启用'",5)
        check("enabled_in_window",bool(bridge._hub.enabled))
        window.evaluate_js("document.querySelector('#extPanel section .actions .primary').click()")
        _wait(window,"document.querySelector('#extPanel .badge').textContent==='已禁用'",5)
        check("disabled_in_window",not bridge._hub.enabled)
        click('extClose')
        click('extensions')
        _wait(window,"document.getElementById('extPanel').open",5)
        check("reopened_extension_list_survives_queued_close",window.evaluate_js("""(()=>{
            const ext=$('extPanel');ext.dispatchEvent(new Event('close'));
            return ext.open&&!!ext.querySelector('nav button')&&!!$('exampleMcp');
        })()"""))
        window.evaluate_js("Array.from(document.querySelectorAll('#extPanel nav button')).find(b=>b.textContent==='Skills').click()")
        _wait(window,"!!document.getElementById('localExtText')",5)
        window.evaluate_js("Array.from(document.querySelectorAll('#extPanel .actions button')).find(b=>b.textContent==='添加示例').click()")
        _wait(window,"document.querySelector('#extPanel section h3')?.textContent==='project-review'",6)
        check("real_skill_import",True)
        window.evaluate_js("document.querySelector('#extPanel header button').click()")
        _wait(window,"!!document.getElementById('addMcp')",5)
        window.evaluate_js("Array.from(document.querySelectorAll('#extPanel nav button')).find(b=>b.textContent==='LumeGlide 插件').click()")
        _wait(window,"!!document.getElementById('localExtText')",5)
        window.evaluate_js("Array.from(document.querySelectorAll('#extPanel .actions button')).find(b=>b.textContent==='添加示例').click()")
        _wait(window,"document.querySelector('#extPanel section h3')?.textContent==='text-tools'",6)
        check("real_plugin_import",True)
        ext_close=window.evaluate_js("document.getElementById('extPanel').close();true")
        check("terminal_in_tools_menu_only",window.evaluate_js("!document.querySelector('.composer-tools #manual') && !!document.querySelector('#menu-tools #manual')"))
        check("quick_effort_between_model_permissions",bool(window.evaluate_js("document.getElementById('modelChip').compareDocumentPosition(document.getElementById('quickEffort')) & Node.DOCUMENT_POSITION_FOLLOWING")))
        check("persona_control_exists",bool(window.evaluate_js("document.getElementById('personaStyle')")))
        check("memory_extension_above_workspace",bool(window.evaluate_js("document.getElementById('extensions').compareDocumentPosition(document.getElementById('workspaceSidebarBtn')) & Node.DOCUMENT_POSITION_FOLLOWING")))
        check("archive_control_exists",bool(window.evaluate_js("document.getElementById('archiveToggle')")))
        check("chat_actions_hidden",bool(window.evaluate_js("getComputedStyle(document.querySelector('.topbar-actions')).display==='none'")))
        check("status_type_coherent",bool(window.evaluate_js("!!document.querySelector('#runtimeStatus .status-pill #rsState') && !document.querySelector('#titlebar .status-pill') && getComputedStyle(document.getElementById('rsState')).color===getComputedStyle(document.querySelector('#runtimeStatus .status-pill')).color")))
        check("single_settings_entry",window.evaluate_js("!document.querySelector('#titlebar #openSettings') && !!document.querySelector('#sidebar #settingsBtn') && !!document.querySelector('#titlebar #themeQuick')"))
        check("confirmation_theme_color",bool(window.evaluate_js("getComputedStyle(document.getElementById('confirmOk')).color===getComputedStyle(document.getElementById('newChat')).color")))
        errors=_get(window,"window.__PLUME_JS_ERRORS__||[]")
        metrics["js_errors"]=errors
        check("no_uncaught_ui_errors",errors==[])
        check("mock_model_called_once",server_holder.get("chat_calls")==1,server_holder)
        # A real sequence with two PowerShell invocations across a write.
        # The intervening change deliberately preserves the existing replay guard.
        click("newChat")
        window.evaluate_js("(()=>{const m=document.getElementById('mode');m.value='低打扰';m.dispatchEvent(new Event('change',{bubbles:true}));})()")
        server_holder["exercise"]=True
        run=("run_command",dict(command="Write-Output 'INLINE_TOOL_OK'"))
        server_holder["sequence"]=[("run_command",dict(command="Get-ChildItem -Path . -File")),run,
                                   ("write_file",dict(path="ui-state.txt",content="ok")),run]
        set_value("input","连续检查临时工作区并验证命令复用")
        first_tool_started=time.monotonic()
        click("send")
        inline="!document.querySelector('#composer #approval').hidden && !document.querySelector('dialog[open]')"
        # On fresh MSI installs Windows may still scan the extracted dependency
        # tree. Preserve the actual approval condition, measure cold latency,
        # and use a bounded startup allowance instead of a flaky 15s deadline.
        _wait(window,inline,90,"local scope")
        metrics["cold_tool_scope_ms"]=round((time.monotonic()-first_tool_started)*1000)
        check("scope_inline",window.evaluate_js("document.getElementById('approvalTitle').textContent.includes('授权')"))
        click("accept")
        _wait(window,inline+" && !document.getElementById('acceptTask').hidden",15,"task scope choice")
        check("task_command_inline",window.evaluate_js("document.getElementById('approvalText').textContent.includes('INLINE_TOOL_OK')"))
        check("same_request_id_is_ignored",window.evaluate_js("""(()=>{
            const e=state.pendingApproval;
            handleEvent({kind:'approval',id:e.id,title:'DUPLICATE',value:'DUPLICATE',task_id:liveTask,conversation:state.conversation.id});
            return state.pendingApproval===e && !document.getElementById('approvalTitle').textContent.includes('DUPLICATE');
        })()"""))
        capture("command-approval")
        click("acceptTask")
        _wait(window,"document.getElementById('chat').innerText.includes('SEQUENCE_OK') && !document.getElementById('send').disabled",25,"approved repeat")
        check("two_real_shell_runs",server_holder.get("command_runs")==2,server_holder.get("command_runs"))
        check("no_residual_review",window.evaluate_js("document.getElementById('approval').hidden && !document.querySelector('dialog[open]')"))
        server_holder["sequence"]=[]
        click("newChat")
        window.evaluate_js("(()=>{const m=document.getElementById('mode');m.value='全机访问';m.dispatchEvent(new Event('change',{bubbles:true}));})()")
        set_value("input","你好")
        click("send")
        _wait(window,"document.getElementById('chat').innerText.includes('SEQUENCE_OK') && !document.getElementById('send').disabled",20,"full greeting")
        check("full_greeting_no_review",window.evaluate_js("reviewedRequests.size===0 && document.getElementById('approval').hidden && !document.querySelector('dialog[open]')"))
        click("newChat")
        server_holder["document"]=True
        window.evaluate_js("addAttachmentFiles([new File(['FIXTURE_TEXT'],'outline.txt',{type:'text/plain'})]); true")
        _wait(window,"document.querySelector('#attachmentList .attachment-name')?.textContent==='outline.txt' && !attachmentBusy",10,"document")
        check("destination_shown",window.evaluate_js("!$('attachmentDestination').hidden && $('attachmentDestination').textContent.includes('ui-test-model')"))
        set_value('input','解析这个')
        capture("attachment-send")
        window.evaluate_js("$('input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));true")
        _wait(window,"document.querySelector('#chat .prose strong')?.textContent==='准备' && !state.running",18,"document answer")
        check("no_duplicate_send",window.evaluate_js("reviewedRequests.size===0 && $('attachmentDestination').hidden && !document.querySelector('dialog[open]')"))
        check("attachment_no_workspace_tools",server_holder.get("doc_only"))
        check("rich_text",window.evaluate_js("document.querySelectorAll('#chat ol li').length===2 && document.querySelector('#chat code').textContent==='report.txt' && !$('chat').innerText.includes('**')"))
        check("html_inert",window.evaluate_js("!answerBubble('<img src=x onerror=alert(1)>').querySelector('img')"))
        capture("document-answer")
        sample="### 方案\n\n> 核对结果\n\n| 项目 | 值 |\n|---|---:|\n| 例 | $x^2$ |\n\n$$\\frac{a}{b}$$\n\n"+chr(96)*3+"python\nprint('** $x$')\n"+chr(96)*3
        rendered=_get(window,"(()=>{const b=answerBubble("+json.dumps(sample)+");return {heading:!!b.querySelector('h3'),math:b.querySelectorAll('math').length,frac:!!b.querySelector('mfrac'),quote:!!b.querySelector('blockquote'),table:b.querySelectorAll('td').length,raw:b.querySelector('pre code')?.textContent,copy:!!b.querySelector('.prose-copy')};})()")
        check("markdown_mathml_copy",rendered==dict(heading=True,math=2,frac=True,quote=True,table=2,raw="print('** $x$')\n",copy=True),rendered)
        untrusted=r"![ignored](https://example.com/private) [unsafe](javascript:bad) <svg onload=alert(1)> $\href{https://example.com/}{x}$"
        check("inert_media_and_math",window.evaluate_js("!answerBubble("+json.dumps(untrusted)+").querySelector('a,img,svg,script,iframe,[href],[src]')"))
        click("newChat")
        server_holder.update(document=False,exercise=False,images=True)
        from test_document_inputs import workbook, picture, encoded
        window.evaluate_js("""(()=>{
          addAttachmentFiles([new File(['cancel me'],'abort.txt')]);
          const shown=!$('cancelReading').hidden;$('cancelReading').click();window.readCancelShown=shown;
        })()""")
        _wait(window,"!attachmentBusy && window.readCancelShown",6,"attachment cancellation")
        check("cancelled_draft_discarded",window.evaluate_js("!activeAttachments().length && $('cancelReading').hidden") and not bridge._reading)
        files=json.dumps([["示意图.png",encoded(picture())],["出行计划.xlsx",encoded(workbook())]])
        window.evaluate_js("""(()=>{
          const data=new DataTransfer();
          for(const [name,b] of """+files+""")data.items.add(new File([Uint8Array.from(atob(b),x=>x.charCodeAt(0))],name));
          document.getElementById('composer').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:data}));
        })()""")
        _wait(window,"!attachmentBusy && activeAttachments().length===2",12,"mixed image and Excel drop")
        check("dropped_workbook_and_image",window.evaluate_js("activeAttachments()[0].width===64 && activeAttachments()[1].unit==='row' && !$('attachmentDestination').hidden"))
        set_value("input","请结合示意图和出行计划，核对表格。")
        capture("multimodal")
        click("send")
        _wait(window,"!state.running && $('chat').innerText.includes('图片及表格已读取')",12,"multimodal answer")
        check("mixed_scoped_image_request",server_holder.get("got_image") and not bridge._attachments)
        stage("local-video")
        window.evaluate_js("""(async()=>{
          const bad=new File(['corrupt'],'damaged.mp4',{type:'video/mp4'});
          const cancel=chooseMediaFiles([bad]);
          window.__canCancelVideo=!$('cancelReading').hidden;
          $('cancelReading').click();await cancel;
          window.__cancelClean=!activeAttachments().length&&!mediaBusy&&!attachmentBusy&&mediaJob===null;
          await chooseMediaFiles([bad]);
          window.__badVideoClean=!activeAttachments().length&&!mediaBusy;
          await chooseMediaFiles([bad,bad]);
          window.__multiVideoClean=!activeAttachments().length&&!mediaBusy;
          window.__videoNegativeDone=true;
        })();true""")
        _wait(window,"window.__videoNegativeDone===true",24,"negative video fixtures")
        check("cancelled_video_is_detached",_get(window,"window.__canCancelVideo&&window.__cancelClean"))
        check("invalid_or_multi_video_rejected",_get(window,"window.__badVideoClean&&window.__multiVideoClean"))
        # A bounded, locally synthesized VP8 file with finite duration and
        # deterministic motion/color; no realtime recording or captureStream
        # timing dependence during Windows Installer/WebView cold startup.
        from video_test_fixture import fixture_webm
        import base64 as _video_b64
        vdata=json.dumps(_video_b64.b64encode(fixture_webm()).decode("ascii"))
        window.evaluate_js("""(async()=>{window.__videoFixture=false;try{
          const bytes=Uint8Array.from(atob("""+vdata+"""),x=>x.charCodeAt(0));
          await chooseMediaFiles([new File([bytes],'synthetic.webm',{type:'video/webm'})]);
          window.__videoFixture=activeAttachments().filter(x=>x.name.includes('synthetic-frame')).length===3;
          if(!window.__videoFixture)window.__videoFixtureError=document.body.innerText.slice(-1000);
        }catch(e){window.__videoFixtureError=String(e)}finally{window.__videoFixtureDone=true}})();true""")
        _wait(window,"window.__videoFixtureDone===true",40,"local video sample")
        check("video_static_frame_extraction",_get(window,"window.__videoFixture"),_get(window,"window.__videoFixtureError||$('attachmentList').innerText"))
        check("sampled_frames_labeled",window.evaluate_js("activeAttachments().every(x=>x.videoFrame&&x.category==='image'&&x.width===160&&x.height===100)&&document.querySelectorAll('#attachmentList .attachment-kind').length===3"))
        from PIL import Image
        import io as _frame_io
        pixels=[]
        for _,item in bridge._attachments.values():
            if item["name"].startswith("synthetic-frame") and item.get("_png"):
                with Image.open(_frame_io.BytesIO(item["_png"])) as img:pixels.append(img.convert("RGB").getpixel((80,50)))
        check("sampled_video_real_distinct_content",len(pixels)==3 and min(sum(abs(x-y) for x,y in zip(a,b)) for i,a in enumerate(pixels) for b in pixels[i+1:])>130,pixels)
        window.evaluate_js("""(async()=>{
          const ids=activeAttachments().map(f=>f.id);
          await chooseMediaFiles([new File(['short'],'sample.mov')]);
          window.__videoSlotOK=JSON.stringify(ids)===JSON.stringify(activeAttachments().map(f=>f.id))&&!mediaBusy;
        })();true""")
        _wait(window,"window.__videoSlotOK===true",6,"video slots")
        check("video_slot_capacity_preflight",True)
        capture("video-frames")
        window.evaluate_js("Promise.all(activeAttachments().map(a=>window.pywebview.api.remove_attachment(state.conversation.id,a.id))).then(()=>{attachmentDrafts.delete(state.conversation.id);renderAttachments();}); true")
        _wait(window,"activeAttachments().length===0",6)

        window.evaluate_js("""(async()=>{
          const batch=mediaJob={controller:new AbortController(),scope:contextId(),cid:state.conversation.id,frames:3,samples:new Set()};
          mediaBusy=true;
          try{
            const ok=await addAttachmentFiles([new File(['local test'],'test.txt'),new File(['not-image'],'wrong.jpg')],batch);
            window.__partialRollback=!ok&&activeAttachments().length===0&&!attachmentBusy;
          }finally{mediaJob=null;mediaBusy=false;renderAttachments()}
        })();true""")
        _wait(window,"window.__partialRollback===true",7,"cancel partial frame import")
        check("partial_attachment_batch_rolled_back",not bridge._attachments and not bridge._reading)
        check("image_no_second_review",window.evaluate_js("!state.pendingApproval && !document.querySelector('dialog[open]')"))
        click("newChat")
        server_holder.update(images=False,document=False,exercise=False,hold_stream=True)
        allow_first_text.clear()
        set_value("input","你好")
        click("send")
        try:
            _wait(window,"state.running && !$('activity').hidden && $('activity').dataset.phase==='waiting_model' && Number($('activity').dataset.elapsed)>=1",8,"waiting activity shown with elapsed timer")
            check("model_thinking_vector_activity_in_chat",window.evaluate_js("!$('activity').hidden && $('activity').parentElement===$('scroll') && !!$('activity').querySelector('svg') && $('activityText').textContent.length>0 && !$('scroll').innerText.includes('PRIVATE_REASONING') && $('activityClock').textContent!=='00:00'"))
            capture("model-thinking")
            allow_first_text.set()
            _wait(window,"!!document.querySelector('#chat .streaming strong') && state.running",7,"first visible text before server release")
            check("text_before_done",server_holder["stream_requested"] and window.evaluate_js(
                "$('chat').innerText.includes('先到的正文') && !$('chat').innerText.includes('PRIVATE_REASONING') && !$('chat').innerText.includes('结论') && !$('activity').hidden && $('activity').dataset.phase==='writing' && !state.pendingApproval"))
            action_layout=_get(window,"""(()=>{
                const a=$('stop').getBoundingClientRect(), m=$('modePick').getBoundingClientRect(), c=$('composer').getBoundingClientRect();
                return {stop:a.width, edge:c.right-a.right, alignment:Math.abs(a.top+a.height/2-m.top-m.height/2),
                        hiddenSend:!$('send').getClientRects().length, effortHidden:!$('quickEffortPick').getClientRects().length}
            })()""")
            check("single_stable_primary_action",action_layout["stop"]>=36 and 0<=action_layout["edge"]<=28 and action_layout["alignment"]<2 and action_layout["hiddenSend"] and action_layout["effortHidden"],action_layout)
            capture("streaming")
        finally:allow_first_text.set();release_stream.set()
        _wait(window,"!state.running && $('chat').innerText.includes('随后是结论')",7,"completion")
        check("stream_one_final_bubble",window.evaluate_js(
            "document.querySelectorAll('#chat .message.agent').length===1 && !document.querySelector('#chat .streaming,#chat .log-group') && !state.lastMetrics.usage_known && state.lastMetrics.first_text_ms>=0 && !!document.querySelector('#chat .copy-answer')"))
        check("completed_action_restores_send",window.evaluate_js("$('send').getBoundingClientRect().width>=36 && !$('stop').getClientRects().length && $('activity').hidden && taskActivityTimer===null"))
        check("stream_no_stale_events",window.evaluate_js("""(()=>{
            const before=$('chat').innerText;
            handleEvent({kind:'delta',value:'stale',task_id:'old',conversation:state.conversation.id});
            return before===$('chat').innerText;
        })()"""))
        server_holder["hold_stream"]=False
        stage("local-stream")
        path=Path(ws)/"ryolume-offline-lines.txt"
        path.write_text("01 Introduction\n02 Render locally\n03 No provider\n04 End\n",encoding="utf8")
        window.evaluate_js("window.__previousAnswer=document.querySelector('#chat .message.agent');true")
        set_value("input","显示工作区「ryolume-offline-lines.txt」第 2 到 3 行")
        click("send")
        _wait(window,"!state.running && state.lastMetrics?.route==='local' && $('chat').innerText.includes('02 Render locally')",9,"local without model")
        check("local_read_no_api",window.evaluate_js("state.lastMetrics.api_calls===0&&!state.pendingApproval&&!$('chat').innerText.includes('04 End')"))
        check("retained_message_node",window.evaluate_js("window.__previousAnswer.isConnected && document.querySelectorAll('#chat .copy-answer').length===2"))
        check("old_log_bodies_lazy",window.evaluate_js("!!document.querySelector('#chat details.log-group')&&!document.querySelector('#chat .log-entry')"))
        window.evaluate_js("document.querySelector('#chat details.log-group').open=true;true")
        _wait(window,"!!document.querySelector('#chat .log-entry')",4,"expand trace")
        check("trace_expands_on_demand",window.evaluate_js("document.querySelector('#chat .log-stack').innerText.includes('read_file')"))
        window.evaluate_js("document.querySelector('#chat details.log-group').open=false;delete window.__previousAnswer;true")
        capture("local-lines")
        stage("local-literal-create")
        click("newChat")
        window.evaluate_js("(()=>{const m=$('mode');m.value='严格确认';m.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
        local_file=Path(ws)/"verified-offline-note.txt"
        set_value("input","在工作区创建文本文件「verified-offline-note.txt」，内容为「无需调用模型」")
        click("send")
        _wait(window,"!!state.pendingApproval && $('approvalText').textContent.includes('verified-offline-note.txt')",9,"local creation approval")
        check("local_exact_approval_before_write",not local_file.exists())
        click("accept")
        _wait(window,"!state.running && state.lastOutcome==='complete' && !!$('chat').querySelector('.result-card')",10,"local verified result")
        check("local_exact_create_no_model",local_file.read_text("utf8")=="无需调用模型" and window.evaluate_js("state.lastMetrics.route==='local' && state.lastMetrics.api_calls===0"))
        check("local_exact_create_card",window.evaluate_js("$('chat').querySelector('.result-card').innerText.includes('verified-offline-note.txt')"))
        click("newChat")
        set_value("input","在工作区创建文本文件「declined-offline-note.txt」，内容为「拒绝写入」")
        click("send")
        _wait(window,"!!state.pendingApproval && $('approvalText').textContent.includes('declined-offline-note.txt')",9,"local creation approval for decline")
        click("reject")
        _wait(window,"!state.running && state.lastOutcome==='cancelled'",9,"local creation declined")
        check("local_exact_decline_no_write",not (Path(ws)/"declined-offline-note.txt").exists() and window.evaluate_js("state.lastMetrics.api_calls===0"))
        stage("local-exact-search")
        click("newChat")
        set_value("input","在工作区文件「ryolume-offline-lines.txt」和「verified-offline-note.txt」中搜索「Render locally」")
        click("send")
        _wait(window,"!state.running && state.lastOutcome==='complete' && $('chat').innerText.includes('ryolume-offline-lines.txt:2')",9,"named literal file search")
        check("local_exact_search_no_api",window.evaluate_js("state.lastMetrics.route==='local' && state.lastMetrics.api_calls===0 && !state.pendingApproval"))
        check("local_exact_search_actual_line",window.evaluate_js("document.querySelector('#chat .message.agent').innerText.includes('1 行匹配') && !document.querySelector('#chat .message.agent').innerText.includes('04 End')"))
        click("newChat")
        window.evaluate_js("""(()=>{const m=$('mode');m.value='严格确认';m.dispatchEvent(new Event('change',{bubbles:true}));return true})()""")
        window.evaluate_js(r"addAttachmentFiles([new File(['LINE_PRIVATE\nFIXTURE_TEXT\nLINE_PRIVATE'],'range.txt',{type:'text/plain'})]);true")
        _wait(window,"!!document.querySelector('.attachment-range')&&!attachmentBusy",6,"range button")
        from System import Action
        view=window.native.webview
        def cdp(method,params):
            tasks=[]
            def begin():tasks.append(view.CoreWebView2.CallDevToolsProtocolMethodAsync(method,json.dumps(params)))
            view.Invoke(Action(begin))
            deadline=time.monotonic()+5
            while not tasks[0].IsCompleted and time.monotonic()<deadline:time.sleep(.03)
            assert tasks[0].IsCompleted and not tasks[0].IsFaulted
            return tasks[0].Result
        window.evaluate_js("""(()=>{window.__trustedRangeEvents=[];for(const t of ['pointerdown','mousedown','click','focus','blur'])window.addEventListener(t,e=>window.__trustedRangeEvents.push([t,e.isTrusted,e.target.id||e.target.className||e.target.tagName]),true);return true})()""")
        _wait(window,"!$('composerWrap').getAnimations().length && (()=>{const b=document.querySelector('.attachment-range'),a=b.getBoundingClientRect();return b.contains(document.elementFromPoint(a.x+a.width/2,a.y+a.height/2))})()",4,"range button hit-testable after new draft transition")
        pt=_get(window,"(()=>{const a=document.querySelector('.attachment-range').getBoundingClientRect();return {x:a.x+a.width/2,y:a.y+a.height/2,visible:document.elementFromPoint(a.x+a.width/2,a.y+a.height/2)?.className}})()")
        metrics['range_click_point']=pt
        assert 'attachment-range' in pt['visible']
        for kind in ('mousePressed','mouseReleased'):
            cdp('Input.dispatchMouseEvent',dict(type=kind,x=pt['x'],y=pt['y'],button='left',clickCount=1))
        metrics['trusted_range_before_wait']=_get(window,"({native:document.hasFocus(),active:document.activeElement?.outerHTML.slice(0,250),events:window.__trustedRangeEvents})")
        window.evaluate_js("renderAttachments();renderAttachments();true")
        try:
            _wait(window,"!$('attachmentRange').hidden && $('attachmentRange').contains(document.activeElement)",4,"range focus after native layout")
        finally:
            metrics['trusted_range_after_wait']=_get(window,"({native:document.hasFocus(),active:document.activeElement?.outerHTML.slice(0,250),events:window.__trustedRangeEvents})")
        assert any(e[0]=='click' and e[1] and 'attachment-range' in e[2] for e in metrics['trusted_range_after_wait']['events'])
        focus_info=_get(window,"""(()=>{const e=$('attachmentRange');return {hidden:e.hidden,active:document.activeElement?.tagName,within:e.contains(document.activeElement),inputs:e.querySelectorAll('input').length};})()""")
        check("range_keyboard_focus",not focus_info["hidden"] and focus_info["within"] and focus_info["inputs"]==2,focus_info)
        window.evaluate_js("""(()=>{const r=$('attachmentRange').querySelectorAll('input');r[0].value=2;r[1].value=2;r[1].dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));return true})()""")
        _wait(window,"$('attachmentRange').hidden&&document.querySelector('.attachment-range')?.textContent.includes('2–2')&&!attachmentBusy",6)
        check("visible_recipient_in_strict_mode",window.evaluate_js("!$('attachmentDestination').hidden && $('attachmentDestination').textContent.includes('ui-test-model')"))
        server_holder.update(document=True)
        set_value('input','请分析这一段')
        click("send")
        _wait(window,"document.querySelector('#chat .prose strong')?.textContent==='准备'&&!state.running",15,"strict send")
        check("strict_selected_lines_only",server_holder.get("doc_only") and not server_holder.get("outside_selection") and window.evaluate_js("reviewedRequests.size===0"))
        server_holder.update(document=False,empty=True)
        click("newChat")
        set_value("input","你好")
        click("send")
        _wait(window,"state.lastOutcome==='failed'&&!state.running",8,"empty body")
        check("empty_response_marks_failure",window.evaluate_js(
            "$('chat').innerText.includes('没有返回可显示的正文')&&!$('chat').innerText.includes('Agent 已结束')"))
        server_holder.update(empty=False,hold_stream=True)
        release_stream.clear()
        click("newChat")
        set_value("input","请回复测试")
        click("send")
        _wait(window,"!!document.querySelector('#chat .streaming strong')&&state.running",8,"stream before stop")
        before=time.perf_counter()
        click("stop")
        try:
            _wait(window,"!state.running&&state.lastOutcome==='cancelled'",3,"stop did not wait for a new frame")
            check("stopped_stream",window.evaluate_js(
                "!document.querySelector('#chat .streaming')&&!$('chat').innerText.includes('先到的正文')&&!$('chat').innerText.includes('PRIVATE_REASONING')"),round((time.perf_counter()-before)*1000))
        finally:release_stream.set()
        server_holder.update(hold_stream=False,exercise=False,workbook=True,sequence=[
            ("create_document",dict(path="三日行程.xlsx",title="三日行程",rows=[
                ["日期","路线","交通费（元）"],["周五","杭州 → 上海",86],["周六","上海 → 苏州",42],["周日","苏州 → 杭州",158]]))])
        click("newChat")
        window.evaluate_js("(()=>{const m=$('mode');m.value='严格确认';m.dispatchEvent(new Event('change',{bubbles:true}));return true;})()")
        set_value("input","整理成 Excel 表格。周五杭州到上海 86 元，周六去苏州 42 元，周日回杭州 158 元。")
        click("send")
        _wait(window,"!!state.pendingApproval&&!$('approval').hidden&&$('approvalText').textContent.includes('三日行程.xlsx')",15,"workbook review")
        check("output_in_composer",window.evaluate_js("!$('accept').hidden && !document.querySelector('dialog[open]')"))
        click("accept")
        _wait(window,"!state.running&&!!$('chat').querySelector('.result-card')",12,"verified file card")
        check("workbook_on_disk",server_holder.get("workbook_verified") and window.evaluate_js("state.lastOutcome==='complete'"))
        window.evaluate_js("$('chat').querySelector('.result-actions button').click();true")
        _wait(window,"$('chat').querySelector('.result-table')?.innerText.includes('苏州')",6,"local preview")
        check("preview_preserves_cells",window.evaluate_js("Array.from(document.querySelectorAll('.result-table tbody tr')).length===3 && document.querySelector('.result-table tbody tr:last-child td:last-child').textContent==='158' && $('chat').querySelector('.result-raw pre').textContent.includes('C=158')"))
        check("workbook_preview_table_and_raw",window.evaluate_js("document.querySelector('.result-table th').scope==='col' && !document.querySelector('.result-raw').open && document.querySelector('.result-table-scroll').tabIndex===0"))
        check("grouped_results_inert_code_and_moves",window.evaluate_js("""(()=>{
          const block=document.createElement('section');
          const files=['main.py','other.py','changed.js','folder/a.txt','folder/b.txt'].map((path,i)=>({path,sha256:'f'.repeat(64),size:17,kind:i<3?'text':'moved'}));
          appendTurn(block,{id:'fixture'},{kind:'agent',value:'ok',files});
          const g=block.querySelector('details');
          if(!g||g.open||g.querySelector('.result-card'))return false;
          g.open=true;g.ontoggle();g.ontoggle();
          return [...g.querySelectorAll('.result-card')].map(c=>c.querySelectorAll('.result-actions button').length).join()==='2,2,2,1,1';
        })()"""))
        capture("verified-workbook")
        _wait(window,"!$('fileSavedToast').hidden && $('fileSavedPath').textContent.includes('三日行程.xlsx')",5,"verified file feedback")
        opened=[]
        bridge._folder_opener=lambda path:opened.append(path)
        window.evaluate_js("$('fileSavedOpen').click();true")
        deadline=time.monotonic()+5
        while not opened and time.monotonic()<deadline:time.sleep(.04)
        check("saved_file_feedback_opens_verified_folder",bool(opened) and Path(opened[0]).is_dir())
        bridge._folder_opener=None
        server_holder.update(workbook=False,hold_stream=False,exercise=False,team=True)
        click("newChat")
        set_value("input","/team 核对测试目标")
        click("send")
        _wait(window,"!state.running && $('chat').innerText.includes('TEAM_REVIEW')",15,"team result")
        check("team_roles_and_budget",server_holder.get("team_roles")==[["planner",False],["executor",True],["reviewer",False]] and window.evaluate_js("state.lastOutcome==='complete' && $('chat').innerText.includes('TEAM_EXECUTION') && !$('chat').querySelector('.bubble.streaming')"))
        capture("team-review")
        server_holder.update(team=False,workbook=False,hold_stream=False,exercise=True,sequence=[("run_command",dict(command="Get-Date"))])
        click("newChat")
        window.evaluate_js("(()=>{const m=$('mode');m.value='全机访问';m.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
        set_value("input","运行命令验证撤销")
        click("send")
        _wait(window,inline,10,"full review")
        check("full_warning_in_review",window.evaluate_js("!!$('reviewScope').querySelector('svg')"))
        if window.evaluate_js("$('approvalTitle').textContent.includes('一次性授权')"):
            click("accept")
        _wait(window,inline+" && $('approvalText').textContent.includes('Get-Date')",10,"pending command")
        window.evaluate_js("openSettings('permissions');true")
        _wait(window,"!$('revokeAllGrants').disabled&&!$('revokeAllGrants').closest('.settings-section').inert",6,"revocation enabled")
        click("revokeAllGrants")
        _wait(window,"!state.running && state.lastOutcome==='cancelled'&&!state.pendingApproval",6,"revocation settled")
        check("revoke_cancels_review",not bridge.list_grants()["grants"] and bridge._approval is None)
        window.evaluate_js("closeSettings();true")
        from test_plan_bridge import FakeAccounts
        class LongAccountLabels(FakeAccounts):
            def registrations(self):
                rows=super().registrations()
                for row in rows:
                    row["label"] += " long-account-visibility-regression@very-long-example.test"
                return rows
            def models(self,pid):
                rows=super().models(pid)
                if pid.startswith("b"):rows.append({"id":"gpt-6.3-astra","label":"GPT-6.3 Astra"})
                return rows
        plan=LongAccountLabels()
        bridge._plan=plan
        window.evaluate_js("openSettings('providers');true")
        click("planLogin")
        _wait(window,"!planBusy && state.providers.filter(p=>p.kind==='chatgpt_plan').length===1",12,"plan fixture login")
        _wait(window,"Array.from(document.querySelectorAll('dialog[open] button')).some(b=>b.textContent==='知道了')",3,"first plan welcome")
        window.evaluate_js("Array.from(document.querySelectorAll('dialog[open] button')).find(b=>b.textContent==='知道了').click();true")
        click("planLogin")
        _wait(window,"!planBusy && state.providers.filter(p=>p.kind==='chatgpt_plan').length===2",12,"second account")
        capture("plan-accounts")
        window.evaluate_js("closeSettings();true")
        click("modelChip")
        _wait(window,"document.querySelector('#choice')?.matches(':popover-open')",4)
        check("model_picker_provider_groups",window.evaluate_js("(()=>{const groups=[...document.querySelectorAll('#choice .choice-group')];return groups.length>=2 && groups.some(g=>g.dataset.title.includes('ChatGPT')&&g.querySelectorAll('button').length>=2) && groups.every(g=>g.getAttribute('role')==='group')})()"))
        window.evaluate_js("document.querySelector('#choice .choice-star').click();true")
        _wait(window,"state.config.favorite_models.length===1 && document.querySelector('#choice .choice-group')?.dataset.title.includes('收藏')",8,"favorite group appears")
        check("favorite_persisted",len(bridge._config_store.load().get("favorite_models",[]))==1)
        check("favorite_svg_alignment",window.evaluate_js("(()=>{const stars=[...document.querySelectorAll('#choice .choice-star')];return stars.length>1 && stars.every(b=>b.querySelector('svg path')&&b.querySelector('svg').getBoundingClientRect().width===20)})()"))
        capture("plan-model-picker")
        window.evaluate_js("document.querySelector('#choice .choice-star').click();true")
        _wait(window,"state.config.favorite_models.length===0 && !document.querySelector('#choice .choice-group')?.dataset.title.includes('收藏')",8,"favorite removed")

        window.evaluate_js("Array.from(document.querySelectorAll('#choice button')).find(b=>b.textContent.includes('Account BBBBBBBB')&&b.textContent.includes('Two')).click();true")
        _wait(window,"currentProvider()?.selected_model==='fixture-b-two' && $('planComposer').hidden",5,"select account B model")
        check("subscription_catalog_switch",bridge._config["selected_provider"]=="plan-"+"b"*32)
        check("subscription_banner_removed_from_composer",window.evaluate_js("$('planComposer').hidden && !!$('planSettingsUsage')"))
        check("subscription_defaults_to_codex",_get(window,"codexDefaultEnabled() && $('codexPick').getAttribute('aria-pressed')==='true'"))
        check("codex_active_chip_hidden",window.evaluate_js("$('codexPick').hidden && getComputedStyle($('codexPick')).display==='none' && $('codexPick').disabled"))
        window.evaluate_js("codexTextModel=codexModelKey();renderCodex();true")
        check("explicit_text_preview_route",_get(window,"!codexDefaultEnabled()"))
        check("text_preview_chip_hidden",_get(window,"$('codexPick').hidden && getComputedStyle($('codexPick')).display==='none' && !$('composer').innerText.includes('文本预览')"))
        click("modelChip")
        _wait(window,"$('choice').matches(':popover-open')",4,"model menu route settings")
        check("codex_settings_accessible_when_chat_only",_get(window,"Array.from($('choice').querySelectorAll('button')).some(b=>b.textContent.includes('Codex 设置')&&b.textContent.includes('当前仅对话'))"))
        window.evaluate_js("dismiss();true")


        check("subscription_model_name_priority",window.evaluate_js("(()=>{const t=$('modelChipText'),b=$('modelChip');return t.textContent==='Two' && t.scrollWidth<=t.clientWidth+1 && b.title.startsWith('Two') && b.title.includes('Account BBBBBBBB') && !t.textContent.includes('@') && !b.title.includes('@') && !document.body.innerText.includes('long-account-visibility-regression')})()"))
        capture("plan-model-visible")
        window.evaluate_js("$('input').value='Preview text';$('input').focus();$('input').setSelectionRange(0,7);$('input').dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:240,clientY:325}));true")
        _wait(window,"$('textContextMenu').matches(':popover-open')",3,"theme menu screenshot")
        capture("custom-context-menu")
        window.evaluate_js("$('textContextMenu').hidePopover();$('input').value='';true")

        click("newChat")
        window.evaluate_js("(()=>{const m=$('mode');m.value='严格确认';m.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
        set_value("input","你好")
        click("send")
        _wait(window,"!state.running && $('chat').innerText.includes('subscription answer')",12,"plan response")
        check("plan_text_response_and_usage",len(plan.calls)==1 and plan.calls[0][1]["model"]=="fixture-b-two" and window.evaluate_js("state.lastOutcome==='complete' && $('rsTokens').textContent==='15'"))
        capture("plan-chat")
        check("plan_unknown_effort_hidden",window.evaluate_js("$('quickEffortPick').classList.contains('unavailable')"))
        click("modelChip")
        window.evaluate_js("Array.from(document.querySelectorAll('#choice button')).find(b=>b.textContent.includes('GPT-6.3 Astra')).click();true")
        _wait(window,"currentProvider()?.selected_model==='gpt-6.3-astra' && !$('quickEffort').disabled",8,"supported subscription effort")
        check("plan_reasoning_effort_choices",window.evaluate_js("Array.from($('quickEffort').options).map(o=>o.value).join(',')==='low,medium,high,xhigh,max'"))
        check("new_subscription_model_defaults_agent",_get(window,"codexDefaultEnabled()"))
        window.evaluate_js("codexTextModel=codexModelKey();renderCodex();true")

        click("newChat")
        if(window.evaluate_js("$('effortInline').dataset.expanded==='true'")):click("quickEffortPick")
        _wait(window,"$('effortInline').dataset.expanded==='false' && getComputedStyle($('effortSliderPanel')).visibility==='hidden'",5,"collapsed effort")
        check("collapsed_effort_pauses_animation",window.evaluate_js("$('effortSliderPanel').inert && getComputedStyle($('effortPulse').querySelector('svg')).animationPlayState==='paused'"))
        _wait(window,"new DOMMatrix(getComputedStyle($('quickEffortPick').querySelector('.effort-chevron')).transform).b>.95",4,"collapsed arrow down")
        check("effort_collapsed_arrow_down",True)
        capture("effort-collapsed")
        window.evaluate_js("""window.__effortLayout=()=>['modelChip','quickEffortPick','modePick','voiceInput','send'].flatMap(id=>{const r=$(id).getBoundingClientRect();return [r.x,r.y,r.width,r.height]});window.__beforeEffortLayout=window.__effortLayout();true""")
        click("quickEffortPick")
        time.sleep(.38)
        metrics["effort_expand_geometry"]=_get(window,"({expanded:$('effortInline').dataset.expanded,focus:document.activeElement.id,width:$('effortSliderPanel').getBoundingClientRect().width,visibility:getComputedStyle($('effortSliderPanel')).visibility,inert:$('effortSliderPanel').inert})")
        _wait(window,"!$('effortInline').hidden && $('effortSlider')===document.activeElement && $('effortSliderPanel').getBoundingClientRect().width>100",5,"inline effort slider")
        check("upward_expand_aria",window.evaluate_js("$('quickEffortPick').getAttribute('aria-expanded')==='true' && !$('effortSliderPanel').inert"))
        _wait(window,"new DOMMatrix(getComputedStyle($('quickEffortPick').querySelector('.effort-chevron')).transform).b<-.95",4,"expanded arrow up")
        check("effort_expanded_arrow_up",True)
        check("effort_expand_above_without_shifting_controls",window.evaluate_js("""(()=>{
          const a=$('quickEffortPick').getBoundingClientRect(),p=$('effortSliderPanel').getBoundingClientRect();
          return p.bottom<=a.top-2 && p.left>=a.left-1 && window.__beforeEffortLayout.every((n,i)=>Math.abs(n-window.__effortLayout()[i])<.6)
        })()"""))


        window.evaluate_js("(()=>{const s=$('effortSlider');s.value='3';s.dispatchEvent(new Event('input',{bubbles:true}));return true})()")
        check("effort_slider_maps_actual_model_level",window.evaluate_js("$('quickEffort').value==='xhigh' && $('effortSliderValue').textContent==='极高' && $('effortSlider').max==='4' && $('effortSliderPanel').style.getPropertyValue('--effort-progress')==='75%'"))
        check("effort_ribbon_continuous_motion",window.evaluate_js("(() => { updateRenderPolicy(true,false); const x=$('effortPulse').querySelector('svg'),s=getComputedStyle(x);return $('effortTrack').getBoundingClientRect().height>=28 && s.animationName==='ryo-ink-flow' && s.animationIterationCount==='infinite' && s.animationPlayState==='running' && s.filter==='none' && !$('effortSliderPanel').hasAttribute('popover') })()"))
        check("plan_persistent_hidden_when_unsupported",window.evaluate_js("$('persistentRow').hidden && $('persistentToggle').disabled"))
        check("effort_inline_stays_visible",window.evaluate_js("(()=>{$('input').focus();return !$('effortInline').hidden && $('effortTrack').getClientRects().length>0 && !$('effortSliderPanel').hasAttribute('popover')})()"))
        window.evaluate_js("chooseEffortIndex(0);true")
        check("effort_low_no_overlap",window.evaluate_js("(()=>{const a=$('quickEffortPick').getBoundingClientRect(),b=$('effortTrack').getBoundingClientRect();return $('quickEffort').value==='low' && b.bottom<=a.top-2 && b.height>=28 && $('effortSlider').value==='0'})()"))
        _wait(window,"(()=>{const a=$('effortPulse').querySelector('svg').getAnimations()[0];return a&&Math.abs(a.playbackRate-.32)<.001})()",5,"slow ink-wave motion")
        check("effort_vector_identity",window.evaluate_js("document.querySelectorAll('#effortPulse svg path').length===3 && document.querySelectorAll('#effortPulse svg circle').length===0"))
        window.evaluate_js("window.__lowEffortColor=getComputedStyle($('quickEffortPick')).color;true")
        capture("plan-reasoning-low")
        check("effort_drag_continuous_then_snap",window.evaluate_js("(()=>{const r=$('effortSlider');r.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));r.value='1.62';r.dispatchEvent(new Event('input',{bubbles:true}));const continuous=r.step==='any' && Math.abs(Number(r.value)-1.62)<.001 && $('quickEffort').value==='high';r.dispatchEvent(new Event('change',{bubbles:true}));return continuous && r.step==='1' && Number(r.value)===2})()"))
        window.evaluate_js("window.__oldWave=$('effortPulse').querySelector('svg').getAnimations()[0];chooseEffortIndex(3);true")
        _wait(window,"(()=>{const a=$('effortPulse').querySelector('svg').getAnimations()[0];return a&&Math.abs(a.playbackRate-2.78)<.001})()",5,"higher effort speeds up")
        check("effort_speed_changes_without_restart",window.evaluate_js("$('effortPulse').querySelector('svg').getAnimations()[0]===window.__oldWave"))
        check("model_chip_uses_only_model_name",window.evaluate_js("$('modelChipText').textContent==='GPT-6.3 Astra'"))
        check("effort_label_strength_color",window.evaluate_js("getComputedStyle($('quickEffortPick')).color!==window.__lowEffortColor"))
        check("effort_level_text_does_not_jump_controls",window.evaluate_js("window.__beforeEffortLayout.every((n,i)=>Math.abs(n-window.__effortLayout()[i])<.6)"))

        check("dropdown_arrow_state",window.evaluate_js("!!$('modelChip').querySelector('.dropdown-chevron') && !!$('workspaceBtn').querySelector('.dropdown-chevron')"))
        capture("plan-reasoning-slider")
        window.evaluate_js("openSettings('appearance');true")
        _wait(window,"!$('settingsView').hidden",5,"appearance over effort slider")
        check("effort_hidden_immediately_in_settings",window.evaluate_js("$('effortInline').hidden && $('effortSliderPanel').inert && getComputedStyle($('effortSliderPanel')).display==='none' && $('quickEffortPick').getAttribute('aria-expanded')==='false'"))
        window.evaluate_js("$('glassScopePick').click();true")
        _wait(window,"$('choice').matches(':popover-open')",5,"real glass scope picker")
        window.evaluate_js("Array.from($('choice').querySelectorAll('button[role=option]'))[1].click();true")
        _wait(window,"materialDraft.glass_scope==='uniform'&&state.config.appearance.glass_scope==='uniform'&&document.documentElement.dataset.glassScope==='uniform'",8,"scope selection persisted")
        check("actual_glass_scope_picker_updates_draft_and_saved",True)
        window.evaluate_js("window.__priorOpacity=materialDraft.material;for (const n of [100,8,87,16,52]){const x=$('materialSlider');x.value=n;x.dispatchEvent(new Event('input',{bubbles:true}));} $('materialSlider').dispatchEvent(new Event('change',{bubbles:true}));true")
        _wait(window,"state.config.appearance.material===52&&materialDraft.glass_scope==='uniform'&&state.config.appearance.glass_scope==='uniform'&&$('glassScope').value==='uniform'",8,"opacity preserves chosen glass layers")
        check("rapid_opacity_does_not_reset_scope",True)
        window.evaluate_js("const x=$('materialSlider');x.value=window.__priorOpacity;x.dispatchEvent(new Event('input',{bubbles:true}));x.dispatchEvent(new Event('change',{bubbles:true}));const s=$('glassScope');s.value='layered';s.dispatchEvent(new Event('change',{bubbles:true}));true")
        _wait(window,"state.config.appearance.material===window.__priorOpacity&&state.config.appearance.glass_scope==='layered'",8,"restore initial glass scope and opacity")
        window.evaluate_js("closeSettings();true")
        _wait(window,"$('settingsView').hidden&&!$('effortInline').hidden",8,"return to chat")
        check("agent_rows_no_icon_and_no_gutter",window.evaluate_js("(()=>{const done=agentRow('sample'),live=agentRow('sample',true);return [done,live].every(r=>!r.querySelector('.avatar')&&r.firstElementChild.classList.contains('bubble'))})()"))
        check("transparent_composer_no_detached_outline",window.evaluate_js("(()=>{$('input').focus();const c=getComputedStyle($('composer'));return document.documentElement.dataset.solidMaterial==='true'||(c.outlineStyle==='none'&&c.borderTopColor==='rgba(0, 0, 0, 0)')})()"))
        check("effort_collapsed_after_settings",window.evaluate_js("$('effortInline').dataset.expanded==='false'&&$('effortSliderPanel').inert"))
        click("quickEffortPick")
        _wait(window,"$('effortInline').dataset.expanded==='true'&&getComputedStyle($('effortSliderPanel')).visibility==='visible'",5,"reopen slider for theme tests")
        window.evaluate_js("window.__waveBefore=getComputedStyle($('effortPulse').querySelectorAll('path')[1]).stroke;saveBrandAccent('#2446A8');true")
        _wait(window,"state.config.appearance.accent_color==='#2446A8' && document.documentElement.dataset.accent==='#2446A8'",6,"ink flow changes theme")
        check("settings_sliders_continuous_theme_track",window.evaluate_js("(()=>{const x=$('materialSlider');return getComputedStyle(x).appearance==='none' && x.style.getPropertyValue('--range-progress').endsWith('%')})()"))
        check("all_native_sliders_follow_theme",window.evaluate_js("Array.from(document.querySelectorAll('input[type=range]:not(#effortSlider)')).every(x=>getComputedStyle(x).accentColor===getComputedStyle($('prefFont')).accentColor && getComputedStyle(x).accentColor!=='auto')"))
        check("global_accent_reaches_ink_and_avatar",window.evaluate_js("(()=>{const p=$('effortPulse').querySelectorAll('path')[1],i=themedBrandIcon();return getComputedStyle(p).stroke!==window.__waveBefore && atob(i.split(',')[1]).includes('#2446A8')})()"))
        capture("themed-ink-wave-blue")
        window.evaluate_js("saveBrandAccent('#6B5BA8');true")
        _wait(window,"state.config.appearance.accent_color==='#6B5BA8'",6,"restore accent")


        window.evaluate_js("$('input').focus();true")
        set_value("input","你好")
        click("send")
        _wait(window,"!state.running && $('chat').innerText.includes('subscription answer')",12,"reasoning response")
        check("plan_reasoning_sent_to_responses",len(plan.calls)==2 and plan.calls[-1][1]["model"]=="gpt-6.3-astra" and plan.calls[-1][1]["reasoning"]=={"effort":"xhigh"})
        import codex_transport
        from dataclasses import replace
        from benchmarks.codex_offline import loopback
        try:
            metrics["cli_digest"]=codex_transport.locate()[2]
        except codex_transport.RuntimeUnavailable:
            metrics["official_cli"]="NOT_RUN · no compatible binary"
            click("modelChip")
            window.evaluate_js("Array.from($('choice').querySelectorAll('button')).find(b=>b.textContent.includes('Codex 设置')).click();true")
            _wait(window,"$('codexDialog').open && $('codexStatus').textContent.includes('No verified')",8,"missing CLI")
            check("unverified_runtime_not_enabled",window.evaluate_js("$('codexEnable').disabled"))
            click("codexCancel")
        else:
            from test_plan_bridge import PID2
            plan.rows[PID2]=replace(plan.rows[PID2],access_token="offline-only-fixture")
            with loopback("chat") as (observed,started):
                window.evaluate_js("codexTextModel=null;resetCodex(false);$('quickEffort').value='xhigh';true")
                check("codex_default_route_without_confirmation",_get(window,"codexDefaultEnabled() && !$('codexDialog').open && !codexChoice"))
                set_value("input","Default Codex route")
                click("send")
                _wait(window,"!state.running&&$('chat').innerText.includes('Result confirmed.')",28,"automatic Codex loopback turn")
                metrics["default_codex_route"]=_get(window,"({outcome:state.lastOutcome,route:state.lastMetrics?.route,task:state.lastMetrics?.total_tokens})")
                check("codex_default_no_text_fallback",len(observed)==1 and len(plan.calls)==2 and metrics["default_codex_route"]["route"].startswith("codex_"),metrics["default_codex_route"])
            with loopback("chat") as (observed,started):
                click("modelChip")
                _wait(window,"$('choice').matches(':popover-open')",4,"active Codex menu")
                window.evaluate_js("Array.from(document.querySelectorAll('#choice button[role=option]')).find(b=>b.textContent.includes('Codex 设置')).click();true")
                _wait(window,"$('codexDialog').open&&!$('codexEnable').disabled",18,"official runtime check")
                check("codex_probe_offline_and_private",not observed and window.evaluate_js("!$('codexDialog').innerText.includes('@')&&$('codexFast').disabled"))
                check("codex_no_false_persistent_or_ultra",window.evaluate_js("Array.from($('codexEffort').options).every(o=>!['ultra','persistent'].includes(o.value))&&$('persistentToggle').disabled"))
                capture("codex-verified")
                click("codexEnable")
                _wait(window,"!!codexChoice&&$('codexPick').getAttribute('aria-pressed')==='true'",5)
                set_value("input","你好")
                click("send")
                _wait(window,"!state.running&&$('chat').innerText.includes('Result confirmed.')",20,"actual Codex loopback turn")
                check("codex_uses_runtime_once",len(observed)==1 and not observed[0].get("tools") and len(plan.calls)==2)
                stats=_get(window,"({cleared:!codexChoice,outcome:state.lastOutcome,chat:$('rsTokens').textContent,task:state.lastMetrics?.total_tokens,source:state.lastMetrics?.route})")
                check("codex_ticket_consumed_and_usage",stats["cleared"] and stats["outcome"]=="complete" and stats["task"]==100 and stats["source"]=="codex_chat" and int(stats["chat"])>=115,stats)
                check("codex_no_credential_in_data",all(b"offline-only-fixture" not in f.read_bytes() for f in Path(bridge.data_dir).rglob("*") if f.is_file()))
                metrics["official_cli"]="PASS · isolated CLI with loopback Responses"
        check("inline_js_clean",_get(window,"window.__PLUME_JS_ERRORS__||[]")==[])
        # No plaintext secret anywhere in the temporary data directory.
        leaked=[]
        for p in Path(bridge.data_dir).rglob("*"):
            if p.is_file():
                try:
                    if secret in p.read_text(encoding="utf-8",errors="ignore"):leaked.append(str(p))
                except OSError:pass
        check("secret_never_written_to_disk",leaked==[],leaked)
        metrics["temp_task_records"]=len(bridge.list_task_metrics(20).get("tasks",[]))
        import uuid
        from tray_runtime import InstanceGate
        scope="self-check-"+uuid.uuid4().hex
        g1=InstanceGate(scope);g2=InstanceGate(scope)
        try:check("profile_instance_gate",g1.primary and not g2.primary and g1.requested())
        finally:g2.close();g1.close()
        bridge._running=True
        try:
            check("styled_tray_menu",bridge._tray.menu.Items.Count==4 and not bridge._tray.menu.ShowImageMargin and bridge._tray.show_item.Padding.Left==13)
            cycle=bridge._tray.test_cycle()
            check("tray_hide_restore_preserves_task",cycle["hidden"] and cycle["restored"] and bridge._running,cycle)
            check("explicit_exit_refuses_running_task",bridge.exit_window()["ok"] is False and bridge._running)
        finally:bridge._running=False
        class LocalVoiceFixture:
            def __init__(self):self.status={"state":"idle"};self.finalized=False
            def start(self,lang):self.status={"state":"recording","text":"hello","partial":"wor","level":36};return {"state":"starting"}
            def poll(self):return self.status
            def finish(self):self.finalized=True;self.status={"state":"done","text":"hello world"};return self.status
            def cancel(self):self.status={"state":"idle"}
        # The real browser/bridge protocol is exercised without opening a live microphone.
        voice_fixture=LocalVoiceFixture();bridge._voice_session=voice_fixture
        window.evaluate_js("$('input').value='';$('input').dispatchEvent(new Event('input'));$('voiceInput').click();true")
        _wait(window,"$('voiceStatus').textContent.includes('36%') && $('voiceStatus').textContent.includes('wor')",5,"dictation activity feedback")
        check("voice_partial_previews_without_changing_draft",window.evaluate_js("$('input').value===''"))
        window.evaluate_js("$('voiceInput').click();true")
        _wait(window,"$('input').value==='hello world' && $('voiceInput').getAttribute('aria-pressed')==='false'",5,"dictation finalizes into draft")
        check("voice_click_finishes_without_auto_send",voice_fixture.finalized and not bridge._running)
        window.evaluate_js("$('input').value='';$('input').dispatchEvent(new Event('input'));true")
        del bridge._voice_session
        window.evaluate_js("$('winClose').click();true")
        _wait(window,"$('closeWindowDialog').open",5,"close choice dialog")
        check("close_choice_default_and_cancel",window.evaluate_js("!$('closeRemember').checked && !$('closeFully').disabled && $('closeToTray').isConnected"))
        window.evaluate_js("$('closeWindowCancel').click();true")
        check("close_cancel_keeps_window",not window.evaluate_js("$('closeWindowDialog').open") and bridge._config["general"]["close_behavior"]=="ask")
        bridge._running=True
        try:
            window.evaluate_js("$('winClose').click();true")
            _wait(window,"$('closeWindowDialog').open && $('closeFully').disabled",5,"busy close choice")
            check("close_busy_keeps_task",bridge._running and window.evaluate_js("!$('closeToTray').disabled"))
            window.evaluate_js("$('closeWindowCancel').click();true")
        finally:bridge._running=False
        window.evaluate_js("showSection('general');$('prefCloseBehavior').value='tray';$('prefCloseBehavior').dispatchEvent(new Event('change'));true")
        _wait(window,"state.config.general.close_behavior==='tray'",5,"saved close behavior")
        check("close_preference_persists",bridge._config_store.load()["general"]["close_behavior"]=="tray")
        window.evaluate_js("$('prefCloseBehavior').value='ask';$('prefCloseBehavior').dispatchEvent(new Event('change'));true")
        _wait(window,"state.config.general.close_behavior==='ask'",5,"reset close behavior")
        report={"status":"PASS","checks":checks,"metrics":metrics}
        report=_scrub_report(report,bridge);report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    except Exception as exc:
        report={"status":"FAIL","error":str(exc),"traceback":traceback.format_exc(),"checks":checks,"metrics":metrics,"mock":server_holder}
        try:report["js_errors"]=window.evaluate_js("JSON.stringify(window.__PLUME_JS_ERRORS__||[])")
        except Exception:pass
        report=_scrub_report(report,bridge);report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    finally:
        stage("finally:closing_server")
        try:server.shutdown();server.server_close()
        except Exception:pass
        stage("finally:destroying_window")
        try:window.destroy()
        except Exception:pass
        stage("finally:destroy_returned")

def run_selfcheck(window,bridge):
    _run_selfcheck(window,bridge)
