"""Finite, cancelable HTTP 429 retries at the model transport boundary.

Only a 429 HTTP response (which carries no tool calls) is replayed. Timeouts,
disconnects, and tool executions are never replayed by this layer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import time
import math
import asyncio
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
            seconds=float(raw)
            if not math.isfinite(seconds) or seconds<0:raise ValueError("Invalid delay")
            delay=seconds;source="Retry-After"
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

class ModelTransport(httpx.BaseTransport):
    """One reusable pool per serial model run, with cancellation during any I/O.

    The synchronous LangGraph and chat callers keep their normal interface.
    Cancelling closes the in-flight async exchange, including a suspended read.
    No abandoned thread can deliver a late fragment or initiate another call.
    """
    def __init__(self,trust_env,stopped,stream_sink):
        self.pool=httpx.AsyncHTTPTransport(trust_env=trust_env,retries=0)
        self.runner=asyncio.Runner()
        self.stopped=stopped
        self.emit=stream_sink

    async def _exchange(self,request):
        from chat_stream import collect
        response=await self.pool.handle_async_request(request)
        try:
            return await collect(response,request,self.emit,self.stopped)
        finally:
            await response.aclose()

    async def _wait(self,request):
        task=asyncio.create_task(self._exchange(request))
        try:
            while not task.done():
                if self.stopped():
                    raise AgentCancelled("任务已停止")
                await asyncio.wait([task],timeout=.04)
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)

    def handle_request(self,request):
        request.read()
        return self.runner.run(self._wait(request))

    def close(self):
        try:
            self.runner.run(self.pool.aclose())
        finally:
            self.runner.close()


class RetryTransport(httpx.BaseTransport):
    def __init__(self,inner=None,max_retries=2,base_delay=1.0,max_wait=60.0,stopped=lambda:False,on_retry=None,before_attempt=None,after_response=None,after_error=None,stream_sink=None):
        self.stream_sink=stream_sink
        self.inner=inner or httpx.HTTPTransport();self.max_retries=max(0,int(max_retries))
        self.base_delay=max(0.0,float(base_delay));self.max_wait=max(0.0,float(max_wait))
        self.stopped=stopped;self.on_retry=on_retry;self.retry_count=0
        self.before_attempt=before_attempt;self.after_response=after_response;self.after_error=after_error

    def handle_request(self,request):
        if self.stream_sink:
            from chat_stream import prepare
            request=prepare(request,getattr(self,'stream_usage',True))
        for attempt in range(self.max_retries+1):
            if self.stopped():raise AgentCancelled("任务已停止")
            if self.before_attempt:self.before_attempt(request)
            try:
                wire=request
                limit=request.extensions.pop("budget_limit",None)
                if limit:
                    # Keep the original request intact across a bounded retry.
                    import json
                    payload=json.loads(request.content)
                    payload[limit[0]]=limit[1]
                    headers=request.headers.copy()
                    headers.pop("content-length",None)
                    wire=httpx.Request(request.method,request.url,headers=headers,json=payload,extensions=request.extensions)
                response=self.inner.handle_request(wire)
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

def make_client(local,timeout,max_retries,base_delay,stopped,on_retry=None,trust_env=None,before_attempt=None,after_response=None,after_error=None,stream_sink=None,max_wait=60,stream_usage=True):
    inner=ModelTransport(not local if trust_env is None else trust_env,stopped,stream_sink)
    transport=RetryTransport(inner=inner,max_retries=max_retries,max_wait=max_wait,base_delay=base_delay,stopped=stopped,on_retry=on_retry,
                             before_attempt=before_attempt,after_response=after_response,after_error=after_error,stream_sink=stream_sink)
    transport.stream_usage=stream_usage
    return httpx.Client(transport=transport,follow_redirects=False,timeout=timeout)
