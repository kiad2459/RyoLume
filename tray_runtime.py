"""Windows notification-area lifecycle, AUMID attribution, and profile-scoped single-instance gate."""
from __future__ import annotations
import ctypes
import hashlib
import os
import re
import subprocess
import sys
import threading
from ctypes import wintypes
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

APP_DISPLAY_NAME="LumeGlide"
DEFAULT_AUMID="LumeGlide.Desktop.Beta"
_AUMID_RE=re.compile(r"[A-Za-z0-9._-]{1,128}\Z")
_CREATE_NO_WINDOW=0x08000000
_TOAST_PS_SCRIPT=(
    "$ErrorActionPreference='Stop';"
    "$aumid=$env:LUME_TOAST_AUMID;"
    "$xmlText=$env:LUME_TOAST_XML;"
    "if(-not $aumid -or -not $xmlText){exit 2};"
    "$null=[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime];"
    "$null=[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime];"
    "$doc=New-Object Windows.Data.Xml.Dom.XmlDocument;"
    "$doc.LoadXml($xmlText);"
    "$toast=New-Object Windows.UI.Notifications.ToastNotification $doc;"
    "$toast.Tag='lumeglide-tray';"
    "$toast.Group='lumeglide';"
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($aumid).Show($toast);"
)

def aumid_for_version(version:str|None=None)->str:
    if isinstance(version,str) and version.strip() and "beta" not in version.casefold():
        return "LumeGlide.Desktop"
    return DEFAULT_AUMID

def resolve_toast_icon(icon_path)->str|None:
    if not icon_path:return None
    try:
        p=Path(icon_path)
        png=p.with_name("icon-256.png")
        if png.is_file():return str(png.resolve())
        if p.is_file():return str(p.resolve())
    except OSError:
        return None
    return None

def _registry_isolated(test:bool=False)->bool:
    return bool(test or os.environ.get("LUMEGLIDE_DISABLE_REGISTRY")=="1" or sys.platform!="win32")

def set_process_aumid(aumid:str=DEFAULT_AUMID,*,test:bool=False,setter=None)->dict:
    if not isinstance(aumid,str) or not _AUMID_RE.fullmatch(aumid):
        return {"ok":False,"error":"invalid_aumid"}
    if setter is not None:
        setter(aumid)
        return {"ok":True,"aumid":aumid,"hook":True}
    if _registry_isolated(test):
        return {"ok":False,"skipped":True,"aumid":aumid}
    try:
        shell32=ctypes.WinDLL("shell32",use_last_error=True)
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes=[wintypes.LPCWSTR]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype=ctypes.c_long
        hr=int(shell32.SetCurrentProcessExplicitAppUserModelID(aumid))
        return {"ok":hr==0,"hr":hr,"aumid":aumid}
    except OSError as exc:
        return {"ok":False,"aumid":aumid,"error":str(exc)}

def register_app_user_model_id(
    aumid:str=DEFAULT_AUMID,
    display_name:str=APP_DISPLAY_NAME,
    icon_path=None,
    *,
    test:bool=False,
    writer=None,
)->dict:
    """Register current-user HKCU AppUserModelId metadata (never HKLM / never elevated).

    Isolated tests and LUMEGLIDE_DISABLE_REGISTRY=1 skip real HKCU writes.
    """
    if not isinstance(aumid,str) or not _AUMID_RE.fullmatch(aumid):
        return {"ok":False,"error":"invalid_aumid"}
    if not isinstance(display_name,str) or not display_name.strip():
        display_name=APP_DISPLAY_NAME
    icon_uri=resolve_toast_icon(icon_path)
    if writer is not None:
        writer(aumid,display_name,icon_uri)
        return {"ok":True,"aumid":aumid,"display_name":display_name,"icon_uri":icon_uri,"hook":True}
    if _registry_isolated(test):
        return {"ok":False,"skipped":True,"aumid":aumid,"display_name":display_name,"icon_uri":icon_uri}
    try:
        import winreg
        subkey=f"Software\\Classes\\AppUserModelId\\{aumid}"
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,subkey,0,winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key,"DisplayName",0,winreg.REG_SZ,display_name)
            if icon_uri:
                winreg.SetValueEx(key,"IconUri",0,winreg.REG_EXPAND_SZ,icon_uri)
        return {"ok":True,"aumid":aumid,"display_name":display_name,"icon_uri":icon_uri,"scope":"HKCU"}
    except OSError as exc:
        return {"ok":False,"aumid":aumid,"error":str(exc)}

def build_toast_xml(title:str,message:str)->str:
    safe_title=_xml_escape(str(title or APP_DISPLAY_NAME))
    safe_body=_xml_escape(str(message or ""))
    return (
        "<toast><visual><binding template=\"ToastGeneric\">"
        f"<text>{safe_title}</text><text>{safe_body}</text>"
        "</binding></visual></toast>"
    )

