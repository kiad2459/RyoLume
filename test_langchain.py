import unittest,tempfile,sys,threading
from pathlib import Path
from unittest.mock import Mock
from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from core import Tools,Endpoint
from agent_engine import execute_graph,agent_run
from model_provider import make_model
import httpx

class ScriptedModel(FakeMessagesListChatModel):
    def bind_tools(self,tools,**kwargs):
        return self

def call(name,**args):
    return AIMessage(content="",tool_calls=[{"name":name,"args":args,"id":"call_"+name+"_"+str(len(str(args)))}])

class LangChainTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.log=[]
        self.approvals=[]
        self.tools=Tools(self.root,lambda title,detail:self.approvals.append((title,detail)) or True,self.log.append)
    def test_real_graph_repair(self):
        python="& '"+sys.executable+"' .\\calc.py"
        model=ScriptedModel(responses=[
            call("write_file",path="calc.py",content="assert 2+2 == 5"),
            call("run_command",command=python),
            call("write_file",path="calc.py",content="assert 2+2 == 4; print('PASS')"),
            call("run_command",command=python),
            AIMessage(content="Test completed")])
        result=execute_graph("repair test",model,self.tools,self.log.append,lambda:False)
        self.assertEqual(result,"Test completed")
        self.assertIn("EXIT 1","\n".join(self.log))
        self.assertIn("EXIT 0","\n".join(self.log))
        self.assertIn("PASS","\n".join(self.log))
        self.assertEqual(len(self.approvals),4)
    def test_reject(self):
        self.tools.approve=lambda *a:False
        model=ScriptedModel(responses=[call("write_file",path="bad.py",content="x"),AIMessage(content="declined")])
        self.assertEqual(execute_graph("write",model,self.tools,self.log.append,lambda:False),"declined")
        self.assertFalse((self.root/"bad.py").exists())
    def test_provider_adapters(self):
        with httpx.Client(follow_redirects=False) as client:
            a=make_model(Endpoint("http://127.0.0.1:11434/v1","test-model"),client)
            b=make_model(Endpoint("https://api.deepseek.com","deepseek-flash","test-only",True),client)
            self.assertEqual(a.model_name,"test-model")
            self.assertEqual(b.model_name,"deepseek-flash")
    def test_local_http_tool_call(self):
        from http.server import BaseHTTPRequestHandler,HTTPServer
        import json
        requests=[]
        class Server(BaseHTTPRequestHandler):
            def do_POST(self):
                payload=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(payload)
                if len(requests)==1:
                    message={"role":"assistant","content":None,"tool_calls":[{"id":"test_read","type":"function","function":{"name":"list_files","arguments":"{\"path\":\".\"}"}}]}
                    finish="tool_calls"
                else:
                    message={"role":"assistant","content":"Read completed"}
                    finish="stop"
                body=json.dumps({"id":"chatcmpl-test","object":"chat.completion","created":1,"model":"fake","choices":[{"index":0,"message":message,"finish_reason":finish}],"usage":{"prompt_tokens":10,"completion_tokens":10,"total_tokens":20}}).encode()
                self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
            def log_message(self,*a):pass
        server=HTTPServer(("127.0.0.1",0),Server)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            (self.root/"hello.py").write_text("print(1)",encoding="utf-8")
            endpoint=Endpoint("http://127.0.0.1:"+str(server.server_port)+"/v1","fake")
            self.assertEqual(agent_run("list project",endpoint,self.tools,self.log.append),"Read completed")
            self.assertEqual(len(requests),2)
            self.assertTrue(any(m["role"]=="tool" and "hello.py" in m["content"] for m in requests[1]["messages"]))
        finally:server.shutdown();server.server_close()
if __name__=="__main__":unittest.main(verbosity=2)

