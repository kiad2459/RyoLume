"""Finite, cancelable HTTP 429 retries at the model transport boundary.

Only a 429 HTTP response (which carries no tool calls) is replayed. Timeouts,
disconnects, and tool executions are never replayed by this layer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import time
import httpx

class AgentCancelled(RuntimeError):
    pass

def retry_delay(headers,attempt,base_delay=1.0,max_wait=60.0,now=None):
    """Return (seconds|None, source). None means the server asked beyond our cap."""
    source="exponential-backoff";delay=None
    raw=headers.get("retry-after") if headers is not None else None
    if raw is not None:
        raw=str(raw).strip()
        try:
            delay=max(0.0,float(raw));source="Retry-After"
        except ValueError:
            try:
                at=parsedate_to_datetime(raw)
                if at.tzinfo is None:at=at.replace(tzinfo=timezone.utc)
                current=now if now is not None else datetime.now(timezone.utc)
                if isinstance(current,(int,float)):current=datetime.fromtimestamp(current,timezone.utc)
                delay=max(0.0,(at-current).total_seconds());source="Retry-After-date"
            except (TypeError,ValueError,OverflowError):delay=None
    if delay is None:
        delay=float(base_delay)*(2**attempt)
    if delay>float(max_wait):return None,source+":exceeds-cap"
    return delay,source

def wait_cancelable(delay,stopped,poll=0.05):
    if stopped():raise AgentCancelled("任务已停止")
    end=time.monotonic()+max(0.0,float(delay))
    while True:
        if stopped():raise AgentCancelled("任务已停止")
        left=end-time.monotonic()
        if left<=0:return
        time.sleep(min(poll,left))

class RetryTransport(httpx.BaseTransport):
    def __init__(self,inner=None,max_retries=2,base_delay=1.0,max_wait=60.0,stopped=lambda:False,on_retry=None,before_attempt=None,after_response=None,after_error=None):
        self.inner=inner or httpx.HTTPTransport();self.max_retries=max(0,int(max_retries))
        self.base_delay=max(0.0,float(base_delay));self.max_wait=max(0.0,float(max_wait))
        self.stopped=stopped;self.on_retry=on_retry;self.retry_count=0
        self.before_attempt=before_attempt;self.after_response=after_response;self.after_error=after_error

    def handle_request(self,request):
        for attempt in range(self.max_retries+1):
            if self.stopped():raise AgentCancelled("任务已停止")
            if self.before_attempt:self.before_attempt(request)
            try:response=self.inner.handle_request(request)
            except Exception as exc:
                if self.after_error:self.after_error(exc)
                raise
            if self.after_response:self.after_response(response)
            if response.status_code!=429 or attempt>=self.max_retries:return response
            delay,source=retry_delay(response.headers,attempt,self.base_delay,self.max_wait)
            response.read();response.close()
            if delay is None:
                if self.on_retry:self.on_retry({"attempt":attempt+1,"delay":None,"source":source,"will_retry":False})
                # Re-requesting just to restore the original body would be wasteful;
                # surface a synthesized 429 response with the original headers.
                return httpx.Response(429,headers=response.headers,request=request,content=response.content)
            if self.on_retry:self.on_retry({"attempt":attempt+1,"delay":delay,"source":source,"will_retry":True})
            wait_cancelable(delay,self.stopped);self.retry_count+=1
        return response

    def close(self):
        self.inner.close()

def make_client(local,timeout,max_retries,base_delay,stopped,on_retry=None,trust_env=None,before_attempt=None,after_response=None,after_error=None):
    inner=httpx.HTTPTransport(trust_env=(not local if trust_env is None else trust_env),retries=0)
    transport=RetryTransport(inner=inner,max_retries=max_retries,base_delay=base_delay,stopped=stopped,on_retry=on_retry,
                             before_attempt=before_attempt,after_response=after_response,after_error=after_error)
    return httpx.Client(transport=transport,follow_redirects=False,timeout=timeout)
