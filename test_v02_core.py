import json, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import Mock
import httpx
from langchain_core.messages import AIMessage, HumanMessage
from agent_engine import agent_run, extract_usage
from core import Endpoint, Tools
from model_capabilities import capabilities_for, effective_controls
from model_provider import make_model
from permission_policy import PLAN, PermissionPolicy
from rate_limit import AgentCancelled, RetryTransport, wait_cancelable

class _Server:
    def __init__(self,handlers):
        outer=self;self.requests=[];self.handlers=handlers
        class H(BaseHTTPRequestHandler):
            def do_GET(self):outer._handle(self,"GET")
            def do_POST(self):outer._handle(self,"POST")
            def log_message(self,*a):pass
        self.srv=HTTPServer(("127.0.0.1",0),H);self.url="http://127.0.0.1:"+str(self.srv.server_port)
        self.thread=threading.Thread(target=self.srv.serve_forever,daemon=True);self.thread.start()
    def _handle(self,handler,method):
        n=int(handler.headers.get("Content-Length","0"));body=handler.rfile.read(n) if n else b""
        self.requests.append((method,handler.path,body))
        status,headers,data=self.handlers(method,handler.path,body)
        handler.send_response(status)
        for k,v in headers.items():handler.send_header(k,v)
        handler.send_header("Content-Length",str(len(data)));handler.end_headers();handler.wfile.write(data)
    def close(self):self.srv.shutdown();self.srv.server_close()

def json_resp(payload,status=200,headers=None):
    return status,{"Content-Type":"application/json",**(headers or {})},json.dumps(payload).encode()

class PlanAndCapabilitiesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
    def test_read_only_planning_blocks_before_approval(self):
        approvals=[];logs=[]
        t=Tools(self.root,lambda *a:approvals.append(a) or True,logs.append,permission=PermissionPolicy(PLAN))
        (self.root/"note.txt").write_text("hello")
        self.assertEqual(t.act({"action":"read_file","path":"note.txt"}),"hello")
        self.assertIn("只读规划",t.act({"action":"write_file","path":"new.txt","content":"x"}))
        self.assertIn("只读规划",t.act({"action":"run_command","command":"Write-Output SHOULD_NOT_RUN"}))
        self.assertFalse((self.root/"new.txt").exists());self.assertEqual(approvals,[])
    def test_capability_gate_never_fakes_reasoning_or_output(self):
        base=capabilities_for("openai_compatible","gpt-5-mini",{},"https://api.openai.com/v1")
        self.assertTrue(base["reasoning"]["adjustable"]);self.assertTrue(base["max_output"]["supported"])
        custom=capabilities_for("custom","my-model",{"supported_parameters":["tools"]},"https://backend.example/v1")
        self.assertFalse(custom["reasoning"]["adjustable"]);self.assertFalse(custom["max_output"]["supported"])
        declared=capabilities_for("openai_compatible","my-reasoner",{"supported_parameters":["reasoning_effort","max_tokens","tools"]},"https://backend.example/v1")
        self.assertFalse(declared["reasoning"]["adjustable"]);self.assertTrue(declared["max_output"]["supported"])
        known=capabilities_for("custom","my-reasoner",{"effort":{"supported_levels":["low","high"],"default_level":"high"}},"https://backend.example/v1")
        self.assertEqual(known["reasoning"]["values"],["low","high"])
        controls=effective_controls({"reasoning_effort":"high","max_output_tokens":2048,"request_timeout":45},custom)
        self.assertNotIn("reasoning_effort",controls);self.assertNotIn("max_output_tokens",controls)
        self.assertEqual(controls["request_timeout"],45)
    def test_make_model_applies_only_supported_controls(self):
        with httpx.Client() as client:
            endpoint=Endpoint("https://api.openai.com/v1","gpt-5-mini","test",True,kind="openai_compatible")
            provider={"kind":"openai_compatible","request_timeout":45,"reasoning_effort":"high","max_output_tokens":2048,"model_metadata":{}}
            m=make_model(endpoint,client,provider)
            self.assertEqual(m.reasoning_effort,"high");self.assertEqual(m.max_tokens,2048);self.assertEqual(m.request_timeout,45)
            endpoint2=Endpoint("https://backend.example/v1","my-model","test",True,kind="custom")
            provider2={"kind":"custom","request_timeout":45,"reasoning_effort":"high","max_output_tokens":2048,"model_metadata":{}}
            m2=make_model(endpoint2,client,provider2)
            self.assertIsNone(m2.reasoning_effort);self.assertEqual(m2.max_tokens,2048)
    def test_usage_only_from_reported_fields(self):
        m=AIMessage(content="",usage_metadata={"input_tokens":10,"output_tokens":5,"total_tokens":15,"input_token_details":{"cache_read":4}})
        missing=AIMessage(content="unknown")
        u=extract_usage([HumanMessage(content="hi"),m,missing])
        self.assertTrue(u["known"]);self.assertEqual(u["model_requests"],2);self.assertEqual(u["unknown_requests"],1)
        self.assertEqual((u["prompt_tokens"],u["completion_tokens"],u["total_tokens"],u["cache_read_tokens"]),(10,5,15,4))
        self.assertFalse(extract_usage([missing])["known"])

