"""Optional local vector companion. The window exposes only its own limited API.

No provider requests, desktop capture, arbitrary paths, shell, or conversation
content enter this surface. A file drop only stages a local attachment offer.
"""
from __future__ import annotations
import base64, ctypes, hashlib, io, json, math, os, re, secrets, sys, tempfile, threading, time
from pathlib import Path, PureWindowsPath
from ctypes import wintypes as W

ACCENT="#6B5BA8"
MAX_AVATAR=5*1024*1024
MAX_DROP=20*1024*1024
PHASES={"idle","preparing","preparing_account","waiting_model","running_tool","writing","waiting_approval","rate_limited","stopping","complete","failed","paused","cancelled","budget_exceeded"}
TERMINAL={"complete","failed","paused","cancelled","budget_exceeded"}
AVATAR_STATES=("idle","thinking","receiving","working","complete","error")
# Lume v4 presentation states (no locomotion state exists in this build).
COMPANION_STATES=("idle","greet","lifted","thinking","working","receiving","complete","error")
AGENT_DISPLAY_STATES=("idle","thinking","receiving","working","complete","error")
STATE_LABELS={"idle":"待机","greet":"打招呼","lifted":"拎起","thinking":"思考","working":"工作","receiving":"接收","complete":"完成","error":"需确认"}
LUME_ASSET_SUBDIR=("assets","companion","lume-v4")
# Explicit allow-list. Anything else in the directory (including locomotion frames) is never read.
LUME_FRAME_FILES=("idle_open.png","idle_half.png","idle_closed.png","greet_1.png","greet_2.png","greet_3.png",
                 "lifted.png","think.png","work.png","receive.png","success.png","error.png")
STATE_FRAMES={"idle":"idle_open.png","greet":"greet_1.png","lifted":"lifted.png","thinking":"think.png",
              "working":"work.png","receiving":"receive.png","complete":"success.png","error":"error.png"}
LIFT_THRESHOLD_PX=6
MAX_LUME_FRAME=2*1024*1024
INTERACTION_STATES=("tap","held","dragging","settling","rapid")
PHASE_AVATARS={
    "preparing":"thinking","preparing_account":"thinking","waiting_model":"thinking",
    "waiting_approval":"error","rate_limited":"thinking","running_tool":"working",
    "writing":"working","stopping":"working","complete":"complete",
    "failed":"error","paused":"error","cancelled":"idle","budget_exceeded":"error",
}
_HEX=re.compile(r"#[0-9A-Fa-f]{6}\Z")
_ID=re.compile(r"[a-f0-9]{64}\Z")
BASE_WIDTH=210
BASE_HEIGHT=240
MIN_SCALE=0.75
MAX_SCALE=1.60
DEFAULT_SCALE=1.0
SCALE_PRESETS=(("small",0.75,"小 75%","Small 75%"),("medium",1.0,"中 100%","Medium 100%"),("large",1.25,"大 125%","Large 125%"),("xlarge",1.50,"超大 150%","XL 150%"))
DEFAULT={"enabled":False,"topmost":True,"locked":False,"x":None,"y":None,"avatar":"","scale":DEFAULT_SCALE}

def normalize_scale(raw):
    if type(raw) is bool or not isinstance(raw,(int,float)):return DEFAULT_SCALE
    val=float(raw)
    if math.isnan(val) or math.isinf(val):return DEFAULT_SCALE
    return round(max(MIN_SCALE,min(MAX_SCALE,val)),2)

def window_dimensions(scale):
    s=normalize_scale(scale)
    return max(158,int(round(BASE_WIDTH*s))),max(180,int(round(BASE_HEIGHT*s)))

def min_window_size(width,height):
    return min(150,int(width)),min(180,int(height))

def clamp_to_work_area(x,y,width,height,work_rect):
    left,top,right,bottom=work_rect
    max_x=max(left,int(right)-int(width))
    max_y=max(top,int(bottom)-int(height))
    return max(int(left),min(int(x),max_x)),max(int(top),min(int(y),max_y))

def anchored_position(old_x,old_y,old_w,old_h,new_w,new_h,work_rect=None):
    nx=int(round(old_x+(old_w-new_w)/2))
    ny=int(round(old_y+(old_h-new_h)))
    if work_rect is not None:
        return clamp_to_work_area(nx,ny,new_w,new_h,work_rect)
    return bounded_position(nx,ny,new_w,new_h)

def normalize(raw):
    if not isinstance(raw,dict):raw={}
    value={**DEFAULT,"state_avatars":{},"interaction_avatars":{}}
    for key in ("enabled","topmost","locked"):
        if type(raw.get(key)) is bool:value[key]=raw[key]
    for key in ("x","y"):
        if type(raw.get(key)) is int and -100000<=raw[key]<=100000:value[key]=raw[key]
    if not isinstance(value["x"],int) or not isinstance(value["y"],int):value["x"]=value["y"]=None
    if isinstance(raw.get("avatar"),str) and _ID.fullmatch(raw["avatar"]):value["avatar"]=raw["avatar"]
    states=raw.get("state_avatars")
    if isinstance(states,dict):
        value["state_avatars"]={k:v for k,v in states.items() if k in AVATAR_STATES and isinstance(v,str) and _ID.fullmatch(v)}
    interactions=raw.get("interaction_avatars")
    if isinstance(interactions,dict):
        value["interaction_avatars"]={k:v for k,v in interactions.items() if k in INTERACTION_STATES and isinstance(v,str) and _ID.fullmatch(v)}
    value["scale"]=normalize_scale(raw.get("scale"))
    return value

def _safe_directory(data_dir):
    root=Path(data_dir).resolve();path=root/"companion"
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)() or path.resolve().parent!=root:
        raise ValueError("Invalid local companion folder")
    path.mkdir(parents=True,exist_ok=True)
    return path

def _atomic(path,content):
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)() or path.exists() and path.stat().st_nlink!=1:
        raise ValueError("Invalid local companion destination")
    fd,temp=tempfile.mkstemp(dir=path.parent,prefix=".lume-")
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
    finally:
        Path(temp).unlink(missing_ok=True)

