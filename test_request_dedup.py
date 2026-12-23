import unittest,httpx
from request_dedup import ModelRequestDedup,DuplicateModelRequest
from rate_limit import RetryTransport
class DedupTests(unittest.TestCase):
    def request(self,value=None):
        return httpx.Request("POST","https://fixture.example/v1/chat/completions",json=value or {"model":"same","messages":[{"role":"user","content":"read evidence"}]})
    def complete(self):
        return httpx.Response(200,json={"choices":[{"message":{"role":"assistant","content":"verified fixture"},"finish_reason":"stop"}]})
    def test_same_successful_request_not_sent_twice(self):
        guard=ModelRequestDedup();calls=[]
        def mock(req):calls.append(req);return self.complete()
        transport=RetryTransport(inner=httpx.MockTransport(mock),before_attempt=guard.before,after_response=guard.after,max_retries=0)
        transport.handle_request(self.request())
        with self.assertRaises(DuplicateModelRequest):transport.handle_request(self.request())
        self.assertEqual(len(calls),1);self.assertEqual(guard.blocked,1)
        transport.handle_request(self.request({"model":"same","messages":[{"role":"user","content":"new evidence"}]}))
        self.assertEqual(len(calls),2)
    def test_429_and_incomplete_can_retry_not_cached(self):
        guard=ModelRequestDedup()
        guard.before(self.request());guard.after(httpx.Response(429,json={"error":"limited"}))
        guard.before(self.request());guard.after(httpx.Response(200,json={"choices":[{"message":{"content":"partial"},"finish_reason":"length"}]}))
        guard.before(self.request());guard.after(self.complete())
        with self.assertRaises(DuplicateModelRequest):guard.before(self.request())
    def test_scope_separate_and_key_order_normalized(self):
        g=ModelRequestDedup();g.before(self.request({"model":"a","messages":[]}));g.after(self.complete())
        with self.assertRaises(DuplicateModelRequest):g.before(self.request({"messages":[],"model":"a"}))
        ModelRequestDedup().before(self.request({"messages":[],"model":"a"}))
