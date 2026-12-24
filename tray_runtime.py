"""Windows notification-area lifecycle and profile-scoped single-instance gate."""
from __future__ import annotations
import ctypes
import hashlib
from ctypes import wintypes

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
    def __init__(self,form,bridge,icon_path,gate=None,test=False):
        from System import Action
        from System.Drawing import Icon, Color, Font, SolidBrush, Pen, Rectangle
        from System.Windows.Forms import NotifyIcon, ContextMenuStrip, ToolStripMenuItem, ToolStripSeparator, ToolStripProfessionalRenderer, Padding, Timer, FormWindowState, CloseReason, SystemInformation
        self.Action=Action;self.form=form;self.bridge=bridge;self.gate=gate;self.test=test
        self.states=FormWindowState;self.reason=CloseReason;self.exiting=False;self.notice=False;self.last_approval=None
        self.icon=NotifyIcon();self.icon.Icon=Icon(str(icon_path));self.icon.Text="LumeGlide"
        self.menu=ContextMenuStrip();self.menu.ShowImageMargin=False;self.menu.ShowCheckMargin=False
        self.menu.Font=Font("Segoe UI",10.0);self.menu.Padding=Padding(6,6,6,6)
        self.show_item=ToolStripMenuItem("打开 LumeGlide");self.show_item.Click+=lambda *_:self.restore()
        self.state_item=ToolStripMenuItem("● 就绪");self.state_item.Enabled=False
        self.quit_item=ToolStripMenuItem("完全退出");self.quit_item.Click+=lambda *_:self.exit()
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
    def ball(self,message):
        if self.test:return
        self.icon.BalloonTipTitle="LumeGlide";self.icon.BalloonTipText=message;self.icon.ShowBalloonTip(2500)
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
    def exit(self):
        if self.bridge._running or getattr(self.bridge,"_connecting",False):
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
