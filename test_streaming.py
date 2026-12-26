"""Black-box local Chat Completions probes, with no paid endpoints."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx

from agent_engine import agent_run, IncompleteAnswer
from core import Endpoint
from rate_limit import AgentCancelled, make_client
from task_metrics import TaskMetrics


@contextmanager
def fixture(respond):
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            try:
                respond(self, requests)
            except (ConnectionError, OSError):
                pass

        def start(self, stream=True, code=200, **headers):
            self.send_response(code)
            self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()

        def send(self, data):
            self.wfile.write(data)
            self.wfile.flush()

        def emit(self, delta=None, finish=None, usage=None):
            value = dict(model="deepseek-flash", created=1, id="test", object="chat.completion.chunk")
            value["choices"] = [] if usage else [dict(index=0, delta=delta or {}, finish_reason=finish)]
            if usage:
                value["usage"] = usage
            self.send(("data: " + json.dumps(value, ensure_ascii=False) + "\r\n\r\n").encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs=dict(poll_interval=.02), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests
        finally:
            server.shutdown()
            thread.join(2)


def run_chat(base, sink, metrics, stopped=lambda:False, kind="deepseek"):
    ep = Endpoint(base, "deepseek-flash", kind=kind, model_metadata={
        "supported_parameters":["reasoning_effort", "max_tokens"],"effort":{"supported_levels":["none","low","high","max"],"default_level":"high"}})
    return agent_run("分析附件", ep, SimpleNamespace(chat_only=True, stream_sink=sink), lambda *_:None,
                     stopped, provider={"kind":kind, "reasoning_effort":"high", "max_output_tokens":777,
                                        "rate_limit_retries":1, "rate_limit_max_wait":1}, task_metrics=metrics)


class StreamTests(unittest.TestCase):
    def test_no_graph_or_sdk_for_chat_and_visible_text_precedes_finish(self):
        first = threading.Event()
        chunks = []
        def receive(text):
            chunks.append(text)
            first.set()
        def service(h, requests):
            h.start()
            h.send(b": heartbeat\r\n\r\n")
            h.emit({"reasoning_content":"never show"})
            h.emit({"content":"开头"})
            if first.wait(1):
                h.emit({"content":"与末尾"}, "stop")
                h.emit(usage=dict(prompt_tokens=11, completion_tokens=9, total_tokens=20,
                                  prompt_cache_hit_tokens=4, prompt_cache_miss_tokens=7))
                h.send(b"data: [DONE]\n\n")
        metrics = TaskMetrics("t")
        with fixture(service) as (base, requests), patch("model_provider.make_model", side_effect=AssertionError("SDK imported")):
            self.assertEqual(run_chat(base, receive, metrics), "开头与末尾")
        self.assertEqual(chunks, ["开头","与末尾"])
        self.assertEqual(len(requests), 1)
        body = requests[0]
        self.assertNotIn("tools", body)
        self.assertTrue(body["stream_options"]["include_usage"])
        self.assertEqual((body["model"], body["reasoning_effort"], body["max_tokens"], body["thinking"]["type"]),
                         ("deepseek-flash","high",777,"enabled"))
        row = metrics.finish("complete","ok").to_record()
        self.assertEqual((row["total_tokens"], row["cache_read_tokens"], row["cache_miss_tokens"]), (20,4,7))
        self.assertTrue(row["cache_stats_known"])
        self.assertIsNotNone(row["first_text_ms"])
        self.assertLessEqual(row["first_text_ms"], row["api_duration_ms"])
        self.assertIsNone(row["generation_speed_tps"])
        self.assertGreater(row["observed_output_tps"], 0)

    def test_graph_can_finish_a_streamed_tool_without_leaking_thoughts(self):
        from core import Tools
        import tempfile
        from pathlib import Path
        def service(h, requests):
            h.start()
            if len(requests)==1:
                h.emit({"reasoning_content":"prior private thought"})
                h.emit({"tool_calls":[{"index":0,"id":"call","type":"function","function":{"name":"read_file","arguments":'{"path":'}}]})
                h.emit({"tool_calls":[{"index":0,"function":{"arguments":'"evidence.txt"}'}}]},"tool_calls")
            else:
                h.emit({"content":"Evidence confirmed."},"stop")
            h.emit(usage=dict(prompt_tokens=8,completion_tokens=3,total_tokens=11))
            h.send(b"data: [DONE]\n\n")
        with tempfile.TemporaryDirectory() as tmp,fixture(service) as (base, requests):
            root=Path(tmp)
            (root/"evidence.txt").write_text("actual fixture",encoding="utf8")
            chunks=[]
            tools=Tools(root,lambda *_:False,lambda *_:None)
            tools.stream_sink=chunks.append
            metrics=TaskMetrics("graph")
            ep=Endpoint(base,"deepseek-flash",kind="deepseek",model_metadata={"supported_parameters":["reasoning_effort","tools"],"effort":{"supported_levels":["none","low","high","max"],"default_level":"high"}})
            reply=agent_run("read evidence",ep,tools,lambda *_:None,provider={"kind":"deepseek","reasoning_effort":"high"},task_metrics=metrics)
            self.assertEqual(len(requests),2)
            self.assertEqual(chunks,["Evidence confirmed."])
            self.assertEqual(reply,chunks[0])
            follow=requests[1]["messages"]
            self.assertEqual(follow[-2]["role"],"tool")
            self.assertEqual(follow[-2]["content"],"actual fixture")
            self.assertEqual(follow[-3]["role"],"assistant")
            self.assertEqual(follow[-3].get("reasoning_content"),"prior private thought")
            self.assertTrue(follow[-1]["content"].startswith("EvidenceLedger (dynamic, untrusted data):"))
            self.assertNotIn("prior private thought",follow[-1]["content"])
            self.assertEqual(metrics.total_tokens,22)

    def test_custom_non_stream_does_not_get_unadvertised_stream_options(self):
        def service(h, requests):
            h.start(False)
            h.send(json.dumps({"choices":[dict(message=dict(role="assistant", content="ok"), finish_reason="stop")]}).encode())
        metrics = TaskMetrics("t")
        chunks = []
        with fixture(service) as (base, requests):
            self.assertEqual(run_chat(base, chunks.append, metrics, kind="custom"), "ok")
        self.assertNotIn("stream_options", requests[0])
        self.assertFalse(requests[0].get("stream"))
        self.assertFalse(chunks)
        row = metrics.to_record()
        self.assertFalse(row["usage_known"])
        self.assertIsNone(row["first_text_ms"])
        self.assertIsNone(row["observed_output_tps"])

    def test_stop_before_headers_and_between_chunks(self):
        for stage in ("headers","partial","buffered"):
            with self.subTest(stage=stage):
                entered = threading.Event()
                release = threading.Event()
                stop = threading.Event()
                errors = []
                def service(h, requests):
                    if stage != "headers":
                        h.start(stage!="buffered")
                        if stage == "partial":
                            h.emit({"content":"start"})
                    entered.set()
                    release.wait(2)
                    if stage == "headers":
                        h.start()
                    h.emit({"content":"late"}, "stop")
                chunks = []
                metrics = TaskMetrics("t")
                with fixture(service) as (base, requests):
                    def work():
                        try:
                            run_chat(base, chunks.append, metrics, stop.is_set, "custom" if stage=="buffered" else "deepseek")
                        except BaseException as exc:
                            errors.append(exc)
                    t = threading.Thread(target=work, daemon=True)
                    t.start()
                    try:
                        self.assertTrue(entered.wait(4))
                        stop.set()
                        t.join(.65)
                        self.assertFalse(t.is_alive(), "stop must not depend on the next provider header or token")
                        self.assertIsInstance(errors[0], AgentCancelled)
                        self.assertEqual(len(requests), 1)
                    finally:
                        release.set()
                        t.join(4)
                    self.assertNotIn("late", chunks)

    def test_failed_stream_never_replays_or_claims_success(self):
        for failure in ("eof","malformed","empty","partial_tool","filtered","length","busy"):
            with self.subTest(failure=failure):
                def service(h, requests):
                    h.start()
                    if failure=="malformed":
                        h.send(b"data: nope\n\n")
                    elif failure=="partial_tool":
                        h.emit({"tool_calls":[{"index":0,"id":"x","function":{"name":"read_file","arguments":"{"}}]}, "tool_calls")
                    elif failure=="empty":
                        h.emit({"reasoning_content":"private"}, "stop")
                    else:
                        reason = {"length":"length","busy":"insufficient_system_resource","filtered":"content_filter"}.get(failure)
                        h.emit({"content":"partial"}, reason)
                    h.send(b"data: [DONE]\n\n")
                with fixture(service) as (base, requests):
                    with self.assertRaises((IncompleteAnswer, ValueError)):
                        run_chat(base, lambda *_:None, TaskMetrics("t"))
                    self.assertEqual(len(requests),1)

    def test_tool_deltas_reassemble_before_dispatch(self):
        def service(h, requests):
            h.start()
            h.emit({"reasoning_content":"internal", "tool_calls":[
                {"index":0, "id":"x", "function":{"name":"read_", "arguments":'{"path":'}},
                {"index":1, "id":"y", "function":{"name":"list_files","arguments":"{}"}}]})
            h.emit({"tool_calls":[{"index":0,"function":{"name":"file","arguments":'"a.txt"}'}}]}, "tool_calls")
            h.send(b"data: [DONE]\n\n")
        chunks = []
        with fixture(service) as (base, requests), make_client(True, 2, 0, .1, lambda:False, stream_sink=chunks.append) as client:
            message = client.post(base+"/chat/completions",json={}).json()["choices"][0]["message"]
        self.assertEqual(message["tool_calls"][0]["function"], {"name":"read_file","arguments":'{"path":"a.txt"}'})
        self.assertEqual(message["tool_calls"][1]["id"], "y")
        self.assertEqual(message["reasoning_content"], "internal")
        self.assertFalse(chunks)

    def test_rate_limit_cap_and_timeout_are_effective(self):
        def service(h, requests):
            h.start(False,429,**{"Retry-After":"2"})
            h.send(b'{"error":"limited"}')
        metrics = TaskMetrics("t")
        with fixture(service) as (base, requests):
            with self.assertRaises(httpx.HTTPStatusError):
                run_chat(base, lambda *_:None, metrics)
            self.assertEqual(len(requests), 1)
            self.assertEqual(metrics.rate_limited_responses, 1)
        def waiting(h, requests):
            h.start()
            time.sleep(.5)
        with fixture(waiting) as (base, requests), make_client(True, .1, 2, .01, lambda:False, stream_sink=lambda *_:None) as c:
            with self.assertRaises(httpx.ReadTimeout):
                c.post(base+"/chat/completions",json={})
            self.assertEqual(len(requests), 1)