def _drop_payload(items):
    from attachments import ACCEPTED,MAX_BYTES,MAX_DOCUMENT_BYTES,MAX_FILES
    if not isinstance(items,list) or not 1<=len(items)<=MAX_FILES:raise ValueError("At most 5 attachments")
    output=[];total=0
    for item in items:
        if not isinstance(item,dict) or set(item)!={"name","encoded"}:raise ValueError("Invalid attachment")
        name=item["name"];encoded=item["encoded"]
        if (not isinstance(name,str) or not 1<=len(name)<=180 or PureWindowsPath(name).name!=name
                or any(ord(c)<32 or c in '<>:"/\\|?*' for c in name)):
            raise ValueError("Choose a regular supported file")
        ext=PureWindowsPath(name).suffix.lower()
        if ext not in ACCEPTED:raise ValueError("Unsupported attachment: "+name)
        limit=MAX_DOCUMENT_BYTES if ext in {".docx",".xlsx",".pdf"} else MAX_BYTES
        if not isinstance(encoded,str) or len(encoded)>((limit+2)//3)*4:raise ValueError("Attachment exceeds file size limit")
        raw=base64.b64decode(encoded,validate=True)
        total+=len(raw)
        if not raw or len(raw)>limit or total>MAX_DROP:raise ValueError("Attachment batch exceeds 20 MiB")
        # Keep the encoded bytes only until one explicit, in-app staging attempt.
        output.append((name,encoded))
    return output

def _avatar_bytes(encoded):
    from PIL import Image,ImageOps
    if not isinstance(encoded,str) or len(encoded)>((MAX_AVATAR+2)//3)*4:raise ValueError("Image exceeds 5 MiB")
    data=base64.b64decode(encoded,validate=True)
    if not data or len(data)>MAX_AVATAR:raise ValueError("Invalid image")
    with Image.open(io.BytesIO(data),formats=["PNG","JPEG","WEBP"]) as im:
        if im.width*im.height>16_000_000 or getattr(im,"n_frames",1)!=1:raise ValueError("Choose a static image up to 16 megapixels")
        im.load();pic=ImageOps.exif_transpose(im).convert("RGBA");pic.thumbnail((384,384),Image.Resampling.LANCZOS)
        pic.info.clear();out=io.BytesIO();pic.save(out,"PNG",optimize=True)
        return out.getvalue()

def _windows():
    if sys.platform!="win32":raise OSError("Companion window is available on Windows only")
    u=ctypes.WinDLL("user32",use_last_error=True)
    u.GetCursorPos.argtypes=[ctypes.POINTER(W.POINT)];u.GetCursorPos.restype=W.BOOL
    u.GetWindowRect.argtypes=[W.HWND,ctypes.POINTER(W.RECT)];u.GetWindowRect.restype=W.BOOL
    u.SetWindowPos.argtypes=[W.HWND,W.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,W.UINT];u.SetWindowPos.restype=W.BOOL
    u.MonitorFromPoint.argtypes=[W.POINT,W.DWORD];u.MonitorFromPoint.restype=W.HMONITOR
    class MonitorInfo(ctypes.Structure):
        _fields_=[("cbSize",W.DWORD),("rcMonitor",W.RECT),("rcWork",W.RECT),("dwFlags",W.DWORD)]
    u.GetMonitorInfoW.argtypes=[W.HMONITOR,ctypes.POINTER(MonitorInfo)];u.GetMonitorInfoW.restype=W.BOOL
    return u,MonitorInfo

def make_tool_window(hwnd):
    u,_=_windows()
    u.GetWindowLongW.argtypes=[W.HWND,ctypes.c_int];u.GetWindowLongW.restype=ctypes.c_long
    u.SetWindowLongW.argtypes=[W.HWND,ctypes.c_int,ctypes.c_long];u.SetWindowLongW.restype=ctypes.c_long
    ctypes.set_last_error(0);style=u.GetWindowLongW(hwnd,-20)
    if not style and ctypes.get_last_error():raise ctypes.WinError(ctypes.get_last_error())
    # WS_EX_TOOLWINDOW excludes its own secondary window from the taskbar;
    # preserve no-activation, topmost, and any other preexisting style bits.
    desired=(style|0x80)&~0x40000
    if style!=desired:
        ctypes.set_last_error(0);old=u.SetWindowLongW(hwnd,-20,desired)
        if not old and ctypes.get_last_error():raise ctypes.WinError(ctypes.get_last_error())
        if u.GetWindowLongW(hwnd,-20)!=desired:raise OSError("Companion tool-window style was not applied")
        if not u.SetWindowPos(hwnd,None,0,0,0,0,0x0001|0x0002|0x0004|0x0010|0x0020):
            raise OSError("Unable to apply companion window style")
    return desired

def native_bounds(window):
    u,_=_windows();hwnd=int(window.native.Handle.ToInt64());r=W.RECT()
    if not u.GetWindowRect(hwnd,ctypes.byref(r)):raise OSError("Window position unavailable")
    return hwnd,(r.left,r.top,r.right-r.left,r.bottom-r.top)

def cursor_position():
    u,_=_windows();p=W.POINT()
    if not u.GetCursorPos(ctypes.byref(p)):raise OSError("Pointer position unavailable")
    return p.x,p.y

def bounded_position(x,y,width,height):
    u,info_type=_windows()
    monitor=u.MonitorFromPoint(W.POINT(int(x+width/2),int(y+height/2)),2)
    info=info_type();info.cbSize=ctypes.sizeof(info_type)
    if not monitor or not u.GetMonitorInfoW(monitor,ctypes.byref(info)):raise OSError("No visible monitor")
    r=info.rcWork
    return clamp_to_work_area(x,y,width,height,(r.left,r.top,r.right,r.bottom))

def default_position(width,height):
    u,info_type=_windows();px,py=cursor_position()
    monitor=u.MonitorFromPoint(W.POINT(px,py),2)
    info=info_type();info.cbSize=ctypes.sizeof(info_type)
    if not monitor or not u.GetMonitorInfoW(monitor,ctypes.byref(info)):raise OSError("No visible monitor")
    work=info.rcWork
    return max(work.left,work.right-width-18),max(work.top,work.bottom-height-22)

def move_native(window,x,y,*,clamp=False):
    u,_=_windows();hwnd,(_,_,width,height)=native_bounds(window)
    if clamp:x,y=bounded_position(int(x),int(y),width,height)
    if not u.SetWindowPos(hwnd,None,int(x),int(y),0,0,0x0001|0x0004|0x0010):
        raise OSError("Unable to move companion")
    return int(x),int(y)

def resize_native(window,x,y,width,height,*,clamp=True):
    u,_=_windows();hwnd,_=native_bounds(window)
    width=int(width);height=int(height)
    min_w,min_h=min_window_size(width,height)
    native=getattr(window,"native",None)
    if native is not None and hasattr(native,"MinimumSize"):
        try:
            from System import Action
            from System.Drawing import Size
            def apply_min():
                native.MinimumSize=Size(min_w,min_h)
            if getattr(native,"InvokeRequired",False):native.BeginInvoke(Action(apply_min))
            else:apply_min()
        except Exception:pass
    if clamp:x,y=bounded_position(int(x),int(y),width,height)
    if not u.SetWindowPos(hwnd,None,int(x),int(y),width,height,0x0004|0x0010):
        raise OSError("Unable to resize companion")
    return int(x),int(y),width,height

def eval_js_nonblocking(window,script):
    """Run JS on a pywebview window without ever deadlocking the WinForms UI thread.

    EdgeChrome.evaluate_js blocks on a semaphore whose continuation runs on the
    WinForms UI thread (syncContextTaskScheduler). Calling evaluate_js directly
    from a WinForms event handler (such as Form.Deactivate) deadlocks the UI
    thread permanently. When already on the UI thread, dispatch fire-and-forget
    via CoreWebView2/webview ExecuteScriptAsync or offload to a daemon thread.
    """
    if window is None or not script:return False
    native=getattr(window,"native",None)
    on_ui=native is not None and not getattr(native,"InvokeRequired",True)
    if on_ui:
        wv=getattr(native,"webview",None)
        if wv is not None:
            core=getattr(wv,"CoreWebView2",None)
            for target in (core,wv):
                exec_async=getattr(target,"ExecuteScriptAsync",None) if target is not None else None
                if callable(exec_async):
                    try:
                        exec_async(script)
                        return True
                    except Exception:
                        pass
        def _bg():
            try:window.evaluate_js(script)
            except Exception:pass
        threading.Thread(target=_bg,daemon=True).start()
        return True
    try:
        window.evaluate_js(script)
        return True
    except Exception:
        return False

MF_STRING=0x0000
MF_CHECKED=0x0008
MF_POPUP=0x0010
MF_SEPARATOR=0x0800
TPM_RIGHTBUTTON=0x0002
TPM_NONOTIFY=0x0080
TPM_RETURNCMD=0x0100
WM_NULL=0x0000

def build_native_menu_spec(prefs,language="zh-CN"):
    en=(language=="en")
    t=lambda zh,en_s: en_s if en else zh
    scale=normalize_scale((prefs or {}).get("scale"))
    topmost=bool((prefs or {}).get("topmost",True))
    locked=bool((prefs or {}).get("locked",False))
    size_items=[]
    for idx,(_,val,zh_lbl,en_lbl) in enumerate(SCALE_PRESETS,start=101):
        size_items.append({
            "kind":"item","id":idx,"action":"scale","value":val,
            "label":t(zh_lbl,en_lbl),"checked":abs(scale-val)<0.026,
        })
    return [
        {"kind":"item","id":1,"action":"open_main","label":t("打开对话","Open chat"),"checked":False},
        {"kind":"submenu","id":100,"action":"size_menu","label":t("小助手大小","Companion Size"),"items":size_items},
        {"kind":"separator"},
        {"kind":"item","id":2,"action":"toggle_top","label":t("保持置顶","Keep on top"),"checked":topmost},
        {"kind":"item","id":3,"action":"toggle_lock","label":t("锁定位置","Lock position"),"checked":locked},
        {"kind":"item","id":4,"action":"reset_position","label":t("重置位置","Reset position"),"checked":False},
        {"kind":"separator"},
        {"kind":"item","id":5,"action":"ui_action","value":"chooseAvatar","label":t("更换形象…","Choose avatar…"),"checked":False},
        {"kind":"item","id":6,"action":"ui_action","value":"stateAvatars","label":t("状态形象…","State images…"),"checked":False},
        {"kind":"item","id":7,"action":"ui_action","value":"interactionAvatars","label":t("动作形象（本机）…","Interaction images (local)…"),"checked":False},
        {"kind":"item","id":8,"action":"ui_action","value":"packMenu","label":t("导入／导出形象包…","Import/export images…"),"checked":False},
        {"kind":"item","id":9,"action":"reset_avatar","label":t("恢复默认形象","Reset avatar"),"checked":False},
        {"kind":"separator"},
        {"kind":"item","id":10,"action":"hide","label":t("隐藏小助手","Hide companion"),"checked":False},
    ]

def _find_menu_item(spec,cmd_id):
    for entry in spec:
        if entry.get("kind")=="item" and entry.get("id")==cmd_id:
            return entry
        if entry.get("kind")=="submenu":
            found=_find_menu_item(entry.get("items",[]),cmd_id)
            if found is not None:return found
    return None

def track_native_popup_menu(hwnd,spec,x,y,*,user32=None):
    if user32 is None:
        if sys.platform!="win32":raise OSError("Native popup menu requires Windows")
        u=ctypes.WinDLL("user32",use_last_error=True)
        u.CreatePopupMenu.argtypes=[];u.CreatePopupMenu.restype=W.HMENU
        u.AppendMenuW.argtypes=[W.HMENU,W.UINT,ctypes.c_size_t,W.LPCWSTR];u.AppendMenuW.restype=W.BOOL
        u.DestroyMenu.argtypes=[W.HMENU];u.DestroyMenu.restype=W.BOOL
        u.SetForegroundWindow.argtypes=[W.HWND];u.SetForegroundWindow.restype=W.BOOL
        u.TrackPopupMenuEx.argtypes=[W.HMENU,W.UINT,ctypes.c_int,ctypes.c_int,W.HWND,ctypes.c_void_p];u.TrackPopupMenuEx.restype=W.BOOL
        u.PostMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM];u.PostMessageW.restype=W.BOOL
    else:
        u=user32
    hmenu=u.CreatePopupMenu()
    if not hmenu:raise OSError("Unable to create popup menu")
    try:
        for entry in spec:
            kind=entry.get("kind")
            if kind=="separator":
                u.AppendMenuW(hmenu,MF_SEPARATOR,0,None)
            elif kind=="submenu":
                sub=u.CreatePopupMenu()
                if not sub:raise OSError("Unable to create popup submenu")
                for sub_item in entry.get("items",[]):
                    flags=MF_STRING|(MF_CHECKED if sub_item.get("checked") else 0)
                    u.AppendMenuW(sub,flags,int(sub_item["id"]),str(sub_item["label"]))
                u.AppendMenuW(hmenu,MF_POPUP,int(sub),str(entry["label"]))
            elif kind=="item":
                flags=MF_STRING|(MF_CHECKED if entry.get("checked") else 0)
                u.AppendMenuW(hmenu,flags,int(entry["id"]),str(entry["label"]))
        u.SetForegroundWindow(hwnd)
        cmd=int(u.TrackPopupMenuEx(hmenu,TPM_RETURNCMD|TPM_RIGHTBUTTON|TPM_NONOTIFY,int(x),int(y),hwnd,None))
        u.PostMessageW(hwnd,WM_NULL,0,0)
        return cmd
    finally:
        u.DestroyMenu(hmenu)

def lume_asset_directory(root):
    return Path(root).joinpath(*LUME_ASSET_SUBDIR)

def _allowed_frame(name):
    return isinstance(name,str) and name in LUME_FRAME_FILES and not name.lower().startswith("wa"+"lk")

def probe_lume_assets(root,directory=None):
    """Return the bundled Lume frames that are present and readable.

    Missing directory -> {"available":False}. A missing or corrupt single frame is
    simply absent; callers fall back to idle_open.png, then to the built-in avatar.
    Only allow-listed file names are ever opened.
    """
    result={"available":False,"frames":{},"states":{},"fallback":"builtin"}
    try:
        folder=Path(directory) if directory is not None else lume_asset_directory(root)
        if not folder.is_dir() or folder.is_symlink():
            return result
        frames={}
        for name in LUME_FRAME_FILES:
            if not _allowed_frame(name):continue
            path=folder/name
            try:
                if path.is_symlink() or not path.is_file():continue
                size=path.stat().st_size
                if not 8<=size<=MAX_LUME_FRAME:continue
                raw=path.read_bytes()
            except OSError:
                continue
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):continue
            frames[name]="data:image/png;base64,"+base64.b64encode(raw).decode("ascii")
        if not frames:return result
        result["available"]=True;result["frames"]=frames
        idle="idle_open.png" if "idle_open.png" in frames else None
        for state in COMPANION_STATES:
            want=STATE_FRAMES[state]
            if state=="greet":
                seq=[f for f in ("greet_1.png","greet_2.png","greet_3.png") if f in frames]
                result["states"][state]=seq or ([idle] if idle else [])
            elif state=="idle":
                seq=[f for f in ("idle_open.png","idle_half.png","idle_closed.png") if f in frames]
                result["states"][state]=seq or ([idle] if idle else [])
            else:
                chosen=want if want in frames else idle
                result["states"][state]=[chosen] if chosen else []
        result["fallback"]="lume" if idle else "builtin"
        return result
    except Exception:
        return {"available":False,"frames":{},"states":{},"fallback":"builtin"}

