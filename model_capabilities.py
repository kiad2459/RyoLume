"""Conservative model capability hints; never fabricate provider support.

Explicit /models metadata wins. Otherwise only a small, documented allowlist of
OpenAI-hosted model families enables adjustable reasoning effort. Unknown stays
disabled with an explanation in the settings UI.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

EFFORTS=["low","medium","high"]
ALL_EFFORTS=["none","minimal","low","medium","high","xhigh","max","ultra"]
# Exact Chat Completions model and official endpoint pairs. Do not assume that
# a compatibility proxy has the same capabilities as its upstream.
# https://platform.kimi.ai/docs/api/models-overview
# https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions/
_KIMI_K3={"kimi-k3","kimi-k3.1-pro","kimi-k3.1-pro-highspeed"}
_QWEN_FOUR={"qwen4-max","qwen4-35b-a3b"}
_QWEN_THREE={"qwen3.8-max","qwen3.8-max-0902","qwen3.8-flash","qwen3.8-2.4t-a95b","qwen3.8-27b","qwen3.6-flash","qwen3.8-omni-flash"}
def official_chat_effort(host,model,base_url):
    host=host.casefold();model=model.casefold()
    if host=="api.deepseek.com" and model in {"deepseek-flash","deepseek-v4-pro"}:
        return ["none","low","high","max"],"high","DeepSeek"
    if host in {"api.moonshot.cn","api.moonshot.ai"}:
        if model in _KIMI_K3:return ["low","high","max"],"max","Kimi"
        if model=="kimi-k3.2-flash":return ["low","medium","high","xhigh","max"],"max","Kimi"
    if (host in {"dashscope.aliyuncs.com","dashscope-intl.aliyuncs.com"} or host.endswith(".maas.aliyuncs.com")) and "/compatible-mode/" in base_url:
        if model in _QWEN_FOUR:return ["none","low","high","xhigh"],"high","Qwen"
        if model in _QWEN_THREE:return ["none","low","medium","xhigh"],"xhigh","Qwen"
    if host=="api.openai.com":
        if model in {"gpt-5","gpt-5-mini","gpt-5-nano"}:return ["minimal","low","medium","high"],"medium","OpenAI"
        if model=="gpt-5.1":return ["none","low","medium","high"],"none","OpenAI"
        if model in {"gpt-5.2","gpt-5.4"}:return ["none","low","medium","high","xhigh"],"none","OpenAI"
        # GPT-6's documented Responses options are provided via the subscription
        # route, not blindly passed to the legacy Chat Completions tool adapter.
    return [],"",""

# Exact public Responses model names, not inferred prefixes. Official model pages
# and reasoning guide verified 2026-12-23. Plan entitlements still come from the
# account catalog, and live subscription acceptance must be verified separately.
# https://developers.openai.com/api/docs/guides/reasoning
_PLAN_REASONING_FIVE=frozenset(("gpt-6.3-astra","gpt-6.2-astra","gpt-6.2-sol","gpt-6.1-sol","gpt-6-astra"))
_PLAN_REASONING_NONE=frozenset(("gpt-6.1-terra","gpt-6-sol","gpt-6-luna","gpt-5.6-luna"))
def plan_reasoning_efforts(model):
    levels=["low","medium","high","xhigh","max"]
    if model in _PLAN_REASONING_FIVE:return levels
    if model in _PLAN_REASONING_NONE:return ["none",*levels]
    return []

def _contains_param(params,name):
    aliases={name,name.replace("_","."),name.replace("_","-")}
    return any(p.casefold() in aliases for p in params)

def capabilities_for(kind,model,metadata=None,base_url=""):
    model=str(model or "").strip();meta=metadata if isinstance(metadata,dict) else {}
    if kind=="chatgpt_plan":
        # Direct subscription route in this experimental build is text-only.
        # Unsupported/missing parameters must never be sent to Responses.
        levels=plan_reasoning_efforts(model)
        if isinstance(meta.get("plan_efforts"),list):levels=[v for v in levels if v in meta["plan_efforts"]]
        return {"vision":{"supported":False,"source":""},
            "stream":{"supported":True,"include_usage":False},"model":model,"kind":kind,
            "reasoning":{"supported":bool(levels),"adjustable":bool(levels),"values":levels,"default":"medium" if "medium" in levels else (levels[0] if levels else ""),
                "reason":"官方 Responses 模型档位；订阅预览仍待实际账户验证。" if levels else "当前模型没有已核实的推理档位，保留服务默认。","hinted":bool(levels)},
            "max_output":{"supported":False,"reason":"ChatGPT 订阅 Responses 不接受 max_output_tokens。"},
            "timeout":{"supported":True,"reason":"Client timeout"},
            "tool_calling":{"declared":False,"reason":"订阅文本预览暂不支持工具；请切换其他 API。"},
            "context_length":None,"context_source":""}
    params=[p for p in meta["supported_parameters"] if isinstance(p,str)] if isinstance(meta.get("supported_parameters"),list) else []
    caps=meta.get("capabilities") if isinstance(meta.get("capabilities"),dict) else {}
    host=""
    try:host=urlsplit(base_url or "").hostname or ""
    except ValueError:pass

    declared=meta.get("effort") if isinstance(meta.get("effort"),dict) else {}
    levels=[x for x in declared["supported_levels"] if x in ALL_EFFORTS] if isinstance(declared.get("supported_levels"),list) else []
    official_deepseek=host.casefold()=="api.deepseek.com" and model.casefold() in {"deepseek-flash","deepseek-v4-pro"}
    explicit_effort=(meta.get("reasoning_effort") is True or caps.get("reasoning_effort") is True or _contains_param(params,"reasoning_effort"))
    native_levels,native_default,native_vendor=official_chat_effort(host,model,base_url)
    if native_levels:
        levels=native_levels
        effort_reason=native_vendor+" 官方 Chat Completions 档位："+ " / ".join(levels)
    elif levels:
        effort_reason="模型列表声明支持的推理档位："+ " / ".join(levels)
    elif explicit_effort:
        levels=[]
        effort_reason="端点声明支持推理强度，但未给出合法档位；保留模型默认。"
    else:
        levels=[]
        effort_reason="模型未声明推理强度支持，参数已禁用。"
    if meta.get("reasoning_effort") is False or caps.get("reasoning_effort") is False:
        levels=[]
        effort_reason="端点明确不支持调整推理强度。"
    adjustable=bool(levels)
    default_level=native_default if native_levels else declared.get("default_level")
    if default_level not in levels:default_level="medium" if "medium" in levels else (levels[0] if levels else "")

    explicit_max=meta.get("max_output_tokens")
    marks_max_supported=(explicit_max is True or type(explicit_max) is int and explicit_max>0) or caps.get("max_output_tokens") is True or _contains_param(params,"max_tokens") or _contains_param(params,"max_completion_tokens")
    declared_no_max=isinstance(params,list) and len(params)>0 and not marks_max_supported and explicit_max is not True
    max_supported=not declared_no_max and explicit_max is not False and caps.get("max_output_tokens") is not False
    max_reason="由 LangChain 适配器映射到 max_tokens / max_completion_tokens。" if max_supported else "模型列表未声明输出上限参数；已禁用，避免请求失败。"

    tool_explicit=meta.get("tool_calling") is True or caps.get("tool_calling") is True or _contains_param(params,"tools")
    reasoning_hint=meta.get("reasoning") is True or caps.get("reasoning") is True
    # Tool calling is not assumed just because the protocol exists. This is a hint;
    # actual tool-call validation happens through a real request when the user tries it.
    tool_reason="模型元数据声明支持工具调用；仍需实际请求验证。" if tool_explicit else "未获得工具调用能力的明确声明；RyoLume 仍会按原生工具协议尝试，失败会如实显示。"
    declared_context=next((meta[k] for k in ("context_length","context_window","max_model_len") if type(meta.get(k)) is int and meta[k]>0),None)
    context_length=declared_context if type(declared_context) is int and declared_context>0 else (1000000 if official_deepseek else None)
    # Official model specifications verified 2026-12-22:
    # https://api-docs.deepseek.com/quick_start/pricing/
    context_source="model_metadata" if type(declared_context) is int and declared_context>0 else ("official_deepseek" if official_deepseek else "")
    declared_inputs=meta.get("input_modalities")
    image_flags=[caps.get("vision"),caps.get("image_input"),meta.get("vision")]
    if False in image_flags or isinstance(declared_inputs,list) and "image" not in declared_inputs:
        vision=False;vision_source="model_metadata"
    elif any(f is True for f in image_flags) or isinstance(declared_inputs,list) and "image" in declared_inputs:
        vision=True;vision_source="model_metadata"
    elif official_deepseek and model=="deepseek-flash":
        vision=True;vision_source="official_deepseek"
    elif host=="api.openai.com" and model in ("gpt-4.1","gpt-4o","gpt-5","gpt-5-mini"):
        vision=True;vision_source="official_openai"
    else:
        vision=False;vision_source=""
    stream=(caps.get("stream") is not False and
        (kind in ("deepseek","openai","ollama") or host in ("api.deepseek.com","api.openai.com","api.moonshot.cn","api.moonshot.ai")
         or "stream" in params or caps.get("stream") is True))
    stream_usage=stream and caps.get("stream_options") is not False and (
        kind in ("deepseek","openai") or host in ("api.deepseek.com","api.openai.com")
        or "stream_options" in params or caps.get("stream_options") is True)
    return {
        "vision":{"supported":vision,"source":vision_source},
        "stream":{"supported":stream,"include_usage":stream_usage},
        "model":model,"kind":kind,
        "reasoning":{"supported":bool(adjustable),"adjustable":bool(adjustable),"values":levels,"default":default_level,"reason":effort_reason,"hinted":bool(reasoning_hint or adjustable)},
        "max_output":{"supported":bool(max_supported),"reason":max_reason,
            "limit":explicit_max if type(explicit_max) is int and explicit_max>0 else None},
        "timeout":{"supported":True,"reason":"请求超时由 RyoLume HTTP 客户端执行。"},
        "tool_calling":{"declared":bool(tool_explicit),"reason":tool_reason},
        "context_length":context_length,"context_source":context_source,
    }

def output_policy(provider):
    p=provider if isinstance(provider,dict) else {}
    mode=p.get("max_output_policy")
    if mode in ("adaptive","fixed"):return mode
    try:return "adaptive" if int(p.get("max_output_tokens",4096))==4096 else "fixed"
    except (TypeError,ValueError):return "adaptive"


def effective_output(provider,capabilities):
    """Return the explicit or provider-declared transport allowance, not a spend estimate."""
    p=provider if isinstance(provider,dict) else {}
    caps=capabilities if isinstance(capabilities,dict) else {}
    maximum=caps.get("max_output",{})
    if not maximum.get("supported"):return None
    declared=maximum.get("limit")
    if type(declared) is not int or declared<1:declared=None
    if output_policy(p)=="adaptive":
        return declared if declared is not None else 4096  # unknown-provider initial allowance, not a task cap
    try:fixed=max(64,min(100_000_000 if p.get("max_output_policy")=="fixed" else 65536,int(p.get("max_output_tokens",4096))))
    except (TypeError,ValueError):fixed=4096
    return min(fixed,declared) if declared is not None else fixed


def fit_output_context(payload,model,capacity):
    """Respect a known physical context window using the actual request payload."""
    if type(capacity) is not int or capacity<=0:return payload
    field=next((k for k in ("max_completion_tokens","max_tokens") if type(payload.get(k)) is int and payload[k]>0),None)
    if field:
        from token_estimation import estimate_request
        incoming=estimate_request(payload,model)[0]
        payload[field]=min(payload[field],max(1,capacity-incoming-32))
    return payload


def effective_controls(provider,capabilities):
    """Return only parameters the capability gate allows us to send."""
    p=provider if isinstance(provider,dict) else {}
    caps=capabilities if isinstance(capabilities,dict) else {}
    timeout=p.get("request_timeout",90)
    try:timeout=max(5,min(300,int(timeout)))
    except (TypeError,ValueError):timeout=90
    out={"request_timeout":timeout,"rate_limit_retries":p.get("rate_limit_retries",2),"rate_limit_max_wait":p.get("rate_limit_max_wait",60)}
    if caps.get("reasoning",{}).get("adjustable"):
        v=str(p.get("reasoning_effort","medium"))
        levels=caps["reasoning"]["values"]
        out["reasoning_effort"]=v if v in levels else caps["reasoning"].get("default",levels[0])
    cap=effective_output(p,caps)
    if cap is not None:out["max_output_tokens"]=cap
    return out
