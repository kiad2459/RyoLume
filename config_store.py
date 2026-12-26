"""Versioned, non-secret Plume preferences. Atomic and defensive by design."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import re
import secrets as _secrets
import threading
import time
from urllib.parse import urlsplit

from permission_policy import MODES, DEFAULT_MODES, STRICT
from version_info import APP_VERSION
from appearance_assets import normalize_preferences
from agent_governance import normalize_config as normalize_agent_guard
from task_metrics import SOFT_DEFAULTS, explicit_limits
from task_execution import normalize_task_engine_config
from multi_agent_scheduler import normalize_multi_agent_config

CONFIG_VERSION=2
PROVIDER_KINDS={
    "deepseek":"DeepSeek",
    "kimi":"Kimi",
    "openai_compatible":"OpenAI",
    "chatgpt_plan":"ChatGPT 订阅（实验）",
    "ollama":"Ollama",
    "custom":"自定义 OpenAI-compatible",
}
PROVIDER_TEMPLATES={
    "deepseek":{"name":"DeepSeek","kind":"deepseek","base_url":"https://api.deepseek.com","credential_mode":"windows"},
    "kimi":{"name":"Kimi","kind":"kimi","base_url":"https://api.moonshot.cn/v1","credential_mode":"windows"},
    "openai_compatible":{"name":"OpenAI","kind":"openai_compatible","base_url":"https://api.openai.com/v1","credential_mode":"windows"},
    "ollama":{"name":"Ollama","kind":"ollama","base_url":"http://127.0.0.1:11434/v1","credential_mode":"none"},
    "custom":{"name":"自定义 OpenAI-compatible","kind":"custom","base_url":"","credential_mode":"windows"},
}
# Official key creation pages, never infer a browser destination from arbitrary URLs.
PROVIDER_KEY_PAGES={
    "api.deepseek.com":"https://platform.deepseek.com/api_keys",
    "api.moonshot.cn":"https://platform.kimi.com/console/api-keys",
    "api.moonshot.ai":"https://platform.kimi.com/console/api-keys",
    "api.openai.com":"https://platform.openai.com/api-keys",
}
def provider_key_page(kind,base_url):
    if kind not in ("deepseek","kimi","openai_compatible","custom") or not isinstance(base_url,str):return ""
    try:
        u=urlsplit(base_url)
        if u.scheme!="https" or u.username or u.password or u.port not in (None,443):return ""
        return PROVIDER_KEY_PAGES.get(u.hostname,"")
    except (TypeError,ValueError):return ""
THEMES={"system","light","dark"}
LANGUAGES={"zh-CN","en","system"}
DENSITIES={"comfortable","compact"}
STARTUP={"new_chat","resume_last"}
PROVIDER_ID_RE=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

class ConfigError(ValueError):
    pass

def _new_provider_id():
    return "p-"+_secrets.token_hex(6)

def _provider(kind):
    if kind not in PROVIDER_TEMPLATES:
        raise ConfigError("未知供应商类型")
    p=deepcopy(PROVIDER_TEMPLATES[kind])
    p.update({
        "id":kind if kind in {"deepseek","kimi","ollama"} else _new_provider_id(),
        "models":[], "model_metadata":{}, "selected_model":"",
        "reasoning_effort":"medium", "max_output_tokens":4096, "max_output_policy":"adaptive",
        "request_timeout":90, "rate_limit_retries":2, "rate_limit_max_wait":60,
    })
    return p

def default_config():
    providers=[]
    return {
        "schema_version":CONFIG_VERSION,
        "update_channel":"stable",
        "dismissed_release_notice":"",
        "general":{"language":"zh-CN","startup":"new_chat","max_tool_calls":12,"personality":"natural","custom_style":"","warm_tool_runtime":False,"close_behavior":"ask"},
        "budgets":dict(SOFT_DEFAULTS),
        "budget_policy":{"version":1,"hard":[]},
        "agentGuard":normalize_agent_guard(),
        "taskEngine":normalize_task_engine_config(),
        "multiAgent":normalize_multi_agent_config(),
        "appearance":{"theme":"system","font_size":16,"density":"comfortable","sidebar_visible":True,"accent_color":"#6B5BA8",**normalize_preferences({})},
        "permissions":{"default_mode":STRICT},
        "providers":providers,
        "selected_provider":"",
        "workspaces":[],
        "last_workspace":"",
        "last_conversation":"",
        "favorite_models":[],
    }

def _valid_base_url(value):
    if not isinstance(value,str) or not value.strip() or len(value)>500:
        raise ConfigError("API 地址不能为空且不能超过 500 字符")
    value=value.strip().rstrip("/")
    try:u=urlsplit(value)
    except ValueError as exc:raise ConfigError("API 地址不合法") from exc
    local=u.hostname in {"localhost","127.0.0.1","::1"}
    if u.username or u.password or u.query or u.fragment or not u.hostname:
        raise ConfigError("API 地址不能包含凭据、查询参数或片段")
    if u.scheme!="https" and not (local and u.scheme=="http"):
        raise ConfigError("远程 API 必须使用 HTTPS；HTTP 仅允许本机回环地址")
    return value

def _int(value,default,low,high):
    try:value=int(value)
    except (TypeError,ValueError):return default
    return max(low,min(high,value))

def _text(value,default="",limit=200):
    if not isinstance(value,str):return default
    return value.strip()[:limit]

def _meta(raw):
    """Keep a small, non-secret capability hint object from /models metadata."""
    if not isinstance(raw,dict):return {}
    out={}
    if type(raw.get("plan_priority")) is bool:out["plan_priority"]=raw["plan_priority"]
    if isinstance(raw.get("plan_efforts"),list):
        out["plan_efforts"]=[x for x in raw["plan_efforts"] if x in ("none","minimal","low","medium","high","xhigh","max","ultra","persistent")][:12]
    if isinstance(raw.get("owned_by"),str):out["owned_by"]=_text(raw["owned_by"],limit=80)
    if isinstance(raw.get("display_name"),str):out["display_name"]=_text(raw["display_name"],limit=120)
    for k in ("context_length","max_model_len","context_window"):
        if type(raw.get(k)) is int and 0<raw[k]<=100_000_000:
            out["context_length"]=raw[k];break
    params=raw.get("supported_parameters")
    if isinstance(params,list):
        out["supported_parameters"]=[_text(x,limit=80) for x in params[:80] if isinstance(x,str)]
    caps=raw.get("capabilities")
    if isinstance(caps,dict):
        out["capabilities"]={k:caps[k] for k in ("tool_calling","reasoning","reasoning_effort","vision","image_input","stream","stream_options","max_output_tokens") if type(caps.get(k)) is bool}
    modalities=raw.get("input_modalities")
    if not isinstance(modalities,list) and isinstance(raw.get("architecture"),dict):
        modalities=raw["architecture"].get("input_modalities")
    if isinstance(modalities,list):
        out["input_modalities"]=list(dict.fromkeys(m for m in modalities[:20] if m in ("text","image","audio")))
    if type(raw.get("max_output_tokens")) is int and 1<=raw["max_output_tokens"]<=100_000_000:
        out["max_output_tokens"]=raw["max_output_tokens"]
    if type(raw.get("max_output_tokens")) is bool:out["max_output_tokens"]=raw["max_output_tokens"]
    if type(raw.get("vision")) is bool:out["vision"]=raw["vision"]
    for k in ("tool_calling","reasoning_effort"):
        if isinstance(raw.get(k),bool):out[k]=raw[k]
    effort=raw.get("effort")
    if isinstance(effort,dict):
        allowed={"none","minimal","low","medium","high","xhigh","max","ultra"}
        levels=[x for x in effort.get("supported_levels",[]) if isinstance(x,str) and x in allowed] if isinstance(effort.get("supported_levels"),list) else []
        if levels:out["effort"]={"supported_levels":list(dict.fromkeys(levels)),"default_level":effort.get("default_level") if effort.get("default_level") in levels else levels[0]}
    return out


def public_plan_label(profile_id):
    """Stable non-identifying label; never include an OAuth email in UI/config."""
    return "Account "+str(profile_id)[-8:].upper()


def normalize_provider(raw,existing=None):
    if not isinstance(raw,dict):raise ConfigError("供应商配置不合法")
    kind=_text(raw.get("kind"),"",40)
    if kind not in PROVIDER_KINDS:raise ConfigError("未知供应商类型")
    base=_valid_base_url(raw.get("base_url",""))
    pid=_text(raw.get("id"),_new_provider_id(),64)
    if not PROVIDER_ID_RE.fullmatch(pid):raise ConfigError("供应商 ID 只能包含字母、数字、下划线和短横线")
    if pid in {"__proto__","constructor","prototype"}:pid=_new_provider_id()
    name=_text(raw.get("name"),PROVIDER_KINDS[kind],60) or PROVIDER_KINDS[kind]
    mode=_text(raw.get("credential_mode"),"none" if kind=="ollama" else "windows",20)
    if mode not in {"windows","session","none"}:raise ConfigError("未知密钥保存方式")
    if kind=="chatgpt_plan" and (base!="https://api.openai.com/v1" or mode!="none" or not re.fullmatch(r"plan-[a-f0-9]{32}",pid)):
        raise ConfigError("ChatGPT plan provider must be bound to its app-owned OAuth registration")
    if kind=="chatgpt_plan":name="ChatGPT · "+public_plan_label(pid)
    models=[]
    if isinstance(raw.get("models"),list):
        for m in raw["models"]:
            if isinstance(m,str) and m.strip() and len(m.strip())<=240 and m.strip() not in models:
                models.append(m.strip())
            if len(models)>=500:break
    metas={}
    rm=raw.get("model_metadata")
    if isinstance(rm,dict):
        for m in models:
            if isinstance(rm.get(m),dict):metas[m]=_meta(rm[m])
    effort=_text(raw.get("reasoning_effort"),"medium",20)
    if effort not in {"none","minimal","low","medium","high","xhigh","max","ultra"}:effort="medium"
    # Legacy default 4096 had no provenance; only non-default values imply a
    # fixed preference. Explicit fixed 4096 remains fixed.
    output_policy=raw.get("max_output_policy")
    max_output=_int(raw.get("max_output_tokens"),4096,64,100_000_000 if output_policy=="fixed" else 65536)
    if output_policy not in ("adaptive","fixed"):
        output_policy="adaptive" if max_output==4096 else "fixed"
    return {
        "id":pid,"name":name,"kind":kind,"base_url":base,
        "credential_mode":mode,"models":models,"model_metadata":metas,
        "selected_model":_text(raw.get("selected_model"),"",240),
        "reasoning_effort":effort,
        "max_output_tokens":max_output,"max_output_policy":output_policy,
        "request_timeout":_int(raw.get("request_timeout"),90,5,300),
        "rate_limit_retries":_int(raw.get("rate_limit_retries"),2,0,5),
        "rate_limit_max_wait":_int(raw.get("rate_limit_max_wait"),60,1,300),
    }

def _workspace(value):
    if not isinstance(value,str) or not value.strip() or "\x00" in value or len(value)>1000:return ""
    try:return os.path.normcase(os.path.abspath(os.path.expanduser(value.strip())))
    except (OSError,ValueError):return ""

def _migrate_v1(raw):
    """Best-effort migration for the V0.1 single-endpoint shape and early v1 drafts."""
    out=deepcopy(raw)
    seed=default_config()
    legacy=any(k in raw for k in ("base","api_base","apiBase","model","key","api_key"))
    if not legacy:
        # v1 drafts might already have the grouped keys but lack schema_version.
        for k in ("general","appearance","permissions","providers","workspaces"):
            if k in raw:out.setdefault(k,seed[k])
        out["schema_version"]=CONFIG_VERSION
        return out
    base=_text(raw.get("base") or raw.get("api_base") or raw.get("apiBase"),"",500)
    model=_text(raw.get("model"),"",240)
    host=urlsplit(base).hostname if base else ""
    kind="ollama" if host in {"localhost","127.0.0.1","::1"} else ("deepseek" if host=="api.deepseek.com" else "custom")
    try:
        p=_provider(kind)
        p.update({"id":"legacy","name":{"deepseek":"DeepSeek","ollama":"Ollama","custom":"迁移的自定义端点"}[kind],"base_url":base,"selected_model":model})
        if kind=="ollama":p["credential_mode"]="none"
        out=seed
        out["providers"]=[p]
        out["selected_provider"]="legacy"
        ws=_workspace(raw.get("workspace",""))
        if ws:out["workspaces"]=[ws];out["last_workspace"]=ws
        mode=_text(raw.get("mode") or raw.get("permission_mode"),STRICT,20)
        out["permissions"]["default_mode"]=mode if mode in DEFAULT_MODES else STRICT
    except (ConfigError,ValueError):
        out=seed
    # Never migrate legacy key/api_key fields: credentials belong in the OS store.
    return out

def normalize_config(raw):
    if not isinstance(raw,dict):return default_config()
    version=raw.get("schema_version",0)
    if not isinstance(version,int) or version<1:
        raw=_migrate_v1(raw)
    elif version>CONFIG_VERSION:
        # Keep operation possible, but never reinterpret or overwrite a future file.
        seed=default_config();return seed
    seed=default_config();out=deepcopy(seed)
    general=raw.get("general") if isinstance(raw.get("general"),dict) else {}
    out["general"]["language"]=general.get("language") if general.get("language") in LANGUAGES else "zh-CN"
    out["general"]["startup"]=general.get("startup") if general.get("startup") in STARTUP else "new_chat"
    out["general"]["max_tool_calls"]=_int(general.get("max_tool_calls"),12,1,30)
    out["general"]["personality"]=general.get("personality") if general.get("personality") in {"natural","rational","concise","patient","custom"} else "natural"
    out["general"]["custom_style"]=_text(general.get("custom_style"),"",500)
    out["general"]["warm_tool_runtime"]=general.get("warm_tool_runtime") is True
    out["general"]["close_behavior"]=general.get("close_behavior") if general.get("close_behavior") in ("ask","tray","exit") else "ask"
    budgets=raw.get("budgets") if isinstance(raw.get("budgets"),dict) else {}
    out["budgets"]["max_model_requests"]=_int(budgets.get("max_model_requests"),12,1,100)
    out["budgets"]["max_total_tokens"]=_int(budgets.get("max_total_tokens"),50000,500,2_000_000)
    out["budgets"]["max_seconds"]=_int(budgets.get("max_seconds"),300,10,3600)
    guard=raw.get("agentGuard")
    policy=raw.get("budget_policy")
    current=isinstance(policy,dict) and policy.get("version")==1
    # .12 persisted the full enforcing factory configuration. Migrate only
    # stock guard settings, keeping customized profiles and ceilings intact.
    normalized=normalize_agent_guard(guard or None)
    if not current and normalized==normalize_agent_guard({}) and (not guard or set(guard)==set(normalized)):
        normalized=normalize_agent_guard()
    out["agentGuard"]=normalized
    out["budget_policy"]["hard"]=explicit_limits(out["budgets"], normalized, policy.get("hard") if current else ())
    out["taskEngine"]=normalize_task_engine_config(raw.get("taskEngine"))
    out["multiAgent"]=normalize_multi_agent_config(raw.get("multiAgent"))
    appearance=raw.get("appearance") if isinstance(raw.get("appearance"),dict) else {}
    out["appearance"]["theme"]=appearance.get("theme") if appearance.get("theme") in THEMES else "system"
    accent=appearance.get("accent_color")
    out["appearance"]["accent_color"]=accent.upper() if isinstance(accent,str) and re.fullmatch(r"#[0-9A-Fa-f]{6}",accent) else "#6B5BA8"

    out["appearance"].update(normalize_preferences(appearance))
    out["appearance"]["font_size"]=_int(appearance.get("font_size"),16,12,18)
    out["appearance"]["density"]=appearance.get("density") if appearance.get("density") in DENSITIES else "comfortable"
    out["appearance"]["sidebar_visible"]=appearance.get("sidebar_visible",True) if isinstance(appearance.get("sidebar_visible",True),bool) else True
    permissions=raw.get("permissions") if isinstance(raw.get("permissions"),dict) else {}
    out["permissions"]["default_mode"]=permissions.get("default_mode") if permissions.get("default_mode") in DEFAULT_MODES else STRICT
    providers=[];seen=set()
    for item in raw.get("providers",[]) if isinstance(raw.get("providers"),list) else []:
        try:p=normalize_provider(item)
        except ConfigError:continue
        if p["id"] in seen:continue
        seen.add(p["id"]);providers.append(p)
    out["providers"]=providers or seed["providers"]
    ids={p["id"] for p in out["providers"]}
    valid_models={(p["id"],m) for p in out["providers"] for m in [p.get("selected_model"),*p.get("models",[])] if m}
    favorites=raw.get("favorite_models",[])
    for pair in favorites[:200] if isinstance(favorites,list) else []:
        if not isinstance(pair,list) or len(pair)!=2 or not all(isinstance(v,str) for v in pair):continue
        if tuple(pair) in valid_models and pair not in out["favorite_models"]:out["favorite_models"].append(pair)

    out["selected_provider"]=raw.get("selected_provider") if raw.get("selected_provider") in ids else next((p["id"] for p in providers if p["selected_model"]),"")
    workspaces=[]
    for item in raw.get("workspaces",[]) if isinstance(raw.get("workspaces"),list) else []:
        w=_workspace(item if isinstance(item,str) else item.get("path","") if isinstance(item,dict) else "")
        if w and w not in workspaces:workspaces.append(w)
        if len(workspaces)>=30:break
    out["workspaces"]=workspaces
    last=_workspace(raw.get("last_workspace",""))
    out["last_workspace"]=last if last in workspaces else (workspaces[0] if workspaces else "")
    last_id=_text(raw.get("last_conversation"),"",80)
    out["last_conversation"]=last_id if re.fullmatch(r"[A-Za-z0-9_-]{1,80}",last_id) else ""
    out["update_channel"]=raw.get("update_channel") if raw.get("update_channel") in ("stable","beta") else "stable"
    from release_version import version_key
    dismissed=raw.get("dismissed_release_notice")
    out["dismissed_release_notice"]=dismissed if version_key(dismissed) else ""
    out["schema_version"]=CONFIG_VERSION
    return out

class ConfigStore:
    def __init__(self,path):
        self.path=Path(path);self.lock=threading.RLock();self.load_warning=None

    def load(self):
        with self.lock:
            self.load_warning=None
            if not self.path.exists():return default_config()
            try:
                raw=json.loads(self.path.read_text(encoding="utf-8-sig"))
                if not isinstance(raw,dict):raise ValueError("配置根节点不是对象")
                version=raw.get("schema_version",0)
                if isinstance(version,int) and version>CONFIG_VERSION:
                    raise ValueError("配置来自更新版本的 Plume")
                result=normalize_config(raw)
                # Remove legacy email-derived provider labels from plaintext preferences.
                # The protected OAuth vault and profile bindings are not changed.
                providers=raw.get("providers",[])
                if isinstance(providers,list) and any(isinstance(row,dict) and row.get("kind")=="chatgpt_plan" and "@" in str(row.get("name","")) for row in providers):
                    try:self.save(result)
                    except OSError:pass  # still use the sanitized in-memory configuration
                return result
            except Exception as exc:
                self.load_warning="配置文件无法读取，已使用默认值并保留原文件副本："+str(exc)[:180]
                try:
                    stamp=time.strftime("%Y%m%d-%H%M%S")
                    backup=self.path.with_name(self.path.stem+".invalid-"+stamp+self.path.suffix)
                    backup.write_bytes(self.path.read_bytes())
                except OSError:pass
                return default_config()

    def save(self,config):
        clean=normalize_config(config)
        with self.lock:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_name(self.path.name+".tmp-"+str(os.getpid())+str(threading.get_ident()))
            payload=json.dumps(clean,ensure_ascii=False,indent=2)+"\n"
            temp.write_text(payload,encoding="utf-8",newline="\n")
            os.replace(temp,self.path)
        return clean

    def reset(self):
        return self.save(default_config())

if __name__=="__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        s=ConfigStore(Path(d)/"settings.json");assert s.load()["schema_version"]==2
        print("config_store self-test: OK")
