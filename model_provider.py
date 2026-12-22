"""LangChain model adapter for local and OpenAI-compatible endpoints.

This is a public extension point: adapters receive the validated Endpoint, a
configured httpx client, and an optional normalized provider dictionary.
"""
from model_capabilities import capabilities_for,effective_controls

def make_model(endpoint, client, provider=None):
    from langchain_openai import ChatOpenAI
    cfg=provider if isinstance(provider,dict) else {}
    kind=cfg.get("kind") or getattr(endpoint,"kind","openai_compatible")
    metadata={}
    meta_map=cfg.get("model_metadata") if isinstance(cfg.get("model_metadata"),dict) else {}
    metadata=meta_map.get(endpoint.model,getattr(endpoint,"model_metadata",{})) or {}
    caps=capabilities_for(kind,endpoint.model,metadata,endpoint.base)
    controls=effective_controls(cfg or {"request_timeout":getattr(endpoint,"request_timeout",90)},caps)
    common={"model":endpoint.model,"base_url":endpoint.base,
            "api_key":endpoint.key or "local-no-key","timeout":controls["request_timeout"],"max_retries":0,
            "http_client":client}
    if "max_output_tokens" in controls:common["max_tokens"]=controls["max_output_tokens"]
    if "reasoning_effort" in controls:common["reasoning_effort"]=controls["reasoning_effort"]
    if kind=="deepseek" or (endpoint.base.startswith("https://api.deepseek.com/") or endpoint.base=="https://api.deepseek.com"):
        from langchain_deepseek import ChatDeepSeek
        # Standard tool calling; only use thinking controls that passed the capability gate.
        import re
        if not controls.get("reasoning_effort") and not re.search(r"reasoner|deepseek-r1|r1",endpoint.model,re.I):
            common["extra_body"]={"thinking":{"type":"disabled"}}
        class PlumeDeepSeek(ChatDeepSeek):
            def _get_request_payload(self,input_,*,stop=None,**kwargs):
                payload=super()._get_request_payload(input_,stop=stop,**kwargs)
                if payload.get("tools") and controls.get("reasoning_effort") not in (None,"none"):
                    source=self._convert_input(input_).to_messages()
                    target=payload.get("messages",[])
                    if len(source)==len(target):
                        for obj,dest in zip(source,target):
                            reasoning=getattr(obj,"additional_kwargs",{}).get("reasoning_content")
                            if dest.get("role")=="assistant" and isinstance(reasoning,str):dest["reasoning_content"]=reasoning
                return payload
        if controls.get("reasoning_effort") is not None:
            common["extra_body"]={"thinking":{"type":"disabled" if controls["reasoning_effort"]=="none" else "enabled"}}
        return PlumeDeepSeek(**common,use_responses_api=False)
    return ChatOpenAI(**common,use_responses_api=False)
