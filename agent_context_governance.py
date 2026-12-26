"""Deterministic P1 governance: evidence preserving compression, compact context, stable schema selection."""
from __future__ import annotations
import difflib
import hashlib
import json
import re
import unicodedata
from collections import Counter
from token_estimation import estimate_tokens as token_estimate

URL=re.compile(r"https?://[^\s<>\"'\]\[{}]+")
NAMED=re.compile(r"(?i)\b(?:kb_id|chunk_id|doc_id|line_no|errorCode|error_code|id|source|status_code)\s*[\"']?\s*[:=]\s*[\"']?([\w./:@-]+)")
NUMBER=re.compile(r"(?<![\w])[-+]?\d+(?:[.,:/-]\d+)*(?:%|ms|s|GB|MB|元|美元)?")
ERROR_LINE=re.compile(r"error|exception|traceback|failed|错误|失败|异常|\b[45]\d\d\b",re.I)
TERMS=re.compile(r"[a-z0-9_]+|[\u3400-\u9fff]+",re.I)
NEGATION=re.compile(r"\b(?:not|without|except|exclude|before|after|minimum|maximum|under|over|greater|less)\b|不要|不含|排除|之前|之后|至少|至多|以上|以下",re.I)
CRITICAL_QUERY=re.compile(r"[\d]+(?:[.,:/-]\d+)*|https?://[^\s]+|[A-Za-z]:[\\/][^\s]+|\b[\w.-]+\.[\w.-]+\b|[<>=!]+")
def _json(obj):return json.dumps(obj,ensure_ascii=False,separators=(",",":"),sort_keys=True)
def _tokens(value):return tuple(TERMS.findall(unicodedata.normalize("NFKC",value).casefold()))
def query_similar(a,b,threshold=.92,tool="search"):
    if not isinstance(a,str) or not isinstance(b,str) or not a or not b:return False
    if a==b:return True
    a=unicodedata.normalize("NFKC",a).casefold();b=unicodedata.normalize("NFKC",b).casefold()
    if tool=="search_files":return a==b  # literal substring search has no semantic paraphrase contract
    if CRITICAL_QUERY.findall(a)!=CRITICAL_QUERY.findall(b) or NEGATION.findall(a)!=NEGATION.findall(b):return False
    # Avoid treating high lexical overlap as equivalence if a single business term changed.
    ta,tb=_tokens(a),_tokens(b)
    if Counter(ta)!=Counter(tb) or not ta:return False
    return difflib.SequenceMatcher(None,a,b,autojunk=False).ratio()>=threshold

def _facts(text):
    return list(dict.fromkeys([*URL.findall(text),*NAMED.findall(text),*NUMBER.findall(text)]))
def evidence_keys(text):
    try:obj=json.loads(text)
    except (ValueError,TypeError):obj=None
    keys=[]
    def walk(x):
        if isinstance(x,dict):
            if x.get("kb_id") is not None and x.get("chunk_id") is not None:keys.append("kb:"+str(x["kb_id"])+":"+str(x["chunk_id"]))
            for k in ("url","doc_id","line_no"):
                if k in x and isinstance(x[k],(str,int)):keys.append(k+":"+str(x[k]))
            for v in x.values():walk(v)
        elif isinstance(x,list):
            for v in x:walk(v)
    walk(obj)
    keys.extend("url:"+u for u in URL.findall(text))
    return tuple(dict.fromkeys(keys))

def compress_output(text,query,limit,ref):
    """Original fragments only. If indispensable facts cannot fit, return a retrievable pointer."""
    text=str(text);total=token_estimate(text)
    if total<=limit:return text,False
    facts=_facts(text);critical=list(dict.fromkeys(URL.findall(text)+NAMED.findall(text)))
    terms=set(_tokens(query if isinstance(query,str) else ""))
    lines=text.splitlines()
    error_neighbors=set()
    for i,line in enumerate(lines):
        if ERROR_LINE.search(line):error_neighbors.update(range(max(0,i-2),min(len(lines),i+3)))
    def score(i):
        return (1000 if i in error_neighbors else 0)+10*len(terms&set(_tokens(lines[i])))+int(i<3)
    # Keep original line indices, never manufacture facts.
    order=sorted(range(len(lines)),key=lambda i:(-score(i),i))
    chosen=[]
    projection=[]
    try:tree=json.loads(text)
    except (ValueError,TypeError):tree=None
    def project(value,path=""):
        if len(projection)>=80:return
        if isinstance(value,dict):
            for key,item in value.items():project(item,path+"."+str(key) if path else str(key))
        elif isinstance(value,list):
            for i,item in enumerate(value):project(item,path+"["+str(i)+"]")
        elif value is None or type(value) in (str,int,float,bool):
            key=path.rsplit(".",1)[-1].casefold()
            if key in {"id","doc_id","kb_id","chunk_id","url","source","errorcode","error_code","line_no","date","time","timestamp","status_code","amount","count"} or type(value) in (int,float) or (isinstance(value,str) and terms&set(_tokens(value))):
                projection.append({"field":path,"value":value})
    if tree is not None:project(tree)
    hdr={"truncated":True,"ref":ref,"totalTokens":total,"tokensEstimated":True}
    def payload(indices,values,reason=None):
        result={**hdr,"excerpts":[{"line":i+1,"text":lines[i]} for i in sorted(indices)],"facts":values,
                "hint":"原文已保留在任务内证据引用；需要精确内容时读取该引用。"}
        if reason:result["notice"]=reason
        return _json(result)
    # JSON field projection emerges from exact values in facts and selected source lines;
    # if the entire JSON is one long line, retain a bounded prefix plus critical fields.
    if token_estimate(payload([],facts))>limit:
        pointer=payload([],critical,"关键字段无法完整装入本轮预算；请按引用回读原文。")
        if token_estimate(pointer)>limit:
            pointer=_json({**hdr,"hint":"关键字段较多，无法无损压缩；请读取该引用原文。"})
        return pointer,True
    for i in order:
        candidate=payload(chosen+[i],facts)
        if token_estimate(candidate)<=limit:chosen.append(i)
    out=payload(chosen,facts)
    if projection:
        parsed=json.loads(out);parsed["projection"]=[]
        for item in projection:
            candidate={**parsed,"projection":parsed["projection"]+[item]}
            if token_estimate(_json(candidate))<=limit:parsed=candidate
        if parsed["projection"]:out=_json(parsed)
    if any(x not in out for x in critical):
        # JSON escapes may differ; critical field verification is against parsed values.
        vals=json.loads(out).get("facts",[])
        if not all(x in vals for x in critical):return payload([],critical,"请按引用回读原文。"),True
    return out,True

