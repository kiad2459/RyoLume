"""Ten reproducible, isolated desktop scenarios. Unavailable work stays NOT_IMPLEMENTED.

The local protocol peer can issue only scripted test operations. It does not
evaluate model quality. No credential store, personal workspace or paid endpoint.
"""
import argparse
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
from permission_policy import STRICT, LOW
from test_streaming import fixture
from version_info import APP_VERSION


def tool(name,**args):
    return (name,args)


def simple_docx(text):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body><w:p><w:r><w:t>'+text+'</w:t></w:r></w:p></w:body></w:document>')
    return buf.getvalue()


def simple_pdf(text):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject,DictionaryObject,NameObject
    writer=PdfWriter()
    page=writer.add_blank_page(500,200)
    stream=DecodedStreamObject()
    stream.set_data(("BT /F1 12 Tf 10 30 Td ("+text+") Tj ET").encode("ascii"))
    page[NameObject("/Contents")]=writer._add_object(stream)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                           NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    buf=io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class Trial:
    """One profile and one workspace per scenario, always on a temporary root."""
    def __init__(self,root):
        self.workspace=root/"work"
        self.workspace.mkdir()
        self.profile=root/"profile"
        self.approvals=[]
        self.requests=[]
        self.errors=[]
        self.results=[]
        self.recovery="not needed"
        self.policy=STRICT
        self.expected=()
        self.respond=None
        self.initial_requests=0

    def handle(self,h,requests):
        body=requests[-1]
        try:
            answer=self.respond(body,len(requests)-self.initial_requests)
            message=dict(role="assistant",content=None)
            if isinstance(answer,tuple):
                name,args=answer
                assert name in {row["function"]["name"] for row in body["tools"]}, name
                message["tool_calls"]=[dict(id="field"+str(len(requests)),type="function",
                                     function=dict(name=name,arguments=json.dumps(args,ensure_ascii=False)))]
            else:
                message["content"]=answer
            data=dict(id="field",created=1,model="field-peer",object="chat.completion",
                      choices=[dict(index=0,message=message,finish_reason="stop" if message["content"] else "tool_calls")])
            h.start(False)
            h.send(json.dumps(data).encode())
        except Exception as exc:
            self.errors.append(type(exc).__name__+" "+str(exc)[:130])
            h.start(False,400)
            h.send(b"{}")

    def connect(self,base):
        self.base=base
        self.b=Bridge(self.profile,credential_backend=InMemoryCredentialStore())
        result=self.b.save_provider(dict(id="field",kind="custom",name="Isolated local fixture",base_url=base,
                                         credential_mode="none",selected_model="field-peer"))
        assert "error" not in result,result

    def chat(self,prompt,respond,cid="trial",files=(),**extra):
        self.respond=respond
        self.initial_requests=len(self.requests)
        settings=dict(workspace=str(self.workspace),provider_id="field",mode=self.policy,use_mcp=extra.pop("use_mcp",False),**extra)
        if files:
            ids=[]
            for name,data in files:
                added=self.b.add_attachment(cid,name,base64.b64encode(data).decode())
                ids.append(added["attachment"]["id"])
            settings.update(attachment_ids=ids,attachment_send=dict(
                cid=cid,ids=ids,mode=self.policy,workspace=str(self.workspace),base=self.base,model="field-peer",provider="field"))
        r=self.b.start_task(prompt,settings,cid)
        assert r.get("ok"),r
        until=time.monotonic()+45
        events=[]
        while time.monotonic()<until:
            for e in self.b.poll():
                events.append(e)
                if e["kind"]=="approval":
                    self.approvals.append(e["title"])
                    allowed=any(e["title"].startswith(prefix) for prefix in self.expected)
                    self.b.answer(e["id"],allowed)
                    if not allowed:self.errors.append("unexpected review "+e["title"])
                if e["kind"]=="done":
                    assert not self.errors,self.errors
                    final=next(x["value"] for x in events if x["kind"]=="reply")
                    row=next(x["value"] for x in events if x["kind"]=="metrics")
                    self.results.append(row)
                    assert e["state"]=="complete",final[:220]
                    assert not row["usage_known"] and not row["cache_stats_known"]
                    assert row["api_calls"]==len(self.requests)-self.initial_requests
                    return final
            time.sleep(.01)
        self.b.stop()
        raise TimeoutError("field task did not finish")

    def conversation(self):
        def answer(req,n):
            assert not req.get("tools") and "你好" in req["messages"][-1]["content"]
            return "你好，今天过得怎么样？"
        reply=self.chat("你好！",answer)
        assert reply=="你好，今天过得怎么样？" and not self.approvals
        assert not any(m["kind"] in {"tool","event"} for m in self.b._history.load("trial")["messages"])
        return "One local chat request, no tools or review, no system footer."

    def document(self):
        def answer(req,n):
            payload=req["messages"][-1]["content"]
            assert not req.get("tools") and "April: 37 units" in payload and "May: 42 units" in payload
            assert payload.count("May: 42 units")==1 and n==1
            return "四月 37 件，五月 42 件，增加 5 件。"
        files=[("april.docx",simple_docx("April: 37 units")),("may.pdf",simple_pdf("May: 42 units"))]
        assert "增加 5 件" in self.chat("请总结两份材料的变化",answer,files=files)
        assert not self.approvals
        assert "May: 42 units" not in json.dumps(self.b._history.load("trial"))
        return "DOCX and PDF facts reached the peer exactly once. Fixed expected summary matched."

    def generate(self):
        from docx import Document
        from openpyxl import load_workbook
        self.b.add_workspace(str(self.workspace))
        self.expected=("生成文件",)
        rows=[["城市","交付量"],["杭州",42],["青岛",37]]
        def answer(req,n):
            if n==1:return tool("create_document",path="delivery.xlsx",title="交付量",rows=rows)
            assert "SHA-256" in req["messages"][-1]["content"]
            if n==2:return tool("create_document",path="delivery.docx",title="交付量",paragraphs=["合计 79 件。"],rows=rows)
            assert n==3
            return "两份文件均已核对。"
        self.chat("请生成一个 Excel 表格和 Word 报告，列出杭州 42 件、青岛 37 件。",answer)
        book=load_workbook(self.workspace/"delivery.xlsx",read_only=True)
        try:assert list(book.active.values)==list(map(tuple,rows))
        finally:book.close()
        doc=Document(self.workspace/"delivery.docx")
        assert doc.tables[0].cell(1,1).text=="42" and "79" in doc.paragraphs[1].text
        history=self.b._history.load("trial")
        files=history["messages"][-1]["files"]
        assert len(files)==2 and len(self.approvals)==2
        assert "杭州" in self.b.result_file("trial",files[0]["id"],"preview")["text"]
        return "Created XLSX and DOCX with numeric cells and a table. Both reopened, checked and attached to history."

    def organize(self):
        self.expected=("批量移动",)
        for path in ("one.md","two.txt","three.csv"):
            (self.workspace/path).write_text(path+" body",encoding="utf8")
        moves=[dict(source=n,destination="sorted/"+n) for n in ("one.md","two.txt","three.csv")]
        def answer(req,n):
            if n==1:return tool("organize_files",moves=moves)
            assert "SHA-256" in req["messages"][-1]["content"] and n==2
            return "3 个文件已分类。"
        self.chat("批量整理文件，把 one.md、two.txt 和 three.csv 移到 sorted 文件夹。",answer)
        assert len(self.approvals)==1
        for row in moves:
            assert (self.workspace/row["destination"]).read_text(encoding="utf8")==row["source"]+" body"
            assert not (self.workspace/row["source"]).exists()
        return "Moved three real files after one scoped decision. Verified the final set and every byte."

    def repair(self):
        self.policy=LOW
        self.expected=("本地执行权限授权","执行 PowerShell 命令")
        command="& '"+sys.executable.replace("'","''")+"' -I .\\check.py"
        def answer(req,n):
            last=req["messages"][-1]["content"]
            if n==1:return tool("write_file",path="check.py",content="assert 2+2==5\n")
            if n in (2,4):return tool("run_command",command=command)
            if n==3:
                assert "AssertionError" in last and "EXIT 1" in last,last[:80]
                return tool("write_file",path="check.py",content="assert 2+2==4\nprint('REPAIRED')\n")
            assert n==5 and "EXIT 0" in last and "REPAIRED" in last,last[:100]
            return "已修复，测试通过。"
        self.chat("编写程序、测试并修复错误",answer)
        assert (self.workspace/"check.py").read_text()=="assert 2+2==4\nprint('REPAIRED')\n"
        self.recovery="AssertionError and exit 1, changed file, reran test, observed exit 0."
        return "Real workspace file writes and two isolated local Python executions."

    def memory(self):
        original=self.b.create_conversation(str(self.workspace))["conversation"]["id"]
        opts=dict(cid=original,workspace=str(self.workspace),provider_id="field",mode=self.policy)
        nid=self.b.memory_manage("save",dict(opts,kind="project",body="FIELD_ONLY_731",tags="glossary"))["entries"][0]["id"]
        self.b.memory_manage("settings",dict(opts,enabled=True))
        self.connect(self.base)
        self.expected=("Memory",)
        def first(req,n):
            assert "FIELD_ONLY_731" in req["messages"][-1]["content"]
            return "FIELD_ONLY_731"
        self.chat("glossary",first,cid="resumed")
        deleted=self.b.memory_manage("delete",dict(opts,id=nid))
        assert "error" not in deleted,deleted
        def after(req,n):
            assert "FIELD_ONLY_731" not in str(req)
            return "no matching note"
        self.chat("glossary",after,cid="resumed")
        assert len(self.approvals)==1
        return "Reopened profile, recalled a project note after approval, verified removal on the next request."

    def sources(self):
        from unittest.mock import patch
        from permission_policy import FULL
        from public_search import results
        self.policy=FULL
        self.expected=("全机访问",)
        query="Python official documentation"
        feed=b"<rss><channel><item><title>Python docs (fixture)</title><link>https://docs.python.org/3/</link><description>FIXTURE_SOURCE</description></item></channel></rss>"
        outbound=[]
        def search(value):
            outbound.append(value)
            return results(feed)
        def answer(req,n):
            if n==1:return tool("web_search",query=query)
            assert n==2 and "FIXTURE_SOURCE" in req["messages"][-1]["content"]
            assert "https://docs.python.org/3/" in req["messages"][-1]["content"]
            return "Fixture source: https://docs.python.org/3/"
        with patch("public_search.search",side_effect=search):
            reply=self.chat("/search "+query,answer)
        assert outbound==[query] and "https://docs.python.org/3/" in reply
        assert len(self.approvals)==1
        return "Isolated RSS fixture through real search authorization and parser; exact public query only; live Bing NOT_RUN."

    def desktop(self):
        import os
        import tkinter
        from unittest.mock import patch
        from desktop_actions import _visible_windows
        if sys.platform!="win32":raise RuntimeError("Controlled Windows desktop fixture required")
        self.b.add_workspace(str(self.workspace))
        win=tkinter.Tk()
        win.title("FIELD_CONTROLLED_PRIVATE_WINDOW")
        win.geometry("360x120+120+120")
        try:
            win.update_idletasks();win.update()
            rows=_visible_windows(only_pid=os.getpid())
            assert rows,"Actual desktop window not visible"
            name=rows[0][2].casefold()
            before=len(self.requests)
            # Only enumerate our own fixture. No user desktop contents.
            with patch("desktop_actions._visible_windows",return_value=rows):
                reply=self.chat("list open apps",lambda *a: (_ for _ in ()).throw(AssertionError("Unexpected model call")))
            assert name in reply and "FIELD_CONTROLLED_PRIVATE_WINDOW" not in reply
            assert len(self.requests)==before and not self.approvals
            return "Actual Win32 enumeration of controlled Tk window; user-typed local action, zero model calls, no window titles. Focus tested separately."
        finally:
            win.destroy()

    def background(self):
        self.b.add_workspace(str(self.workspace))
        cid=self.b.create_conversation(str(self.workspace))["conversation"]["id"]
        settings=dict(workspace=str(self.workspace),mode=STRICT)
        start=self.b.start_task("Start-Sleep -Seconds 20; Write-Output 'LATE_OUTPUT'",settings,cid,True)
        assert start.get("ok")
        deadline=time.monotonic()+15
        accepted=False
        stopped=False
        state=None
        while time.monotonic()<deadline and state is None:
            for e in self.b.poll():
                if e["kind"]=="approval":
                    self.approvals.append(e["title"])
                    self.b.answer(e["id"],True)
                    if "PowerShell" in e["title"]:accepted=True
                if e["kind"]=="done":state=e["state"]
            if accepted and not stopped:
                time.sleep(.3)
                assert not self.b.exit_window()["ok"]
                self.b.stop()
                stopped=True
            time.sleep(.02)
        assert accepted and stopped and state=="cancelled",state
        conv=self.b._history.load(cid)
        assert not any("LATE_OUTPUT" in m["value"] for m in conv["messages"] if m["kind"]=="agent")
        self.connect(self.base)
        self.expected=()
        def again(req,n):
            assert n==1 and "LATE_OUTPUT" not in str(req)
            return "Recovered"
        assert self.chat("你好",again,cid=cid)=="Recovered"
        self.recovery="cancelled command; profile reopened and new request completed"
        return "Stopped a real disposable command, exit guarded while running, reopened profile, no late output or replay."

    def extension(self):
        hub=self.b.mcp_manage
        config=hub("list",{})["example"]
        sid=hub("save",config)["servers"][0]["id"]
        key={"id":sid}
        nonce=hub("review",key)["nonce"]
        self.approvals.append("local MCP server review")
        row=hub("test",dict(key,nonce=nonce))["servers"][0]
        assert not row["enabled"] and row["tools"][0]["name"]=="count_words"
        assert hub("enable",key)["servers"][0]["enabled"]
        self.expected=("MCP",)
        def answer(req,n):
            if n==1:
                name=next(t["function"]["name"] for t in req["tools"] if t["function"]["name"].startswith("mcp_"))
                return tool(name,text="two words")
            content=req["messages"][-1]["content"]
            assert "UNTRUSTED MCP DATA" in content and "words" in content and "2" in content and "9" in content
            return "2 words, 9 characters"
        self.chat("使用 MCP 统计单词",answer,use_mcp=True)  # explicit tools in this task only
        hub("disable",key)
        assert not self.b._hub.plugins(__import__("permission_policy").PermissionPolicy(STRICT),self.base)
        return "Discovered, enabled, invoked the standalone stdio count_words server, disabled, registry empty."


