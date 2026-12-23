"""Task-scoped exact request tracking; no prompt or response persistence.

A second completed request with the same endpoint and semantic body and no
new message/tool evidence is a loop, not a retry. Never replay tool outputs.
"""
import hashlib,json
class DuplicateModelRequest(RuntimeError):pass
class ModelRequestDedup:
    def __init__(self):
        self.completed=set();self.pending=None;self.blocked=0
    @staticmethod
    def key(request):
        if request is None or request.method!="POST" or not request.url.path.endswith(("/chat/completions","/responses")):return None
        try:
            body=request.read()
            if len(body)<=2_000_000:body=json.dumps(json.loads(body),sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf8")
            # No account credentials in the digest. This object is never shared across tasks.
            return hashlib.sha256(str(request.url).encode("utf8")+b"\x00"+body).digest()
        except (ValueError,TypeError,UnicodeError):return None
    def before(self,request):
        key=self.key(request)
        if key is not None and key in self.completed:
            self.blocked+=1;raise DuplicateModelRequest("Identical completed model request without new evidence")
        self.pending=key
    def after(self,response):
        key,self.pending=self.pending,None
        if key is None or response.status_code!=200:return
        try:
            response.read();data=response.json()
            if data.get("error"):return
            choices=data.get("choices")
            if not isinstance(choices,list) or not choices:return
            valid=True
            for item in choices:
                msg=item.get("message") or {}
                reason=item.get("finish_reason")
                # Incomplete streams, empty messages and truncation are not considered completions.
                if reason not in ("stop","end_turn","completed","tool_calls","function_call","stop_sequence") or not (msg.get("content") or msg.get("tool_calls") or msg.get("function_call")):
                    valid=False;break
            if valid:self.completed.add(key)
        except (ValueError,TypeError,AttributeError):return
    def failed(self):self.pending=None
