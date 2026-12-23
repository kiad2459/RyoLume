"""OpenAI-style Chat Completions SSE -> live text and one final SDK message.

Never dispatch a partial tool call. Reasoning is retained for the adapter only.
"""
import json
import httpx


def prepare(request,include_usage=True):
    if not request.url.path.endswith("/chat/completions") or request.method!="POST":return request
    data=json.loads(request.read())
    data["stream"]=True
    if include_usage:data["stream_options"]={"include_usage":True}
    else:data.pop("stream_options",None)
    headers=httpx.Headers(request.headers)
    headers.pop("content-length",None)
    headers["accept"]="text/event-stream"
    return httpx.Request(request.method,request.url,headers=headers,json=data,extensions=request.extensions.copy())


async def collect(response,request,emit,stopped):
    """Consume inside the cancellation boundary, including headers-only waits."""
    from rate_limit import AgentCancelled
    if response.status_code!=200 or "text/event-stream" not in response.headers.get("content-type","").lower():
        body=bytearray()
        async for part in response.aiter_bytes():
            if len(body)+len(part)>32*1024*1024:
                raise ValueError("模型响应超过本地接收上限。")
            body.extend(part)
        headers={k:v for k,v in response.headers.items() if k.lower() not in
                 ("content-length","transfer-encoding","content-encoding")}
        return httpx.Response(response.status_code,request=request,headers=headers,content=bytes(body))
    content=[]
    reasoning=[]
    refusal=[]
    calls={}
    usage=finish=None
    info={}
    def receive(event):
        nonlocal finish,usage
        if event.strip()=="[DONE]":return True
        try:obj=json.loads(event)
        except ValueError as exc:raise ValueError("无效的流式响应。") from exc
        if not isinstance(obj,dict) or obj.get("error"):raise ValueError("模型服务中断了本次流式回复。")
        for field in ("id","model","created","system_fingerprint"):
            if field in obj:info[field]=obj[field]
        if isinstance(obj.get("usage"),dict):usage=obj["usage"]
        for choice in obj.get("choices") or []:
            if choice.get("index",0)!=0:continue
            part=choice.get("delta") or {}
            if choice.get("finish_reason"):finish=choice["finish_reason"]
            if isinstance(part.get("reasoning_content"),str):reasoning.append(part["reasoning_content"])
            if isinstance(part.get("refusal"),str):refusal.append(part["refusal"])
            piece=part.get("content")
            if isinstance(piece,list):
                piece="".join(x["text"] for x in piece if isinstance(x,dict) and x.get("type") in ("text","output_text") and isinstance(x.get("text"),str))
            if isinstance(piece,str) and piece:
                content.append(piece)
                if emit and (piece.strip() or len(content)>1):emit(piece)
            for call in part.get("tool_calls") or []:
                idx=call.get("index")
                if type(idx)!=int or not 0<=idx<128:raise ValueError("Invalid streamed tool index")
                target=calls.setdefault(idx,dict(type="function",id="",function=dict(name="",arguments="")))
                if call.get("id"):target["id"]=call["id"]
                for key in ("name","arguments"):
                    fragment=(call.get("function") or {}).get(key)
                    if fragment:target["function"][key]+=fragment
        return False

    pending=[]
    raw_size=0
    async for line in response.aiter_lines():
        if stopped():raise AgentCancelled("任务已停止")
        raw_size+=len(line)
        if raw_size>32*1024*1024:
            raise ValueError("模型响应超过本地接收上限。")
        if line.startswith("data:"):pending.append(line[5:].lstrip(" "))
        elif not line and pending:
            if receive("\n".join(pending)):break
            pending=[]
    else:
        if pending:receive("\n".join(pending))
    if finish=="tool_calls" and not calls:raise ValueError("工具请求缺少参数，未执行。")
    if not finish:raise ValueError("回复流提前断开，未收到结束标志。未自动重试。")
    msg={"role":"assistant","content":"".join(content)}
    if reasoning:msg["reasoning_content"]="".join(reasoning)
    if refusal:msg["refusal"]="".join(refusal)
    if calls:
        if finish!="tool_calls":raise ValueError("工具请求未完整返回，未执行。")
        msg["tool_calls"]=[calls[i] for i in sorted(calls)]
        for call in msg["tool_calls"]:
            if not call["id"] or not call["function"]["name"] or not isinstance(json.loads(call["function"]["arguments"]),dict):
                raise ValueError("Invalid tool call")
    info.update(object="chat.completion",choices=[dict(index=0,message=msg,finish_reason=finish)])
    if usage is not None:info["usage"]=usage
    headers={k:v for k,v in response.headers.items() if k.lower() not in
             ("content-type","content-length","transfer-encoding","content-encoding")}
    return httpx.Response(200,request=request,headers=headers,json=info)

