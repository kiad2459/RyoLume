"""Paired offline latency fixture. Run each source tree in a fresh process."""
import base64,hashlib,io,json,sys,tempfile,threading,time,zipfile
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root))
import desktop_shell,attachments
from credential_store import InMemoryCredentialStore
clock=time.perf_counter
model="deepseek-flash"
answer=["第一部分。","第二部分。","结论：完整保留 END_74。"]
events=[]
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        req=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        events.append(dict(at=clock(),model=req["model"],effort=req.get("reasoning_effort"),stream=req.get("stream",False),
            thinking=(req.get("thinking") or {}).get("type"),max_tokens=req.get("max_tokens",req.get("max_completion_tokens")),
            tools=len(req.get("tools",[])),end="END_74" in str(req["messages"])))
        base=dict(id="mock",model=model,created=1)
        if req.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.end_headers()
            for i,part in enumerate(answer):
                time.sleep(.08)
                obj=dict(base,object="chat.completion.chunk",choices=[dict(index=0,delta=dict(content=part),finish_reason="stop" if i==2 else None)])
                self.wfile.write(("data: "+json.dumps(obj)+"\n\n").encode())
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            time.sleep(.24)
            obj=dict(base,object="chat.completion",choices=[dict(index=0,message=dict(role="assistant",content="".join(answer)),finish_reason="stop")])
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(json.dumps(obj).encode())
server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
buf=io.BytesIO()
with zipfile.ZipFile(buf,"w") as z:
    xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
    xml+=''.join('<w:p><w:r><w:t>样本段落 %s：保留评估约束和结论。</w:t></w:r></w:p>'%n for n in range(230))
    xml+='<w:p><w:r><w:t>END_74</w:t></w:r></w:p></w:body></w:document>'
    z.writestr(zipfile.ZipInfo("word/document.xml"),xml.encode())
raw=buf.getvalue()
rows=[]
def now():return round((clock()-start)*1000,2)
def wrap(mod,name):
    original=getattr(mod,name)
    def run(*a,**kw):
        before=clock()
        value=original(*a,**kw)
        row["context_ms"]+=round((clock()-before)*1000,3)
        return value
    setattr(mod,name,run)
wrap(attachments,"selected_prompt" if hasattr(attachments,"selected_prompt") else "attachment_prompt")
wrap(desktop_shell.Context,"render")
with tempfile.TemporaryDirectory() as tmp:
    ws=Path(tmp).resolve()
    b=desktop_shell.Bridge(ws/"data",credential_backend=InMemoryCredentialStore())
    b.save_provider(dict(id="fixture",kind="deepseek",name="Fixture",models=[model],selected_model=model,credential_mode="none",
        base_url=f"http://127.0.0.1:{server.server_port}/v1",reasoning_effort="high",
        model_metadata={model:dict(supported_parameters=["reasoning_effort","stream"],effort=dict(supported_levels=["low","high"],default_level="high"))}))
    # Inject the same capability declaration into the temporary fixture on both trees.
    b._config["providers"][0].update(models=[model],model_metadata={model:dict(supported_parameters=["reasoning_effort","stream"],effort=dict(supported_levels=["low","high"],default_level="high"))})
    for i in range(6):
        cid="fixture"+str(i)
        row=dict(sample=i+1,context_ms=0,token_usage=None,ttft_ms=None)
        start=clock()
        a=b.add_attachment(cid,"sample.docx",base64.b64encode(raw).decode())
        row["parse_ms"]=now()
        row["cache_hit"]=a.get("cache_hit",False)
        events.clear()
        r=b.start_task("分析这份文档",dict(provider_id="fixture",mode="严格确认",workspace=str(ws),attachment_ids=[a["attachment"]["id"]]),cid)
        assert r.get("ok"),r
        done=False
        while not done:
            if now()>30000:raise TimeoutError
            for event in b.poll():
                if event["kind"]=="delta" and event["value"] and row["ttft_ms"] is None:row["ttft_ms"]=now()
                if event["kind"]=="metrics":
                    m=event["value"]
                    row.update(api_ms=m["api_duration_ms"],provider_first_text_ms=m.get("first_text_ms"),
                               context_build_ms=m.get("local",{}).get("context_ms"),state=m["state"])
                    assert not m["usage_known"] and m["api_calls"]==1
                if event["kind"]=="reply":
                    row["total_ms"]=now()
                    row["first_visible_ms"]=row["ttft_ms"] or row["total_ms"]
                    assert event["value"]=="".join(answer),event["value"][:200]
                if event["kind"]=="done":done=True
            time.sleep(.002)
        assert row.get("state")=="complete" and row.get("total_ms")
        row["context_ms"]=round(row["context_ms"],3)
        row["calls"]=len(events)
        assert len(events)==1 and events[0]["end"] and events[0]["effort"]=="high" and events[0]["tools"]==0,events
        row.update(events[0])
        row["request_arrival_ms"]=round((row.pop("at")-start)*1000,2)
        rows.append(row)
server.shutdown()
Path(sys.argv[2]).write_text(json.dumps(dict(fixture_sha256=hashlib.sha256(raw).hexdigest(),real_api="NOT_RUN",samples=rows),indent=2),encoding="utf8")
print(rows[0])