def resolve_state_frame(state,probe):
    """Frame file name for a display state, falling back to idle, then None (built-in avatar)."""
    if not isinstance(probe,dict) or not probe.get("available"):return None
    states=probe.get("states",{})
    if state not in COMPANION_STATES:state="idle"
    frames=states.get(state) or states.get("idle") or []
    return frames[0] if frames else None

class CompanionHost:
    def __init__(self,parent,root,clock=time.monotonic):
        self.parent=parent;self.root=Path(root);self.clock=clock;self.mutex=threading.RLock()
        self.window=None;self.visible=False;self.creating=False;self.closing_child=False;self.closing_parent=False;self.context=None;self.context_epoch=-1;self.active_offer=None;self.native_clear=False
        self.child_created_hwnd=None;self.child_configured_hwnd=None;self._deactivate_bound_hwnd=None
        self.phase="idle";self.started=None;self.finished=None;self.task=None;self.drag=None;self.pending=None;self.feedback=None;self.feedback_at=None
        self.directory=_safe_directory(parent.data_dir)
        # Drag exclusivity: Agent states arriving while lifted wait in pendingAgentState.
        self.lifted=False;self.pendingAgentState=None;self.drag_origin=None
        self._lume_cache=None;self._menu_open=False
        self.prefs_file=self.directory/"prefs.json"
        try:
            if (self.prefs_file.is_symlink() or getattr(self.prefs_file,"is_junction",lambda:False)() or
                    self.prefs_file.stat().st_nlink!=1 or self.prefs_file.stat().st_size>65536):raise ValueError()
            self.prefs=normalize(json.loads(self.prefs_file.read_text(encoding="utf8")))
        except (OSError,ValueError,TypeError):self.prefs=normalize({})

    def _replace_prefs(self,value):
        if _safe_directory(self.parent.data_dir)!=self.directory:raise ValueError("Invalid avatar directory")
        value=normalize(value)
        _atomic(self.prefs_file,json.dumps(value,ensure_ascii=True,separators=(",",":")).encode("utf8"))
        self.prefs=value

    def save(self):self._replace_prefs(self.prefs)

    def observe(self,kind,value,task_id=None,state=None):
        with self.mutex:
            if kind=="state" and value=="preparing":
                self.task=task_id;self.started=self.clock();self.finished=None;self.phase="preparing"
            elif task_id and task_id==self.task:
                if kind=="state" and value in PHASES:self.phase=value
                elif kind=="delta":self.phase="writing"
                elif kind=="done":self.phase=state if state in TERMINAL else "idle";self.finished=self.clock()
            # No raw task, message, result, or provider details are stored.

    def message(self,zh,en):
        return en if self.parent._config.get("general",{}).get("language")=="en" else zh

    def set_context(self,epoch,cid,workspace,allow):
        # Only the main UI can bind a scope; the child never sees paths or IDs.
        if type(epoch) is not int or not 0<=epoch<=2**53-1 or type(allow) is not bool:return False
        with self.mutex:
            if epoch<self.context_epoch:return False
            valid=(allow and self.visible and isinstance(cid,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}",cid) and
                   isinstance(workspace,str) and workspace and self._workspace_matches(workspace))
            context=(epoch,cid,os.path.normcase(os.path.abspath(workspace))) if valid else None
            if epoch==self.context_epoch and context!=self.context:return False
            if self.pending and self.pending[3]!=context:
                self._feedback(self.pending[0],"failed",0);self.pending=None
            self.context_epoch=epoch;self.context=context
            return True

    def _workspace_matches(self,workspace):
        selected=self.parent._config.get("last_workspace","")
        try:return bool(selected and isinstance(workspace,str) and os.path.normcase(os.path.abspath(workspace))==os.path.normcase(os.path.abspath(selected)))
        except (OSError,ValueError,TypeError):return False

    def _offer_current(self,token,context):
        with self.mutex:return self.active_offer==token and self.visible and not self.closing_parent and self.context==context and self._workspace_matches(context[2])

    def reject_offer(self,token):
        with self.mutex:
            if self.pending and token==self.pending[0]:self.pending=None;self._feedback(token,"failed",0)
            if self.active_offer==token:self.active_offer=None;self._feedback(token,"failed",0)
        return {"ok":True}

    def snapshot(self):
        with self.mutex:
            now=self.clock()
            if self.finished is not None and now-self.finished>9:
                self.phase="idle";self.task=None;self.started=None;self.finished=None
            if self.pending and self.pending[1]<now:
                self._feedback(self.pending[0],"expired",0);self.pending=None
            appearance=self.parent._config.get("appearance",{})
            accent=appearance.get("accent_color",ACCENT)
            if not isinstance(accent,str) or not _HEX.fullmatch(accent):accent=ACCENT
            elapsed=int(max(0,(self.finished if self.finished is not None else now)-self.started)) if self.started is not None else 0
            variant=self._agent_display(now)
            if self.lifted:
                self._note_agent_display(variant)
                display="lifted"
            else:
                display=variant
            state_assets=self.prefs.get("state_avatars",{})
            avatar=state_assets.get(display) or (state_assets.get(variant) if display=="lifted" else None) or self.prefs["avatar"]
            theme=appearance.get("theme","system")
            if theme not in ("system","light","dark"):theme="system"
            language="en" if self.parent._config.get("general",{}).get("language")=="en" else "zh-CN"
            return {"phase":self.phase,"elapsed":elapsed,"accent":accent,"theme":theme,"language":language,"topmost":self.prefs["topmost"],
                    "locked":self.prefs["locked"],"avatar":avatar,"avatar_variant":display,
                    "display_state":display,"agent_state":variant,"lifted":bool(self.lifted),
                    "pendingAgentState":self.pendingAgentState if self.lifted else None,
                    "state_label":STATE_LABELS.get(display,STATE_LABELS["idle"]),
                    "scale":self.prefs["scale"],"window_width":window_dimensions(self.prefs["scale"])[0],"window_height":window_dimensions(self.prefs["scale"])[1],
                    "custom_states":[k for k in AVATAR_STATES if k in state_assets],"interaction_avatars":dict(self.prefs.get("interaction_avatars",{})),"enabled":self.prefs["enabled"],
                    "visible":bool(self.window is not None and self.visible),"native_clear":self.native_clear,"supported":sys.platform=="win32","drop_feedback":dict(self.feedback) if self.feedback else None}

    def show(self):
        if sys.platform!="win32":return {"ok":False,"error":self.message("桌面助手当前仅支持 Windows。","Desktop companion currently requires Windows.")}
        with self.mutex:
            if self.closing_parent:return {"ok":False,"error":self.message("应用正在退出。","Application is closing.")}
            if self.closing_child:return {"ok":False,"error":self.message("小助手正在关闭。","Companion is closing.")}
            cached=self.window
            if cached is not None:
                if self.visible:return {"ok":True}
                self.visible=True;self._replace_prefs({**self.prefs,"enabled":True})
            else:
                if self.creating:return {"ok":False,"error":self.message("小助手正在打开。","Companion is opening.")}
                self.creating=True
        if cached is not None:
            self._set_child_visibility(cached,True)
            self.parent._emit("companion_visibility",True)
            return {"ok":True}
        try:
            import webview
            prefs=dict(self.prefs)
            win_w,win_h=window_dimensions(prefs["scale"])
            if prefs["x"] is None:
                x,y=default_position(win_w,win_h)
            else:x,y=bounded_position(prefs["x"],prefs["y"],win_w,win_h)
            w=webview.create_window("Lume · LumeGlide",html=(self.root/"companion_ui.html").read_text("utf-8-sig"),
                js_api=CompanionAPI(self),width=win_w,height=win_h,min_size=min_window_size(win_w,win_h),x=x,y=y,frameless=True,
                resizable=False,easy_drag=False,shadow=False,focus=False,transparent=True,on_top=prefs["topmost"],background_color="#FFFFFF",text_select=False)
            if not w:raise RuntimeError("Could not create the companion window.")
            def closed(*_):
                with self.mutex:
                    if self.window is w:
                        self.window=None;self.visible=False;self.closing_child=False;self.drag=None;self.lifted=False;self.pendingAgentState=None;self.pending=None;self.active_offer=None;self.native_clear=False
                        if not self.closing_parent:self.prefs["enabled"]=False;self.save()
                self.parent._emit("companion_visibility",False)
            w.events.closed+=closed
            with self.mutex:
                exiting=self.closing_parent;cancel=self.closing_child
                self.window=w;self.visible=not (cancel or exiting)
                if self.visible:self._replace_prefs({**self.prefs,"enabled":True})
                elif not exiting:self.closing_child=False
            if exiting:
                self._destroy_when_ready(w);return {"ok":False,"error":self.message("小助手正在关闭。","Companion is closing.")}
            self._configure_child_when_ready(w)
            if cancel:
                self._set_child_visibility(w,False);return {"ok":True}
            self.parent._emit("companion_visibility",True)
            return {"ok":True}
        except (OSError,ValueError,RuntimeError,AttributeError) as exc:return {"ok":False,"error":self.message("无法创建桌面助手。","Unable to open companion.")}
        finally:
            with self.mutex:self.creating=False

    def _configure_child_when_ready(self,w):
        # WinForms ShowInTaskbar changes recreate its native HWND. Doing that
        # while WebView2 is creating the controller can abort CreateControllerAsync.
        # Wait for actual document readiness, use non-recreating native styles,
        # and perform every composition update on the owning GUI thread.
        try:self.child_created_hwnd=native_bounds(w)[0]
        except Exception:self.child_created_hwnd=None
        def later():
            try:
                if not w.events.loaded.wait(30):return
                from System import Action
                from System.Drawing import Color
                from native_glass import apply_native_material
                def configure_native():
                    try:
                        with self.mutex:
                            if self.window is not w or self.closing_parent:return
                        form=w.native
                        if form.webview.CoreWebView2 is None:return
                        hwnd=int(form.Handle.ToInt64())
                        make_tool_window(hwnd)
                        form.BackColor=Color.Black;form.webview.BackColor=Color.Black
                        form.webview.DefaultBackgroundColor=Color.Transparent
                        result=apply_native_material(hwnd,"clear",self.parent._config.get("appearance",{}).get("theme")=="dark")
                        clear=result.get("mode")=="clear"
                        if not clear:
                            form.BackColor=Color.FromArgb(250,248,245);form.webview.BackColor=form.BackColor
                        _,(x,y,_,_)=native_bounds(w);move_native(w,x,y,clamp=True)
                        cur_hwnd=int(form.Handle.ToInt64())
                        if self._deactivate_bound_hwnd!=cur_hwnd:
                            def on_deactivate(*_):
                                if self.closing_parent or self.window is not w or getattr(form,"IsDisposed",False):return
                                eval_js_nonblocking(w,"window.companionWindowBlur&&window.companionWindowBlur()")
                            try:
                                form.Deactivate+=on_deactivate
                                self._deactivate_bound_hwnd=cur_hwnd
                            except Exception:pass
                        self.child_configured_hwnd=int(form.Handle.ToInt64())
                        self.native_clear=clear
                    except Exception:pass
                w.native.BeginInvoke(Action(configure_native))
            except Exception:pass
        threading.Thread(target=later,daemon=True).start()

    def _set_child_visibility(self,w,visible):
        # Hide/reopen the same initialized HWND rather than destroy/recreate the
        # secondary WebView2 controller (which can abort native initialization).
        def sync_ui():
            with self.mutex:
                current=self.window is w and self.visible==visible and not self.closing_parent
            if not current:return
            try:
                if visible:w.show()
                w.evaluate_js("if(typeof setCompanionVisible==='function')setCompanionVisible("+("true" if visible else "false")+");true")
                if not visible:w.hide()
            except Exception:pass
        try:
            if w.events.loaded.wait(0):sync_ui()
            else:
                def later():
                    try:
                        if w.events.loaded.wait(12):sync_ui()
                    except Exception:pass
                threading.Thread(target=later,daemon=True).start()
        except Exception:pass

    def _destroy_when_ready(self,w):
        # Destroying a dynamic WebView2 window while its controller is still
        # initializing can abort the native async operation and hang exit. Wait
        # off the GUI thread for readiness, then close just this window.
        def destroy():
            try:w.destroy()
            except Exception:pass
        try:ready=w.events.loaded.wait(0)
        except Exception:ready=True
        if ready:destroy();return
        def delayed_destroy():
            try:w.events.loaded.wait(12)
            except Exception:pass
            destroy()
        threading.Thread(target=delayed_destroy,daemon=True).start()

    def hide(self):
        with self.mutex:
            w=self.window
            if self.creating and w is None:self.closing_child=True
            self.visible=False;self.pending=None;self.active_offer=None;self.drag=None;self.lifted=False;self.pendingAgentState=None;self.context=None
            self._replace_prefs({**self.prefs,"enabled":False})
        if w:self._set_child_visibility(w,False)
        self.parent._emit("companion_visibility",False)
        return {"ok":True}

    def shutdown(self):
        with self.mutex:
            self.closing_parent=True;self.visible=False;w=self.window;already=self.closing_child;self.closing_child=bool(w or self.creating)
            self.pending=None;self.active_offer=None;self.drag=None;self.lifted=False;self.pendingAgentState=None;self.context=None
        if w and not already:self._destroy_when_ready(w)

    def open_main(self):
        tray=getattr(self.parent,"_tray",None)
        if tray:tray.restore()
        elif self.parent._window:self.parent._window.show()
        self.parent._emit("companion_focus",True)
        return {"ok":True}

    def toggle_top(self):
        with self.mutex:
            value=not self.prefs["topmost"];w=self.window
        try:
            if w:
                # pywebview WinForms set_on_top directly assigns TopMost;
                # marshal to its owning UI thread, holding no host mutex.
                native=w.native
                if native.InvokeRequired:
                    from System import Action
                    native.Invoke(Action(lambda:setattr(w,"on_top",value)))
                else:w.on_top=value
            with self.mutex:
                if w is not self.window:return {"ok":False}
                self._replace_prefs({**self.prefs,"topmost":value})
            return {"ok":True,"value":value}
        except Exception:return {"ok":False,"error":self.message("无法调整置顶。","Unable to change topmost.")}

    def toggle_lock(self):
        with self.mutex:self.prefs["locked"]=not self.prefs["locked"];self.drag=None;self.lifted=False;self.pendingAgentState=None;self.save()
        return {"ok":True,"value":self.prefs["locked"]}

    def reset_position(self):
        with self.mutex:
            if not self.window:return {"ok":False}
            _,(_,_,width,height)=native_bounds(self.window)
            x,y=move_native(self.window,*default_position(width,height),clamp=True)
            self.drag=None;self.prefs.update(x=x,y=y);self.save()
            return {"ok":True,"x":x,"y":y}

    def set_scale(self,scale):
        new_scale=normalize_scale(scale)
        new_w,new_h=window_dimensions(new_scale)
        with self.mutex:
            old_w,old_h=window_dimensions(self.prefs["scale"])
            w=self.window
            new_x,new_y=self.prefs["x"],self.prefs["y"]
        if w is not None:
            try:
                _,(cur_x,cur_y,cur_w,cur_h)=native_bounds(w)
            except Exception:
                cur_x=new_x if new_x is not None else 0
                cur_y=new_y if new_y is not None else 0
                cur_w,cur_h=old_w,old_h
            ax,ay=anchored_position(cur_x,cur_y,cur_w,cur_h,new_w,new_h)
            new_x,new_y,new_w,new_h=resize_native(w,ax,ay,new_w,new_h,clamp=True)
        elif new_x is not None and new_y is not None:
            try:
                new_x,new_y=anchored_position(new_x,new_y,old_w,old_h,new_w,new_h)
            except OSError:
                new_x=int(round(new_x+(old_w-new_w)/2))
                new_y=int(round(new_y+(old_h-new_h)))
        with self.mutex:
            self._replace_prefs({**self.prefs,"scale":new_scale,"x":new_x,"y":new_y})
        self.parent._emit("companion_scale",new_scale)
        return {"ok":True,"scale":new_scale,"width":new_w,"height":new_h,"x":new_x,"y":new_y}

    def dispatch_menu_command(self,cmd_id,spec):
        if not cmd_id:return {"ok":True,"dismissed":True}
        item=_find_menu_item(spec,int(cmd_id))
        if not item:return {"ok":False,"error":"unknown_command"}
        action=item["action"]
        w=self.window
        refresh=False
        if action=="scale":
            res=self.set_scale(item["value"]);refresh=True
        elif action=="open_main":
            res=self.open_main()
        elif action=="toggle_top":
            res=self.toggle_top();refresh=True
        elif action=="toggle_lock":
            res=self.toggle_lock();refresh=True
        elif action=="reset_position":
            res=self.reset_position();refresh=True
        elif action=="reset_avatar":
            res=self.reset_avatar();refresh=True
        elif action=="hide":
            res=self.hide()
        elif action=="ui_action":
            if w is not None:
                eval_js_nonblocking(w,f"window.companionMenuAction&&window.companionMenuAction({json.dumps(item['value'])})")
            res={"ok":True,"ui_action":item["value"]}
        else:
            return {"ok":False,"error":"unsupported_action"}
        if refresh and w is not None:
            eval_js_nonblocking(w,"window.companionRefresh&&window.companionRefresh()")
        return res

    def context_menu(self,*,popup_runner=None):
        with self.mutex:
            w=self.window
            if self._menu_open:return {"ok":True,"native":True,"busy":True}
            lang="en" if self.parent._config.get("general",{}).get("language")=="en" else "zh-CN"
            spec=build_native_menu_spec(self.prefs,lang)
        if popup_runner is not None:
            cmd=int(popup_runner(spec) or 0)
            res=self.dispatch_menu_command(cmd,spec)
            return {"ok":True,"native":True,"command":cmd,"result":res}
        if sys.platform!="win32" or w is None or getattr(w,"native",None) is None:
            return {"ok":False,"native":False}
        with self.mutex:
            if self._menu_open:return {"ok":True,"native":True,"busy":True}
            self._menu_open=True
        def show_on_ui():
            cmd=0
            try:
                hwnd=int(w.native.Handle.ToInt64())
                px,py=cursor_position()
                cmd=track_native_popup_menu(hwnd,spec,px,py)
            except Exception:
                cmd=0
            finally:
                with self.mutex:self._menu_open=False
            if cmd>0:
                threading.Thread(target=self.dispatch_menu_command,args=(cmd,spec),daemon=True).start()
        try:
            from System import Action
            w.native.BeginInvoke(Action(show_on_ui))
            return {"ok":True,"native":True}
        except Exception:
            with self.mutex:self._menu_open=False
            return {"ok":False,"native":False}

    def drag_start(self):
        with self.mutex:
            if self.prefs["locked"] or self.window is None or not self.visible:return {"ok":False}
            _,(x,y,_,_)=native_bounds(self.window);px,py=cursor_position()
            self.drag=(x,y,px,py);self.drag_origin=(px,py);self.lifted=False;self.pendingAgentState=None
            return {"ok":True}

    def drag_move(self):
        with self.mutex:
            if not self.drag or not self.window or not self.visible or self.prefs["locked"]:return {"ok":False}
            x,y,px,py=self.drag;nx,ny=cursor_position()
            ox,oy=self.drag_origin or (px,py)
            if not self.lifted and ((nx-ox)**2+(ny-oy)**2)**0.5>LIFT_THRESHOLD_PX:
                self.lifted=True;self.pendingAgentState=None
            move_native(self.window,x+nx-px,y+ny-py);return {"ok":True}

    def _agent_display(self,now):
        """Map the current Agent phase (plus drop feedback) to a presentation state."""
        variant=PHASE_AVATARS.get(self.phase,"idle")
        if variant not in AGENT_DISPLAY_STATES:variant="idle"
        if self.phase in ("idle","complete") and self.feedback and self.feedback_at is not None and now-self.feedback_at<3.5:
            variant="receiving" if self.feedback["status"] in ("pending","accepted") else "error"
        return variant

    def _note_agent_display(self,variant):
        if self.lifted and variant in AGENT_DISPLAY_STATES:
            self.pendingAgentState=variant  # only the latest valid state is kept

    def _release_lift(self):
        pending=self.pendingAgentState
        self.lifted=False;self.pendingAgentState=None
        return pending if pending in AGENT_DISPLAY_STATES else None

    def lume_assets(self):
        with self.mutex:
            if self._lume_cache is None:
                self._lume_cache=probe_lume_assets(self.root)
            probe=self._lume_cache
            return {"available":bool(probe.get("available")),"frames":dict(probe.get("frames",{})),
                    "states":{k:list(v) for k,v in probe.get("states",{}).items()},"fallback":probe.get("fallback","builtin"),
                    "states_available":list(COMPANION_STATES)}

    def drag_end(self):
        with self.mutex:
            if not self.drag or not self.window:
                self.drag=None;self._release_lift();return {"ok":False}
            self.drag=None;self.drag_origin=None
            self._release_lift()
            _,(x,y,_,_)=native_bounds(self.window)
            x,y=move_native(self.window,x,y,clamp=True);self.prefs.update(x=x,y=y);self.save()
            return {"ok":True,"x":x,"y":y}

    def avatar(self,ident):
        with self.mutex:
            allowed={self.prefs["avatar"],*self.prefs.get("state_avatars",{}).values(),*self.prefs.get("interaction_avatars",{}).values()}
            if not isinstance(ident,str) or ident not in allowed or not _ID.fullmatch(ident):return ""
            p=self.directory/(ident+".png")
            try:
                if _safe_directory(self.parent.data_dir)!=self.directory:return ""
                if p.is_symlink() or p.stat().st_nlink!=1 or p.stat().st_size>MAX_AVATAR:return ""
                data=p.read_bytes()
                if hashlib.sha256(data).hexdigest()!=ident:return ""
                return "data:image/png;base64,"+base64.b64encode(data).decode("ascii")
            except (OSError,ValueError):return ""

    def set_avatar(self,encoded):
        try:
            raw=_avatar_bytes(encoded);ident=hashlib.sha256(raw).hexdigest()
            with self.mutex:
                if _safe_directory(self.parent.data_dir)!=self.directory:raise ValueError("Invalid avatar directory")
                _atomic(self.directory/(ident+".png"),raw);self._replace_prefs({**self.prefs,"avatar":ident})
            return {"ok":True}
        except Exception:return {"ok":False,"error":self.message("图片无效或已超过大小限制。","Invalid or oversized avatar image.")}

    def reset_avatar(self):
        with self.mutex:self._replace_prefs({**self.prefs,"avatar":""})
        return {"ok":True}

    def set_state_avatar(self,state,encoded):
        if state not in AVATAR_STATES:return {"ok":False,"error":self.message("无效的形象状态。","Invalid companion state.")}
        try:
            raw=_avatar_bytes(encoded);ident=hashlib.sha256(raw).hexdigest()
            with self.mutex:
                if _safe_directory(self.parent.data_dir)!=self.directory:raise ValueError("Invalid avatar directory")
                _atomic(self.directory/(ident+".png"),raw)
                self._replace_prefs({**self.prefs,"state_avatars":{**self.prefs.get("state_avatars",{}),state:ident}})
            return {"ok":True,"state":state}
        except Exception:return {"ok":False,"error":self.message("图片无效或已超过大小限制。","Invalid or oversized avatar image.")}

    def reset_state_avatar(self,state):
        if state not in AVATAR_STATES:return {"ok":False,"error":self.message("无效的形象状态。","Invalid companion state.")}
        with self.mutex:self._replace_prefs({**self.prefs,"state_avatars":{k:v for k,v in self.prefs.get("state_avatars",{}).items() if k!=state}})
        return {"ok":True,"state":state}

    def set_interaction_avatar(self,state,encoded):
        if state not in INTERACTION_STATES:return {"ok":False,"error":self.message("无效的动作状态。","Invalid interaction state.")}
        try:
            raw=_avatar_bytes(encoded);ident=hashlib.sha256(raw).hexdigest()
            with self.mutex:
                if _safe_directory(self.parent.data_dir)!=self.directory:raise ValueError("Invalid avatar directory")
                _atomic(self.directory/(ident+".png"),raw)
                self._replace_prefs({**self.prefs,"interaction_avatars":{**self.prefs.get("interaction_avatars",{}),state:ident}})
            return {"ok":True,"state":state}
        except Exception:return {"ok":False,"error":self.message("图片无效或已超出大小限制。","Invalid or oversized interaction image.")}

    def reset_interaction_avatar(self,state):
        if state not in INTERACTION_STATES:return {"ok":False,"error":self.message("无效的动作状态。","Invalid interaction state.")}
        with self.mutex:self._replace_prefs({**self.prefs,"interaction_avatars":{k:v for k,v in self.prefs.get("interaction_avatars",{}).items() if k!=state}})
        return {"ok":True,"state":state}

    def export_pack_bytes(self):
        from companion_pack import encode,decode
        with self.mutex:
            if _safe_directory(self.parent.data_dir)!=self.directory:raise ValueError("Invalid avatar directory")
            roles={"default":self.prefs["avatar"],**self.prefs.get("state_avatars",{})}
            images={}
            for role,ident in roles.items():
                if not ident:continue
                value=self.avatar(ident)
                if not value:raise ValueError("Configured image missing or altered")
                # Export canonical, re-encoded PNG bytes, even if somebody
                # manually edited the local image mapping outside the app.
                images[role]=_avatar_bytes(value.split(",",1)[1])
            payload=encode(images)
        # Verify every image before delivering a shareable file.
        decode(payload,_avatar_bytes)
        return payload

    def export_pack(self):
        try:
            import webview
            payload=self.export_pack_bytes()
            if not self.window:return {"ok":False,"error":self.message("小助手未打开","Companion is not open.")}
            picked=self.window.create_file_dialog(webview.FileDialog.SAVE,save_filename="Lume.lumecompanion",
                                                 file_types=("Lume companion (*.lumecompanion)",))
            if not picked:return {"cancelled":True}
            dst=Path(picked if isinstance(picked,str) else picked[0])
            if dst.suffix.lower()!=".lumecompanion":return {"ok":False,"error":self.message("请选择 .lumecompanion 文件名","Choose a .lumecompanion file.")}
            # Never overwrite a user's existing export, even after chooser selection.
            with dst.open("xb+") as out:
                out.write(payload);out.flush();os.fsync(out.fileno())
                out.seek(0)
                if out.read()!=payload:raise OSError("Export verification failed")
            return {"ok":True}
        except FileExistsError:return {"ok":False,"error":self.message("文件已存在，请选择新文件名","File already exists. Choose a new name.")}
        except Exception:return {"ok":False,"error":self.message("形象包无法导出，请确认已设置有效形象","Could not export images. Check the destination and images.")}

    def import_pack(self,encoded):
        from companion_pack import MAX_PACK,decode
        try:
            if not isinstance(encoded,str) or len(encoded)>((MAX_PACK+2)//3)*4:raise ValueError()
            raw=base64.b64decode(encoded,validate=True)
            assets=decode(raw,_avatar_bytes)
            with self.mutex:
                if _safe_directory(self.parent.data_dir)!=self.directory:raise ValueError("Invalid avatar directory")
                # Validate the full pack before changing the active mapping.
                # A failed save must not change active state or other prefs.
                old=normalize(self.prefs)
                for ident,content in assets.values():
                    _atomic(self.directory/(ident+".png"),content)
                replacement={**old,"avatar":assets.get("default",("",None))[0],
                             "state_avatars":{role:ident for role,(ident,_) in assets.items() if role!="default"}}
                _atomic(self.prefs_file,json.dumps(normalize(replacement),ensure_ascii=True,separators=(",",":")).encode("utf8"))
                self.prefs=replacement
            return {"ok":True,"count":len(assets)}
        except Exception:return {"ok":False,"error":self.message("形象包无效或保存失败，原形象未更改","Invalid pack or save failed; original images retained.")}

    def _feedback(self,token,status,count):
        self.feedback={"id":token,"status":status,"count":count};self.feedback_at=self.clock()

    def offer_files(self,items):
        if self.parent._running or self.parent._reading:return {"ok":False,"error":self.message("任务或附件正在处理。","Task or attachment read in progress.")}
        try:payload=_drop_payload(items)
        except (ValueError,TypeError,OverflowError):return {"ok":False,"error":self.message("不支持的文件或已超过附件大小限制。","Unsupported file or attachment size limit.")}
        with self.mutex:
            context=self.context
            if self.closing_parent or not self.visible or not context or not self._workspace_matches(context[2]):
                return {"ok":False,"error":self.message("请先在主窗口打开可接收附件的对话。","Open a conversation that can accept attachments in the main window.")}
            if self.active_offer or (self.pending and self.pending[1]>self.clock()):
                return {"ok":False,"error":self.message("已有待处理的附件。","A previous attachment offer is waiting.")}
            token=secrets.token_hex(16)
            self.pending=(token,self.clock()+60,payload,context);self._feedback(token,"pending",len(payload))
        self.parent._emit("companion_drop",token,count=len(payload),epoch=context[0],cid=context[1]);self.open_main()
        return {"ok":True,"count":len(payload)}

    def consume_files(self,cid,token,epoch):
        with self.mutex:
            pending=self.pending
            if not pending or pending[0]!=token:return {"error":self.message("附件请求已过期。","Attachment offer expired.")}
            self.pending=None;context=pending[3]
            if (self.clock()>pending[1] or (epoch,cid)!=context[:2] or self.context!=context or not self._workspace_matches(context[2]) or self.closing_parent):
                self._feedback(token,"failed",0);return {"error":self.message("对话或工作区已更改，请重新拖放。","Conversation or workspace changed. Drop the files again.")}
            self.active_offer=token
        staged=[]
        try:
            if self.parent._running or self.parent._reading:raise ValueError(self.message("任务或附件正在处理。","Task or attachment read in progress."))
            for name,encoded in pending[2]:
                if not self._offer_current(token,context):raise ValueError(self.message("附件范围已变更。","Attachment scope changed."))
                res=self.parent.add_attachment(cid,name,encoded)
                if not res.get("attachment"):raise ValueError(self.message("无法添加附件。","File could not be added."))
                staged.append(res)
            if not self._offer_current(token,context):raise ValueError(self.message("附件范围已变更。","Attachment scope changed."))
            with self.mutex:self._feedback(token,"accepted",len(staged))
            return {"ok":True,"files":staged}
        except Exception:
            for item in staged:self.parent.remove_attachment(cid,item["attachment"]["id"])
            with self.mutex:self._feedback(token,"failed",0)
            return {"error":self.message("附件未添加，请检查文件、对话或工作区后重新拖放。","Attachments not added. Check files, conversation or workspace and drop again.")}
        finally:
            with self.mutex:
                if self.active_offer==token:self.active_offer=None

class CompanionAPI:
    """Expose no general-purpose Bridge methods to the transparent window."""
    def __init__(self,host):self._host=host
    def snapshot(self):return self._host.snapshot()
    def open_main(self):return self._host.open_main()
    def toggle_top(self):return self._host.toggle_top()
    def toggle_lock(self):return self._host.toggle_lock()
    def reset_position(self):return self._host.reset_position()
    def set_scale(self,scale):return self._host.set_scale(scale)
    def context_menu(self):return self._host.context_menu()
    def drag_start(self):return self._host.drag_start()
    def drag_move(self):return self._host.drag_move()
    def drag_end(self):return self._host.drag_end()
    def avatar(self,ident):return self._host.avatar(ident)
    def lume_assets(self):return self._host.lume_assets()
    def set_avatar(self,encoded):return self._host.set_avatar(encoded)
    def reset_avatar(self):return self._host.reset_avatar()
    def set_state_avatar(self,state,encoded):return self._host.set_state_avatar(state,encoded)
    def reset_state_avatar(self,state):return self._host.reset_state_avatar(state)
    def set_interaction_avatar(self,state,encoded):return self._host.set_interaction_avatar(state,encoded)
    def reset_interaction_avatar(self,state):return self._host.reset_interaction_avatar(state)
    def export_pack(self):return self._host.export_pack()
    def import_pack(self,encoded):return self._host.import_pack(encoded)
    def hide(self):return self._host.hide()
    def offer_files(self,items):return self._host.offer_files(items)