class RetryTests(unittest.TestCase):
    def tearDown(self):
        for s in getattr(self,"_servers",[]):s.close()
    def _server(self,handlers):
        self._servers=getattr(self,"_servers",[])+[_Server(handlers)];return self._servers[-1]
    def test_retry_after_is_honored(self):
        calls=[];events=[]
        def h(method,path,body):
            calls.append(time.monotonic())
            if len(calls)==1:return 429,{"Retry-After":"0.05","Content-Type":"application/json"},b"rate limited"
            return json_resp({"ok":True})
        srv=self._server(h)
        transport=RetryTransport(inner=httpx.HTTPTransport(),max_retries=1,base_delay=1,max_wait=2,on_retry=events.append)
        with httpx.Client(transport=transport) as c:r=c.get(srv.url)
        self.assertEqual(r.status_code,200);self.assertEqual(len(calls),2)
        self.assertGreaterEqual(calls[1]-calls[0],0.04)
        self.assertEqual(events[0]["source"],"Retry-After");self.assertTrue(events[0]["will_retry"])
    def test_exponential_backoff_is_finite(self):
        calls=[];events=[]
        def h(method,path,body):
            calls.append(time.monotonic());return 429,{"Content-Type":"application/json"},b"busy"
        srv=self._server(h)
        t=RetryTransport(inner=httpx.HTTPTransport(),max_retries=2,base_delay=0.02,max_wait=1,on_retry=events.append)
        with httpx.Client(transport=t) as c:r=c.get(srv.url)
        self.assertEqual(r.status_code,429);self.assertEqual(len(calls),3)
        self.assertEqual([round(e["delay"],3) for e in events],[0.02,0.04])
        self.assertGreaterEqual(calls[2]-calls[0],0.055)
    def test_retry_after_over_cap_stops_without_waiting(self):
        calls=[];events=[]
        def h(method,path,body):calls.append(time.monotonic());return 429,{"Retry-After":"600","Content-Type":"application/json"},b"busy"
        srv=self._server(h);start=time.monotonic()
        t=RetryTransport(inner=httpx.HTTPTransport(),max_retries=2,base_delay=0.02,max_wait=0.05,on_retry=events.append)
        with httpx.Client(transport=t) as c:r=c.get(srv.url)
        self.assertEqual(r.status_code,429);self.assertEqual(len(calls),1);self.assertLess(time.monotonic()-start,0.5)
        self.assertFalse(events[0]["will_retry"]);self.assertIn("exceeds-cap",events[0]["source"])
    def test_retry_wait_is_cancelable(self):
        calls=[];stop=threading.Event();caught=[]
        def h(method,path,body):calls.append(time.monotonic());return 429,{"Retry-After":"30","Content-Type":"application/json"},b"busy"
        srv=self._server(h)
        t=RetryTransport(inner=httpx.HTTPTransport(),max_retries=2,base_delay=1,max_wait=60,stopped=stop.is_set)
        def worker():
            try:
                with httpx.Client(transport=t,timeout=5) as c:c.get(srv.url)
            except Exception as exc:caught.append(exc)
        th=threading.Thread(target=worker);start=time.monotonic();th.start();time.sleep(.12);stop.set();th.join(2)
        self.assertFalse(th.is_alive());self.assertLess(time.monotonic()-start,1.5);self.assertEqual(len(calls),1)
        self.assertTrue(caught and isinstance(caught[0],AgentCancelled))
    def test_429_retry_does_not_replay_write_tool(self):
        requests=[]
        def h(method,path,body):
            requests.append(body)
            if len(requests)==1:
                msg={"role":"assistant","content":None,"tool_calls":[{"id":"call_write","type":"function","function":{"name":"write_file","arguments":"{\"path\": \"once.txt\", \"content\": \"ok\"}"}}]}
                payload={"id":"c1","object":"chat.completion","created":1,"model":"fake","choices":[{"index":0,"message":msg,"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}
                return json_resp(payload)
            if len(requests)==2:return 429,{"Retry-After":"0.01","Content-Type":"application/json"},b'{"error":{"message":"rate limit","type":"rate_limit_error"}}'
            payload={"id":"c2","object":"chat.completion","created":2,"model":"fake","choices":[{"index":0,"message":{"role":"assistant","content":"finished once"},"finish_reason":"stop"}],"usage":{"prompt_tokens":20,"completion_tokens":7,"total_tokens":27}}
            return json_resp(payload)
        srv=self._server(h)
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);root=Path(tmp.name).resolve();approvals=[];logs=[];usage={}
        tools=Tools(root,lambda *a:approvals.append(a) or True,logs.append)
        endpoint=Endpoint(srv.url+"/v1","fake-one")
        provider={"kind":"openai_compatible","request_timeout":30,"reasoning_effort":"high","max_output_tokens":2048,"rate_limit_retries":2,"rate_limit_max_wait":1,"rate_limit_base_delay":0.01,"model_metadata":{}}
        result=agent_run("write it",endpoint,tools,logs.append,lambda:False,provider=provider,usage_sink=usage)
        self.assertEqual(result,"finished once");self.assertEqual((root/"once.txt").read_text(),"ok")
        self.assertEqual(len(approvals),1);self.assertEqual(len(requests),3)
        self.assertEqual(json.loads(requests[1]),json.loads(requests[2]))
        self.assertTrue(usage["known"]);self.assertEqual(usage["total_tokens"],42);self.assertEqual(usage["model_requests"],2)
        self.assertEqual((usage["prompt_tokens"],usage["completion_tokens"],usage["cache_read_tokens"]),(30,12,0))
        self.assertTrue(any("429" in x for x in logs))

if __name__=="__main__":unittest.main(verbosity=2)