def send_windows_toast(
    title:str,
    message:str,
    aumid:str=DEFAULT_AUMID,
    *,
    test:bool=False,
    runner=None,
)->bool:
    if not isinstance(aumid,str) or not _AUMID_RE.fullmatch(aumid):
        return False
    xml_text=build_toast_xml(title,message)
    if runner is not None:
        try:return bool(runner(aumid,xml_text))
        except Exception:return False
    if _registry_isolated(test):
        return False
    env=dict(os.environ)
    env["LUME_TOAST_AUMID"]=aumid
    env["LUME_TOAST_XML"]=xml_text
    try:
        proc=subprocess.run(
            ["powershell.exe","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-Command",_TOAST_PS_SCRIPT],
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_CREATE_NO_WINDOW,
        )
        return proc.returncode==0
    except Exception:
        return False

class InstanceGate:
    def __init__(self,profile):
        self.k=ctypes.WinDLL("kernel32",use_last_error=True)
        k=self.k
        k.CreateEventW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.BOOL,wintypes.LPCWSTR]
        k.CreateEventW.restype=wintypes.HANDLE
        k.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
        k.CreateMutexW.restype=wintypes.HANDLE
        k.SetEvent.argtypes=[wintypes.HANDLE];k.SetEvent.restype=wintypes.BOOL
        k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];k.WaitForSingleObject.restype=wintypes.DWORD
        k.CloseHandle.argtypes=[wintypes.HANDLE];k.CloseHandle.restype=wintypes.BOOL
        suffix=hashlib.sha256(str(profile).casefold().encode("utf8")).hexdigest()[:24]
        name="Local\\Plume-"+suffix
        self.event=k.CreateEventW(None,False,False,name+"-activate")
        self.mutex=k.CreateMutexW(None,False,name+"-instance")
        error=ctypes.get_last_error()
        if not self.event or not self.mutex:
            self.close();raise OSError("Could not initialize profile instance gate")
        self.primary=error!=183
        if not self.primary:k.SetEvent(self.event)
    def requested(self):
        return self.k.WaitForSingleObject(self.event,0)==0
    def close(self):
        for attr in ("event","mutex"):
            handle=getattr(self,attr,None)
            if handle:self.k.CloseHandle(handle);setattr(self,attr,None)