class SchemaLoader:
    def __init__(self,top_k=5):
        self.top_k=top_k;self.active=[];self.last_requested=[]
    def select(self,metadata,query):
        names=sorted(metadata)
        terms=set(_tokens(query if isinstance(query,str) else ""))
        def score(name):
            m=metadata[name]
            return len(terms&set(_tokens(name+" "+" ".join(m.get("tags",()))+" "+m.get("description",""))))
        if not self.active:
            preferred=sorted(names,key=lambda n:(-score(n),n))
            self.active=preferred[:self.top_k]
        self.active=[n for n in self.active if n in metadata]
        for n in self.last_requested:
            if n in metadata and n not in self.active:
                if len(self.active)>=self.top_k:self.active.pop()
                self.active.append(n)
        self.last_requested=[]
        for n in names:
            if len(self.active)>=self.top_k:break
            if n not in self.active:self.active.append(n)
        # Stable order while the selected set does not change.
        self.active.sort()
        return tuple(self.active),tuple(n for n in names if n not in self.active)
    def request(self,name,metadata):
        if name not in metadata:return False
        if name not in self.active and name not in self.last_requested:self.last_requested.append(name)
        return True

def group_tool_pairs(messages):
    """Return non-overlapping complete assistant tool-call + tool-response groups."""
    groups=[];i=0
    while i<len(messages):
        calls=getattr(messages[i],"tool_calls",None)
        if not calls:i+=1;continue
        ids={c.get("id") for c in calls if isinstance(c,dict)}
        if not ids or None in ids:i+=1;continue
        j=i+1;seen=set()
        while j<len(messages) and getattr(messages[j],"type",None)=="tool":
            cid=getattr(messages[j],"tool_call_id",None)
            if cid not in ids or cid in seen:break
            seen.add(cid);j+=1
            if seen==ids:break
        if seen==ids:groups.append((i,j));i=j
        else:i+=1
    return groups

def build_middleware(registry,governance,planner=None):
    """Use the installed LangChain middleware API, preserving tool protocol order."""
    from langchain.agents.middleware import AgentMiddleware
    from langchain_core.messages import ToolMessage

    class GovernanceMiddleware(AgentMiddleware):
        def wrap_model_call(self,request,handler):
            updated=request
            try:
                cfg=governance.config
                if cfg["enabled"]:
                    # Stable across turns unless an explicit load is needed
                    # to operate within a tight hard ceiling.
                    if governance.page_tools:
                        catalogue={k:v for k,v in registry.metadata.items() if not k.startswith("governance_")}
                        active,_=governance.schema_loader.select(catalogue,governance.query)
                        names=set(active)|{"governance_load_tool"}
                        if governance.records and governance.enforcing:names.add("governance_read_evidence")
                        updated=request.override(tools=[t for t in request.tools if getattr(t,"name","") in names])
                    msgs=request.messages
                    if cfg["contextCompaction"] or cfg["evidenceLedger"]:
                        msgs=governance.compact_messages(msgs,())
                    if planner is not None and getattr(planner,"active",False):
                        note=planner.render_tail_note()
                        if note:
                            from langchain_core.messages import HumanMessage
                            msgs=list(msgs)+[HumanMessage(content=note)]
                    if msgs is not request.messages:
                        updated=updated.override(messages=msgs)
            except Exception:governance.fail_open();updated=request
            # Never catch and retry a handler exception (would duplicate a paid API call).
            return handler(updated)
        def wrap_tool_call(self,request,handler):
            call=request.tool_call
            # Loading metadata never changes what the user authorized.
            # All model dispatches consume a budget slot, including trusted developer
            # plugins that do not call registry.execute. The registry reuses this slot.
            try:
                decision=governance.reserve_tool_attempt()
                if decision.action=="stop":return ToolMessage(content=decision.text,tool_call_id=call["id"])
            except Exception:governance.fail_open()
            previous=(getattr(registry.model_tool_context,"name",None),getattr(registry.model_tool_context,"admitted",False),getattr(registry.model_tool_context,"called",False))
            registry.model_tool_context.name=call.get("name");registry.model_tool_context.admitted=True;registry.model_tool_context.called=False
            try:
                result=handler(request)
                if not registry.model_tool_context.called:
                    # Unknown developer plugin: never cache its result or infer read-only status.
                    try:governance.after_tool(call.get("name","plugin"),call.get("args",{}),getattr(result,"content",""),model_boundary=False)
                    except Exception:governance.fail_open()
                return result
            finally:registry.model_tool_context.name,registry.model_tool_context.admitted,registry.model_tool_context.called=previous
    return GovernanceMiddleware()
