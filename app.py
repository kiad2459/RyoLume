"""Desktop UI: Windows RyoLume 0.1."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading, queue, os
from core import Endpoint, Tools
from agent_engine import agent_run
from permission_policy import PermissionPolicy, SessionConsent, DEFAULT_MODES, STRICT

APP=Path(__file__).resolve().parent
DEMO=APP/"workspace"
BLUE="#6B5BA8"
PAPER="#FAF8F5"
INK="#252431"
LILAC="#EFECF7"
MUTED="#6A6877"
BRANDING=APP/"assets"/"branding"/"ryolume"
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("RyoLume · Windows V0.1 · LangChain")
        self.geometry(f"{min(1050,self.winfo_screenwidth()-60)}x{min(740,self.winfo_screenheight()-120)}"); self.minsize(700,520)
        self.configure(bg=PAPER)
        icon=BRANDING/"plume.ico"
        if icon.is_file():
            try: self.iconbitmap(str(icon))
            except tk.TclError: pass
        style=ttk.Style(self)
        for name in ("TFrame","TLabelframe","TLabelframe.Label","TLabel","TCheckbutton"):
            style.configure(name,background=PAPER,foreground=INK)
        self.q=queue.Queue(); self.stop=threading.Event(); self.running=False
        self.discovery_serial=0; self.last_discovery=None; self.model_status=tk.StringVar(value="填入 API 地址和 Key 后自动获取模型")
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.base=tk.StringVar(value="http://127.0.0.1:11434/v1")
        self.model=tk.StringVar(value="")
        self.key=tk.StringVar()
        self.workspace=tk.StringVar(value=str(DEMO))
        self.remote=tk.BooleanVar(value=False)
        self.remote_remember=tk.BooleanVar(value=False)
        self.permission_mode=tk.StringVar(value=STRICT)
        self.consent=SessionConsent()
        self.status=tk.StringVar(value="就绪 · 请配置模型或使用手动命令")
        self.build()
        self.after(60,self.poll)
        self.base.trace_add("write",self.invalidate_models)
        self.key.trace_add("write",self.invalidate_models)
        for variable in (self.base,self.key,self.workspace,self.remote,self.remote_remember,self.permission_mode):
            variable.trace_add("write",lambda *args:self.consent.clear())
        self.after(350,self.auto_models_local)
    def build(self):
        self.columnconfigure(0,weight=1);self.rowconfigure(1,weight=1)
        header=tk.Frame(self,bg=PAPER,height=55)
        header.grid(row=0,column=0,sticky="ew");header.grid_propagate(False)
        try:
            self.brand_icon=tk.PhotoImage(file=str(BRANDING/"icon-256.png")).subsample(8,8)
            tk.Label(header,image=self.brand_icon,bg=PAPER).pack(side="left",padx=(14,2))
        except tk.TclError: self.brand_icon=None
        tk.Label(header,text="RyoLume",font=("Segoe UI",18,"bold"),fg=INK,bg=PAPER).pack(side="left",padx=6,pady=6)
        tk.Label(header,text="Windows · LangChain",font=("Microsoft YaHei UI",10),fg=MUTED,bg=PAPER).pack(side="right",padx=16)
        body=ttk.Frame(self,padding=(12,8));body.grid(row=1,column=0,sticky="nsew");body.columnconfigure(0,weight=1);body.rowconfigure(1,weight=1)
        settings=ttk.LabelFrame(body,text="模型、权限与工作区",padding=6);settings.grid(row=0,column=0,sticky="ew",pady=(0,6))
        settings.columnconfigure(1,weight=1);settings.columnconfigure(3,weight=1)
        ttk.Label(settings,text="API 地址").grid(row=0,column=0,sticky="w",padx=3)
        base_entry=ttk.Entry(settings,textvariable=self.base);base_entry.grid(row=0,column=1,sticky="ew",padx=3);base_entry.bind("<FocusOut>",lambda e:self.auto_models_local())
        ttk.Label(settings,text="模型").grid(row=0,column=2,sticky="w",padx=5)
        model_row=ttk.Frame(settings);model_row.grid(row=0,column=3,sticky="ew",padx=3);model_row.columnconfigure(0,weight=1)
        self.model_box=ttk.Combobox(model_row,textvariable=self.model,state="normal",values=());self.model_box.grid(row=0,column=0,sticky="ew")
        ttk.Button(model_row,text="获取",command=lambda:self.fetch_models(True)).grid(row=0,column=1,padx=(4,0))
        ttk.Label(settings,text="API Key").grid(row=1,column=0,sticky="w",padx=3)
        key_entry=ttk.Entry(settings,textvariable=self.key,show="*");key_entry.grid(row=1,column=1,sticky="ew",padx=3,pady=3)
        key_entry.bind("<FocusOut>",lambda e:self.auto_models_key());key_entry.bind("<Return>",lambda e:self.fetch_models(True))
        ttk.Checkbutton(settings,text="允许远程任务内容",variable=self.remote).grid(row=1,column=2,columnspan=2,sticky="w",padx=5)
        ttk.Label(settings,text="权限档位").grid(row=2,column=0,sticky="w",padx=3)
        self.permission_box=ttk.Combobox(settings,textvariable=self.permission_mode,values=DEFAULT_MODES,state="readonly",width=15);self.permission_box.grid(row=2,column=1,sticky="ew",padx=3)
        ttk.Checkbutton(settings,text="远程授权记住本次窗口会话",variable=self.remote_remember).grid(row=2,column=2,columnspan=2,sticky="w",padx=5)
        ttk.Label(settings,text="工作区").grid(row=3,column=0,sticky="w",padx=3)
        ttk.Entry(settings,textvariable=self.workspace).grid(row=3,column=1,columnspan=2,sticky="ew",padx=3)
        ttk.Button(settings,text="选择文件夹",command=self.choose).grid(row=3,column=3,sticky="e",padx=3)
        ttk.Label(settings,textvariable=self.model_status,foreground=BLUE).grid(row=4,column=0,columnspan=4,sticky="w",padx=3)
        left=ttk.LabelFrame(body,text="对话 · 执行记录",padding=4);left.grid(row=1,column=0,sticky="nsew")
        left.columnconfigure(0,weight=1);left.rowconfigure(0,weight=1)
        self.chat_canvas=tk.Canvas(left,bg="#FAF8F5",highlightthickness=0)
        scroll=ttk.Scrollbar(left,command=self.chat_canvas.yview);scroll.grid(row=0,column=1,sticky="ns")
        self.chat_canvas.configure(yscrollcommand=scroll.set);self.chat_canvas.grid(row=0,column=0,sticky="nsew")
        self.chat_frame=tk.Frame(self.chat_canvas,bg="#FAF8F5")
        self.chat_window=self.chat_canvas.create_window((0,0),window=self.chat_frame,anchor="nw")
        self.chat_bubbles=[];self.tool_cards=[]
        self.chat_frame.bind("<Configure>",lambda e:self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all")))
        self.chat_canvas.bind("<Configure>",self.resize_chat)
        self.chat_canvas.bind("<MouseWheel>",self.scroll_chat)
        compose=ttk.LabelFrame(body,text="输入任务  ·  Enter 发送 / Ctrl+Enter 换行",padding=5);compose.grid(row=2,column=0,sticky="ew",pady=(6,0));compose.columnconfigure(0,weight=1)
        self.input=tk.Text(compose,height=3,wrap="word",font=("Microsoft YaHei UI",11),relief="solid",bd=1,padx=8,pady=5)
        self.input.grid(row=0,column=0,sticky="ew");self.input.bind("<Return>",self.enter_send);self.input.bind("<Control-Return>",self.insert_newline)
        buttons=ttk.Frame(compose);buttons.grid(row=1,column=0,sticky="ew",pady=(4,0))
        ttk.Button(buttons,text="示例任务",command=self.example).pack(side="left")
        self.manual_btn=ttk.Button(buttons,text="手动命令",command=lambda:self.start(True));self.manual_btn.pack(side="left",padx=4)
        self.stop_btn=ttk.Button(buttons,text="停止",command=self.request_stop,state="disabled");self.stop_btn.pack(side="right",padx=4)
        self.run_btn=tk.Button(buttons,text="发送 Agent",command=lambda:self.start(False),bg=BLUE,fg="#FFFFFF",activebackground="#55458D",activeforeground="#FFFFFF",bd=0,highlightthickness=0,padx=14,pady=4,cursor="hand2");self.run_btn.pack(side="right")
        ttk.Label(self,textvariable=self.status,padding=(10,3),background="#EFECF7",foreground="#252431").grid(row=2,column=0,sticky="ew")
        self.append("欢迎使用 RyoLume。选择项目和权限，再输入任务。远程资料授权与执行授权是独立的。")
    def enter_send(self,event=None):
        if self.running:
            self.status.set("当前任务执行中，可以先编辑下一条；停止或结束后发送。")
        else:self.start(False)
        return "break"
    def insert_newline(self,event=None):
        self.input.insert("insert","\n")
        return "break"
    def invalidate_models(self,*args):
        self.discovery_serial+=1
        self.last_discovery=None
        self.model_box.configure(values=())
        self.model.set("")
        self.model_status.set("填写完整地址和 Key 后获取模型；也可手动输入")
    def auto_models_local(self):
        from urllib.parse import urlsplit
        try:
            host=urlsplit(self.base.get().strip()).hostname
        except ValueError:return
        if host in {"localhost","127.0.0.1","::1"} and not self.key.get():
            self.fetch_models()
    def auto_models_key(self):
        from urllib.parse import urlsplit
        try:
            host=urlsplit(self.base.get().strip()).hostname
        except ValueError:return
        # Remote discovery is initiated once the user finishes entering a key.
        if host and host not in {"localhost","127.0.0.1","::1"} and self.key.get().strip():
            self.fetch_models()
        elif not self.key.get():self.auto_models_local()
    def fetch_models(self,force=False):
        base=self.base.get().strip(); key=self.key.get().strip()
        if not base:return
        credentials=(base,key)
        if not force and self.last_discovery==credentials:return
        self.last_discovery=credentials
        self.discovery_serial+=1; serial=self.discovery_serial
        self.model_status.set("正在向该 API 获取模型列表……")
        def worker():
            try: self.q.put(("models",(serial,Endpoint.list_models(base,key),None)))
            except Exception as e: self.q.put(("models",(serial,[],type(e).__name__+": "+str(e))))
        threading.Thread(target=worker,daemon=True).start()
    def choose(self):
        d=filedialog.askdirectory(initialdir=self.workspace.get() or str(APP))
        if d: self.workspace.set(d)
    def example(self):
        if self.running:return
        self.input.delete("1.0","end")
        self.input.insert("1.0","检查工作区中的 Python 项目：列出文件，找出可能的问题，给出修复预览，并执行测试验证。不要访问工作区以外的文件。")
    def resize_chat(self,event):
        self.chat_canvas.itemconfigure(self.chat_window,width=event.width)
        width=max(165,int(event.width*.69))
        for label in self.chat_bubbles:label.configure(wraplength=width)
        self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all"))
    def scroll_chat(self,event):
        self.chat_canvas.yview_scroll(-int(event.delta/120),"units")
        return "break"
    def append(self,s,role="agent"):
        s=str(s)
        row=tk.Frame(self.chat_frame,bg="#FAF8F5");row.pack(fill="x",padx=12,pady=(5,3))
        user=role=="user";tool=role=="tool"
        bg=BLUE if user else ("#F4F2F7" if tool else "#FFFFFF")
        fg="white" if user else ("#6A6877" if tool else "#252431")
        width=max(165,int(self.chat_canvas.winfo_width()*.69))
        def copy_message(event=None):
            self.clipboard_clear();self.clipboard_append(s);self.status.set("已复制这条消息")
        if tool:
            card=tk.Frame(row,bg="#F4F2F7");card.pack(anchor="w")
            first=next((line.strip() for line in s.splitlines() if line.strip()),"执行记录")
            truncate=len(s)>95 or len(s.splitlines())>1
            summary=first[:95]+(" …" if truncate else "")
            bubble=tk.Label(card,text=summary,justify="left",anchor="w",wraplength=width,font=("Microsoft YaHei UI",9),bg="#F4F2F7",fg="#6A6877",padx=9,pady=5)
            bubble.pack(anchor="w")
            self.chat_bubbles.append(bubble)
            for w in (row,card,bubble):w.bind("<MouseWheel>",self.scroll_chat)
            bubble.bind("<Button-3>",copy_message)
            if truncate:
                detail=tk.Label(card,text=s,justify="left",anchor="w",wraplength=width,font=("Consolas",9),bg="#F4F2F7",fg="#6A6877",padx=9,pady=6)
                detail.bind("<MouseWheel>",self.scroll_chat);detail.bind("<Button-3>",copy_message)
                self.chat_bubbles.append(detail)
                def toggle():
                    if detail.winfo_manager():
                        detail.pack_forget();button.configure(text="展开详情")
                    else:
                        detail.pack(anchor="w");button.configure(text="收起详情")
                button=tk.Button(card,text="展开详情",command=toggle,bd=0,highlightthickness=0,bg="#F4F2F7",fg=BLUE,font=("Microsoft YaHei UI",9),cursor="hand2",padx=9,pady=2)
                button.pack(anchor="w")
                self.tool_cards.append((detail,button))
        else:
            bubble=tk.Label(row,text=s,justify="left",anchor="w",wraplength=width,font=("Microsoft YaHei UI",11),bg=bg,fg=fg,padx=13,pady=9,relief="flat")
            bubble.pack(anchor="e" if user else "w")
            self.chat_bubbles.append(bubble)
            for w in (row,bubble):w.bind("<MouseWheel>",self.scroll_chat)
            bubble.bind("<Button-3>",copy_message)
        self.after_idle(lambda:(self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all")),self.chat_canvas.yview_moveto(1)))
    def start(self,manual):
        if self.running:return
        task=self.input.get("1.0","end").strip()
        if not task: messagebox.showwarning("请输入任务","请输入自然语言任务或 PowerShell 命令。");return
        try:
            root=Path(self.workspace.get()).resolve()
            if not root.is_dir():raise ValueError("请选择有效工作区")
            model=None if manual else Endpoint(self.base.get(),self.model.get(),self.key.get(),self.remote.get())
            policy=PermissionPolicy(self.permission_mode.get())
            remote_needed=bool(model and not model.local and not self.consent.remote_allowed(model.base,str(root),self.remote_remember.get()))
            execute_needed=not self.consent.execution_allowed(str(root),policy.mode)
            notices=[]
            if remote_needed:
                notices.append("远程 API："+model.base+"\n任务、所读代码和工具结果可能发送给该服务。范围："+str(root)+"\n"+("允许在当前窗口会话、相同地址和工作区内复用本次授权。" if self.remote_remember.get() else "仅授权本次任务。"))
            if execute_needed:
                notices.append("执行权限："+policy.mode+"\n"+policy.description+"\n范围："+str(root)+"\n仅当前窗口会话有效。请先备份工作区。")
            if notices and not messagebox.askyesno("授权确认","\n\n".join(notices)+"\n\n确认继续？"):return
            if remote_needed:self.consent.grant_remote(model.base,str(root),self.remote_remember.get())
            if execute_needed:self.consent.grant_execution(str(root),policy.mode)
        except Exception as e: messagebox.showerror("配置错误",str(e));return
        self.running=True;self.stop.clear();self.run_btn.config(state="disabled");self.manual_btn.config(state="disabled");self.stop_btn.config(state="normal")
        self.status.set("正在执行 · 写入和命令需要确认")
        self.append(task,"user")
        self.input.delete("1.0","end")
        def worker():
            def log(s):self.q.put(("log",str(s)))
            def approve(title,detail):
                ev=threading.Event();answer=[False]
                self.q.put(("approve",(title,detail,ev,answer)))
                while not ev.wait(.1):
                    if self.stop.is_set():return False
                return answer[0] and not self.stop.is_set()
            try:
                tools=Tools(root,approve,log,self.stop.is_set,policy)
                if manual:
                    result=tools.act({"action":"run_command","command":task})
                else:
                    result=agent_run(task,model,tools,log,self.stop.is_set)
                self.q.put(("reply",str(result)))
            except Exception as e:
                self.q.put(("reply","任务中止："+type(e).__name__+"："+str(e)))
            finally:self.q.put(("done",None))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,data=self.q.get_nowait()
                if kind=="log":self.append(data,"tool")
                elif kind=="reply":self.append(data,"agent")
                elif kind=="models":
                    serial,models,error=data
                    if serial!=self.discovery_serial:continue
                    if error:
                        self.model_status.set("获取失败："+error[:140]+"；可手动输入或重试")
                    else:
                        self.model_box.configure(values=models)
                        current=self.model.get()
                        if current not in models:self.model.set("deepseek-flash" if "deepseek-flash" in models else models[0])
                        self.model_status.set("已获取 "+str(len(models))+" 个模型，点击下拉框选择")
                elif kind=="approve":
                    if self.stop.is_set():data[2].set()
                    else:self.approval(*data)
                elif kind=="done":
                    self.running=False;self.run_btn.config(state="normal");self.manual_btn.config(state="normal");self.stop_btn.config(state="disabled")
                    self.status.set("已结束 · 请以实际退出码和输出为准")
        except queue.Empty:pass
        self.after(60,self.poll)
    def approval(self,title,detail,ev,answer):
        win=tk.Toplevel(self);win.title("确认操作 · "+title);win.geometry("820x570");win.transient(self);win.grab_set()
        ttk.Label(win,text="请检查下面的完整内容，再决定是否授权本次操作。",padding=10).pack(anchor="w")
        frame=ttk.Frame(win,padding=10);frame.pack(fill="both",expand=True)
        t=tk.Text(frame,wrap="word",font=("Consolas",10));s=ttk.Scrollbar(frame,command=t.yview);s.pack(side="right",fill="y");t.config(yscrollcommand=s.set);t.pack(fill="both",expand=True);t.insert("1.0",detail);t.config(state="disabled")
        def done(a):answer[0]=a;ev.set();win.destroy()
        row=ttk.Frame(win,padding=10);row.pack(fill="x")
        ttk.Button(row,text="拒绝",command=lambda:done(False)).pack(side="right",padx=8)
        ttk.Button(row,text="仅批准本次",command=lambda:done(True)).pack(side="right")
        win.protocol("WM_DELETE_WINDOW",lambda:done(False))
    def request_stop(self):
        self.stop.set();self.status.set("停止请求已发出 · 等待当前步骤结束")
    def close(self):
        if self.running:
            self.request_stop()
            messagebox.showinfo("正在停止","请等待当前任务退出，再关闭窗口。")
        else:self.destroy()
if __name__=="__main__": App().mainloop()