class WindowsTray:
    def __init__(self,form,bridge,icon_path,gate=None,test=False,aumid=None,toast_runner=None,reg_writer=None,aumid_setter=None):
        from System import Action
        from System.Drawing import Icon, Color, Font, SolidBrush, Pen, Rectangle
        from System.Windows.Forms import NotifyIcon, ContextMenuStrip, ToolStripMenuItem, ToolStripSeparator, ToolStripProfessionalRenderer, Padding, Timer, FormWindowState, CloseReason, SystemInformation
        self.Action=Action;self.form=form;self.bridge=bridge;self.gate=gate;self.test=test
        self.states=FormWindowState;self.reason=CloseReason;self.exiting=False;self.notice=False;self.last_approval=None
        self.disposed=False
        self.aumid=aumid or aumid_for_version(getattr(bridge,"app_version",None))
        self.toast_icon_path=resolve_toast_icon(icon_path)
        self.toast_runner=toast_runner
        if not test:
            set_process_aumid(self.aumid,test=test,setter=aumid_setter)
            register_app_user_model_id(self.aumid,APP_DISPLAY_NAME,self.toast_icon_path,test=test,writer=reg_writer)
        self.icon=NotifyIcon();self.icon.Icon=Icon(str(icon_path));self.icon.Text=APP_DISPLAY_NAME
        self.menu=ContextMenuStrip();self.menu.ShowImageMargin=False;self.menu.ShowCheckMargin=False
        self.menu.Font=Font("Segoe UI",10.0);self.menu.Padding=Padding(6,6,6,6)
        self.show_item=ToolStripMenuItem("打开 LumeGlide");self.show_item.Click+=lambda *_:self.restore()
        self.state_item=ToolStripMenuItem("● 就绪");self.state_item.Enabled=False
        self.quit_item=ToolStripMenuItem("完全退出");self.quit_item.Click+=lambda *_:self.request_exit()
        for item in (self.show_item,self.state_item,self.quit_item):
            item.Padding=Padding(13,7,13,7)
        self.menu.Items.Add(self.show_item);self.menu.Items.Add(self.state_item);self.menu.Items.Add(ToolStripSeparator());self.menu.Items.Add(self.quit_item)
        def palette():
            theme=self.bridge._config.get("appearance",{}).get("theme","system")
            dark=theme=="dark"
            return (Color.FromArgb(34,33,45),Color.FromArgb(250,247,242),Color.FromArgb(55,50,78),Color.FromArgb(185,172,232),Color.FromArgb(70,66,90)) if dark else (Color.FromArgb(250,248,245),Color.FromArgb(37,36,49),Color.FromArgb(239,236,247),Color.FromArgb(107,91,168),Color.FromArgb(228,224,233))
        def refresh(*_):
            bg,ink,soft,accent,border=palette();self.menu.BackColor=bg;self.menu.ForeColor=ink
            english=self.bridge._config.get("general",{}).get("language")=="en"
            self.show_item.Text="Open LumeGlide" if english else "打开 LumeGlide"
            self.state_item.Text=("● Working" if english else "● 运行中") if self.bridge._running else ("● Ready" if english else "● 就绪")
            self.quit_item.Text="Exit LumeGlide" if english else "完全退出"
            for item in (self.show_item,self.quit_item):item.BackColor=bg;item.ForeColor=ink
            self.state_item.BackColor=bg;self.state_item.ForeColor=accent
        renderer=ToolStripProfessionalRenderer()
        def background(sender,e):
            if not e.Item.Selected:return
            _,_,soft,_,_=palette();brush=SolidBrush(soft)
            try:e.Graphics.FillRectangle(brush,Rectangle(1,1,max(1,e.Item.Width-2),max(1,e.Item.Height-2)))
            finally:brush.Dispose()
        def border_draw(sender,e):
            *_,border=palette();pen=Pen(border)
            try:e.Graphics.DrawRectangle(pen,0,0,max(1,e.ToolStrip.Width-1),max(1,e.ToolStrip.Height-1))
            finally:pen.Dispose()
        renderer.RenderMenuItemBackground+=background;renderer.RenderToolStripBorder+=border_draw
        self.menu.Renderer=renderer;self.menu.Opening+=refresh;refresh()
        self.icon.ContextMenuStrip=self.menu;self.icon.DoubleClick+=lambda *_:self.restore()
        self.icon.BalloonTipClicked+=lambda *_:self.restore()
        self.icon.Visible=not test
        self.timer=Timer();self.timer.Interval=500;self.timer.Tick+=self.tick
        if not test:form.FormClosing+=self.on_closing;self.timer.Start()
        form.FormClosed+=self.dispose
    def ui(self,fn):
        if self.form.InvokeRequired:self.form.Invoke(self.Action(fn))
        else:fn()
    def _show_balloon(self,message):
        if self.disposed or self.exiting:return
        self.icon.BalloonTipTitle=APP_DISPLAY_NAME;self.icon.BalloonTipText=message;self.icon.ShowBalloonTip(2500)
    def ball(self,message):
        if self.test:return
        if self.toast_runner is not None:
            if not send_windows_toast(APP_DISPLAY_NAME,message,aumid=self.aumid,test=False,runner=self.toast_runner):
                self._show_balloon(message)
            return
        def deliver():
            ok=send_windows_toast(APP_DISPLAY_NAME,message,aumid=self.aumid,test=self.test)
            if not ok and not self.disposed and not self.exiting:
                try:self.ui(lambda:self._show_balloon(message))
                except Exception:pass
        threading.Thread(target=deliver,daemon=True).start()
    def hide(self):
        def apply():
            self.form.Hide()
            if not self.notice:
                self.notice=True;self.ball("已收起到系统托盘，正在执行的任务会继续。")
        self.ui(apply);return {"ok":True,"background":True}
    def restore(self):
        def apply():
            self.form.Show()
            if self.form.WindowState==self.states.Minimized:self.form.WindowState=self.states.Normal
            self.form.Activate()
        self.ui(apply)
    def request_exit(self):
        # Reveal the app so a save error is visible rather than silently
        # discarding pending appearance input from a hidden window.
        self.restore()
        self.bridge.native_close_requested("exit")
        return {"ok":True,"pending":True}
    def exit(self):
        if self.bridge._running or getattr(self.bridge,"_connecting",False) or getattr(self.bridge,"_studio_busy",lambda:False)():
            self.ui(lambda:self.ball("任务正在运行，请先停止或等待任务结束，再完全退出。"))
            return {"ok":False,"error":"任务正在运行，请先停止或等待任务结束，再完全退出。"}
        def apply():
            self.exiting=True;self.form.Close()
        self.ui(apply);return {"ok":True}
    def tick(self,*_):
        if self.gate and self.gate.requested():self.restore()
        approval=self.bridge._approval
        nonce=approval[0] if approval else None
        if nonce and nonce!=self.last_approval and not self.form.Visible:self.ball("有任务等待你的批准，点击打开 LumeGlide。")
        self.last_approval=nonce
    def on_closing(self,sender,event):
        if not self.exiting and event.CloseReason==self.reason.UserClosing:
            event.Cancel=True;self.form.BeginInvoke(self.Action(self.bridge.native_close_requested))
    def dispose(self,*_):
        self.disposed=True
        self.timer.Stop();self.timer.Dispose();self.icon.Visible=False;self.icon.Dispose();self.menu.Dispose()
    def test_cycle(self):
        result={}
        def apply():
            before=self.form.Opacity;self.form.Opacity=0
            try:
                self.form.Show();self.hide();result["hidden"]=not self.form.Visible
                self.restore();result["restored"]=bool(self.form.Visible)
            finally:self.form.Hide();self.form.Opacity=before
        self.ui(apply);return result
