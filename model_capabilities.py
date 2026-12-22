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
_OPENAI_EFFORT=re.compile(r"^(o(?:1|3|4)(?:$|[-_])|gpt-5(?:$|[-_]))",re.I)

def _contains_param(params,name):
    aliases={name,name.replace("_","."),name.replace("_","-")}
    return any(p.casefold() in aliases for p in params)

def capabilities_for(kind,model,metadata=None,base_url=""):
    model=str(model or "").strip();meta=metadata if isinstance(metadata,dict) else {}
    params=[p for p in meta.get("supported_parameters",[]) if isinstance(p,str)]
    caps=meta.get("capabilities") if isinstance(meta.get("capabilities"),dict) else {}
    host=""
    try:host=urlsplit(base_url or "").hostname or ""
    except ValueError:pass

    declared=meta.get("effort") if isinstance(meta.get("effort"),dict) else {}
    levels=[x for x in declared.get("supported_levels",[]) if x in ALL_EFFORTS]
    official_deepseek=host.casefold()=="api.deepseek.com" and model.casefold() in {"deepseek-flash","deepseek-v4-pro"}
    explicit_effort=(meta.get("reasoning_effort") is True or caps.get("reasoning_effort") is True or _contains_param(params,"reasoning_effort"))
    official_openai=host.casefold()=="api.openai.com" and bool(_OPENAI_EFFORT.match(model))
    if official_deepseek:
        levels=["none"]+list(dict.fromkeys(levels or ["low","high","max"]))
        effort_reason="DeepSeek 官方支持关闭思考、low / high / max。"
    elif levels:
        effort_reason="模型列表声明支持的推理档位："+ " / ".join(levels)
    elif explicit_effort or official_openai:
        levels=EFFORTS[:]
        effort_reason="端点声明支持推理强度："+ " / ".join(levels)
    else:
        levels=[]
        effort_reason="模型未声明推理强度支持，参数已禁用。"
    adjustable=bool(levels)
    default_level=declared.get("default_level")
    if default_level not in levels:default_level="high" if official_deepseek else "medium" if "medium" in levels else (levels[0] if levels else "")

    explicit_max=meta.get("max_output_tokens")
    marks_max_supported=explicit_max is True or caps.get("max_output_tokens") is True or _contains_param(params,"max_tokens") or _contains_param(params,"max_completion_tokens")
    declared_no_max=isinstance(params,list) and len(params)>0 and not marks_max_supported and explicit_max is not True
    max_supported=not declared_no_max
    max_reason="由 LangChain 适配器映射到 max_tokens / max_completion_tokens。" if max_supported else "模型列表未声明输出上限参数；已禁用，避免请求失败。"

    tool_explicit=meta.get("tool_calling") is True or caps.get("tool_calling") is True or _contains_param(params,"tools")
    reasoning_hint=meta.get("reasoning") is True or caps.get("reasoning") is True
    # Tool calling is not assumed just because the protocol exists. This is a hint;
    # actual tool-call validation happens through a real request when the user tries it.
    tool_reason="模型元数据声明支持工具调用；仍需实际请求验证。" if tool_explicit else "未获得工具调用能力的明确声明；Plume 仍会按原生工具协议尝试，失败会如实显示。"
    declared_context=next((meta[k] for k in ("context_length","context_window","max_model_len") if type(meta.get(k)) is int and meta[k]>0),None)
    context_length=declared_context if type(declared_context) is int and declared_context>0 else (1000000 if official_deepseek else None)
    # Official model specifications verified 2026-12-22:
    # https://api-docs.deepseek.com/quick_start/pricing/
    context_source="model_metadata" if type(declared_context) is int and declared_context>0 else ("official_deepseek" if official_deepseek else "")
    return {
        "model":model,"kind":kind,
        "reasoning":{"supported":bool(adjustable),"adjustable":bool(adjustable),"values":levels,"default":default_level,"reason":effort_reason,"hinted":bool(reasoning_hint or adjustable)},
        "max_output":{"supported":bool(max_supported),"reason":max_reason},
        "timeout":{"supported":True,"reason":"请求超时由 Plume HTTP 客户端执行。"},
        "tool_calling":{"declared":bool(tool_explicit),"reason":tool_reason},
        "context_length":context_length,"context_source":context_source,
    }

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
    if caps.get("max_output",{}).get("supported"):
        try:out["max_output_tokens"]=max(64,min(65536,int(p.get("max_output_tokens",4096))))
        except (TypeError,ValueError):out["max_output_tokens"]=4096
    return out