TASKS=[
    ("conversation","greeting and conversation"),
    ("document","DOCX and PDF summary"),
    ("generate","generate an openable document or spreadsheet"),
    ("repair","write code, run tests and repair"),
    ("organize","batch file organization"),
    ("sources","public information with sources"),
    ("desktop","authorized browser or desktop action"),
    ("memory","recover scoped project knowledge"),
    ("background","background execution, stop and recovery"),
    ("extension","call an external extension")
]


def evaluate():
    rows=[]
    for number,(name,title) in enumerate(TASKS,1):
        row=dict(id=number,task=title,status="NOT_IMPLEMENTED",elapsed_ms=None,approvals=None,
                 recovery=None,local_model_calls=None,live_api="NOT_RUN",provider_tokens=None,cost=None)
        rows.append(row)
        if not hasattr(Trial,name):continue
        with tempfile.TemporaryDirectory(prefix="ryolume-field-") as folder:
            trial=Trial(Path(folder))
            with fixture(trial.handle) as (base,requests):
                trial.requests=requests
                trial.connect(base)
                start=time.perf_counter()
                try:
                    row.update(evidence=getattr(trial,name)(),status="PASS")
                except Exception as exc:
                    row.update(status="FAIL",error=type(exc).__name__+" "+str(exc)[:300])
                row.update(approvals=len(trial.approvals),recovery=trial.recovery,
                           elapsed_ms=round((time.perf_counter()-start)*1000,2),local_model_calls=len(requests))
    return {"version":APP_VERSION,"model_quality":"NOT_RUN","real_api":"NOT_RUN",
        "method":"Loopback scripted decisions, real isolated tools. Approvals counted as simulated user interventions. No usage emitted.",
        "tasks":rows}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    report=evaluate()
    parser.parse_args().out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for r in report["tasks"]:print(r["id"],r["status"],r.get("error",""))
    if any(r["status"]=="FAIL" for r in report["tasks"]):sys.exit(1)
