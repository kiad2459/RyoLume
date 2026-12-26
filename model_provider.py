"""LangChain model adapter for local and OpenAI-compatible endpoints.

This is a public extension point: adapters receive the validated Endpoint, a
configured httpx client, and an optional normalized provider dictionary.
"""
from model_capabilities import capabilities_for,effective_controls,fit_output_context

def _controls(endpoint, provider):
    cfg=provider if isinstance(provider,dict) else {}
    kind=cfg.get("kind") or getattr(endpoint,"kind","openai_compatible")
    metadata={}
    meta_map=cfg.get("model_metadata") if isinstance(cfg.get("model_metadata"),dict) else {}
    metadata=meta_map.get(endpoint.model,getattr(endpoint,"model_metadata",{})) or {}
    caps=capabilities_for(kind,endpoint.model,metadata,endpoint.base)
    controls=effective_controls(cfg or {"request_timeout":getattr(endpoint,"request_timeout",90)},caps)
    deepseek=kind=="deepseek" or endpoint.base.startswith("https://api.deepseek.com/") or endpoint.base=="https://api.deepseek.com"
    return deepseek, controls, metadata, caps



def trim_deepseek_reasoning_messages(source_messages, target_messages, *, keep_current_turn=True):
    """DeepSeek-V3.2 §3.2.1 reasoning_content trimming.

    Keep reasoning_content on assistant messages after the last user message
    (same-turn tool-call loop) when keep_current_turn is True, and strip
    reasoning_content from all historical assistant messages before last_user_idx.
    """
    if not isinstance(target_messages, list):
        return target_messages
    last_user_idx = -1
    for idx, msg in enumerate(target_messages):
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str) and content.startswith(("EvidenceLedger", "[PlanState")):
            continue
        last_user_idx = idx
    aligned = isinstance(source_messages, list) and len(source_messages) == len(target_messages)
    for idx, dest in enumerate(target_messages):
        if not isinstance(dest, dict) or dest.get("role") != "assistant":
            continue
        if idx > last_user_idx and keep_current_turn:
            if aligned:
                reasoning = getattr(source_messages[idx], "additional_kwargs", {}).get("reasoning_content")
                if isinstance(reasoning, str):
                    dest["reasoning_content"] = reasoning
        else:
            dest.pop("reasoning_content", None)
    return target_messages

def _thinking(controls):
    effort=controls.get("reasoning_effort")
    return {"thinking":{"type":"disabled" if effort=="none" else "enabled"}} if effort is not None else {}


def request_chat(endpoint, client, provider, system, task):
    """The same Chat Completions parameters, without constructing a tool model."""
    if endpoint.kind=="chatgpt_plan":raise ValueError("Use the official plan Responses adapter, not Chat Completions")
    from types import SimpleNamespace
    from agent_engine import IncompleteAnswer
    deepseek, controls, meta, caps = _controls(endpoint, provider)
    params=meta.get("supported_parameters") or ()
    if isinstance(task,list) and task and all(isinstance(m,dict) and isinstance(m.get("role"),str) for m in task):
        chat_messages=[{"role":"system","content":system},*task]
    else:
        chat_messages=[{"role":"system","content":system},{"role":"user","content":task}]
    request={"model":endpoint.model, "stream":False, "messages":chat_messages}
    if "max_output_tokens" in controls:
        limit="max_tokens" if deepseek or ("max_tokens" in params and "max_completion_tokens" not in params) else "max_completion_tokens"
        request[limit]=controls["max_output_tokens"]
    if "reasoning_effort" in controls and not (deepseek and controls["reasoning_effort"]=="none"):
        request["reasoning_effort"]=controls["reasoning_effort"]
    if deepseek:
        request.update(_thinking(controls))
    fit_output_context(request,endpoint.model,caps.get("context_length"))
    headers={"Authorization":"Bearer "+endpoint.key} if endpoint.key else {}
    res=client.post(endpoint.base+"/chat/completions", headers=headers, json=request)
    res.raise_for_status()
    try:
        data=res.json()
        choice=data["choices"][0]
        msg=choice["message"]
        if not isinstance(msg,dict) or msg.get("role","assistant")!="assistant" or data.get("error"):
            raise ValueError()
    except (ValueError,KeyError,IndexError,TypeError) as exc:
        raise IncompleteAnswer("模型服务没有返回有效回答，请检查接口格式。") from exc
    return SimpleNamespace(type="ai",content=msg.get("content"),tool_calls=msg.get("tool_calls") or msg.get("function_call"),
                           additional_kwargs={"refusal":msg.get("refusal")},
                           response_metadata={"finish_reason":choice.get("finish_reason"),"token_usage":data.get("usage")})


def make_model(endpoint, client, provider=None):
    if endpoint.kind=="chatgpt_plan":raise ValueError("Plan tool execution is not yet available")
    from langchain_openai import ChatOpenAI
    deepseek, controls, _, caps = _controls(endpoint,provider)
    common={"model":endpoint.model,"base_url":endpoint.base,
            "api_key":endpoint.key or "local-no-key","timeout":controls["request_timeout"],"max_retries":0,
            "http_client":client}
    if "max_output_tokens" in controls:common["max_tokens"]=controls["max_output_tokens"]
    if "reasoning_effort" in controls and not (deepseek and controls["reasoning_effort"]=="none"):common["reasoning_effort"]=controls["reasoning_effort"]
    if deepseek:
        from langchain_deepseek import ChatDeepSeek
        if _thinking(controls):
            common["extra_body"]=_thinking(controls)
        class PlumeDeepSeek(ChatDeepSeek):
            def _get_request_payload(self,input_,*,stop=None,**kwargs):
                payload=super()._get_request_payload(input_,stop=stop,**kwargs)
                source=self._convert_input(input_).to_messages()
                target=payload.get("messages",[])
                effort=controls.get("reasoning_effort")
                is_reasoner="reasoner" in (getattr(endpoint,"model","") or "").lower()
                keep_current=bool(payload.get("tools")) and ((effort not in (None,"none")) or (is_reasoner and effort!="none"))
                trim_deepseek_reasoning_messages(source,target,keep_current_turn=keep_current)
                return fit_output_context(payload,endpoint.model,caps.get("context_length"))
        return PlumeDeepSeek(**common,use_responses_api=False)
    class LumeChatOpenAI(ChatOpenAI):
        def _get_request_payload(self,input_,*,stop=None,**kwargs):
            payload=super()._get_request_payload(input_,stop=stop,**kwargs)
            return fit_output_context(payload,endpoint.model,caps.get("context_length"))
    return LumeChatOpenAI(**common,use_responses_api=False)
