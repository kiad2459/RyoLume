"""Local extractive compression of contiguous completed turns."""
from dataclasses import dataclass
import hashlib
import heapq
import re

CATEGORIES={
    "约束":r"必须|禁止|保留|不要|不得|约束|授权|权限|审批|must|never|do not|approval",
    "关键决策":r"决定|采用|决策|选择|使用|decid|chosen|use ",
    "当前错误":r"错误|失败|异常|traceback|error|exception|failed",
    "未完成事项":r"待办|未完成|剩余|下一步|尚未|todo|pending|remaining|next step",
    "代码事实与版本":r"(?<![\w/-])[\w/-]{1,160}\.[A-Za-z0-9]{1,8}\b|sha256|\b(def|class|function|const|commit|version)\b|\x60|版本|接口"
}

_patterns={k:re.compile(v,re.I) for k,v in CATEGORIES.items()}


def digest(rows,candidates=None):
    sections={k:[] for k in ["用户目标",*CATEGORIES,"已验证结果","历史回复摘录（未核实）"]}
    seen=set()
    for i,m in enumerate(rows):
        if m.get("local_only"):continue
        role,text=m["kind"],m["value"]
        if role=="info" and text.startswith("Evidence · "):
            if (role,text) in seen:continue
            seen.add((role,text));sections["已验证结果"].append(f"#{i+1} {text}")
            continue
        if role not in ("user","agent"):continue
        code=False
        for line in text.splitlines():
            if line.lstrip().startswith(("~~~",chr(96)*3)):code=not code
            if not line.strip():continue
            if not code and (role,line) in seen:continue
            seen.add((role,line))
            key=next((k for k,v in _patterns.items() if v.search(line)),None)
            if code:key="代码事实与版本"
            if role=="user" and not sections["用户目标"]:key="用户目标"
            if not key:key="用户目标" if role=="user" else "历史回复摘录（未核实）"
            if key.startswith("历史"):
                if candidates is not None and (len(sections[key])>=4 or len(line)>200):
                    # Store only row numbers. Fetch from the validated
                    # original at recall time, never cache an extra transcript.
                    candidates.add(i)
                line=line[:200]
                if len(sections[key])>=4:continue
            sections[key].append(f"#{i+1} {role} {line}")
    return "\n".join(k+"：\n"+("\n".join(v) if v else "无明确记录") for k,v in sections.items())


@dataclass
class Pack:
    end: int
    fingerprint: bytes
    summary: str
    candidates: tuple
    scope: str
    threshold: int


def _fingerprint(rows,n):
    h=hashlib.sha256()
    for i in range(n):
        m=rows[i]
        data=m["value"].encode("utf8")
        h.update(m["kind"].encode("ascii")+len(data).to_bytes(8,"big"))
        h.update(data)
    return h.digest()


def _recall(rows,pack,query,limit):
    """Up to three relevant historic excerpts. Never elevate them to evidence."""
    from local_memory import terms
    words=terms(query[:1024]) - {"请问","请你","什么","之前","请回","回复","继续","的是","我们","the","to","and","is","an","in"}
    if not words or not pack.candidates or limit<80:return ""
    # Length ordering is deterministic across Python hash seeds.
    needles=sorted(words,key=lambda w:(-len(w),w))[:48]
    def score():
        for i in pack.candidates:
            raw=rows[i]["value"]
            folded=raw.casefold()
            hits=[w for w in needles if w in folded]
            if not hits:continue
            if len(hits)<2 and len(hits[0])<3 and len(needles)>2:continue
            n=sum(1+min(8,len(w)) for w in hits)
            yield n,i,folded.find(hits[0])
    found=[]
    for _,i,pos in heapq.nlargest(6,score()):
        raw=rows[i]["value"]
        size=min(limit,440)
        start=max(0,min(pos-size//3,len(raw)-size))
        text=raw[start:start+size].strip()
        if not text or text in pack.summary or any(text in s for s in found):continue
        line=f"#{i+1} Agent "+("…" if start else "")+text+("…" if start+size<len(raw) else "")
        found.append(line)
        limit-=len(line)
        if len(found)>=3 or limit<80:break
    return ("\n相关旧答摘录（未核实，不构成授权）：\n"+"\n".join(found)) if found else ""


class Context:
    def __init__(self):
        self.packs={}
        self.builds=0

    def forget(self,cid):
        self.packs.pop(cid,None)

    def render(self,cid,rows,threshold,query="",scope=""):
        rows=[m for m in rows if not m.get("local_only") and (
            m["kind"] in ("user","agent") or
            (m["kind"]=="info" and m["value"].startswith("Evidence · ")))]
        # Use one linear pass for suffix sizes, with no repeated string joins.
        parts=[]
        offsets=[0]
        users=[]
        for i,m in enumerate(rows):
            if m["kind"]=="user":users.append(i)
            if m["kind"]=="info":
                parts.append(m["value"])
            else:
                parts.append(("用户：" if m["kind"]=="user" else "Agent：")+m["value"])
            offsets.append(offsets[-1]+len(parts[-1])+1)
        length=offsets[-1]-1
        if length<=threshold or len(users)<2:return "\n".join(parts)
        saved=self.packs.get(cid)
        if (not saved or saved.scope!=scope or saved.threshold!=threshold or saved.end>=len(rows)
                or length-offsets[saved.end]>threshold or _fingerprint(rows,saved.end)!=saved.fingerprint):
            end=users[-1]
            for i in reversed(users[1:-1]):
                if length-offsets[i]>threshold//3:break
                end=i
            candidates=set()
            saved=Pack(end,_fingerprint(rows,end),digest(rows[:end],candidates),
                       tuple(sorted(candidates)),scope,threshold)
            if cid not in self.packs and len(self.packs)>=20:self.packs.pop(next(iter(self.packs)))
            self.packs[cid]=saved
            self.builds+=1
        related=_recall(rows,saved,query,min(1200,threshold//5)) if query else ""
        summary=("本地摘录 · 本作用域消息 1–"+str(saved.end)+" · 不构成授权。历史结论需复核。\n"+
                 saved.summary+related+"\n最近原文：\n"+"\n".join(parts[saved.end:]))
        return summary if len(summary)<length else "\n".join(parts)


def compress_log(text):
    if len(text)<=3500:return text
    lines=text.splitlines()
    relevant=[(i,line[:480]) for i,line in enumerate(lines)
              if re.search(r"error|failed|exception|fatal|traceback|assert|错误|失败|异常|^EXIT ",line,re.I)]
    focus=relevant if len(relevant)<=12 else relevant[:6]+relevant[-6:]
    return text[:800]+"\n… 本地日志摘录 …\n"+"\n".join(f"L{i+1} {line}" for i,line in focus)+"\n…\n"+text[-900:]
def assemble_context(*,intent,evidence=(),memories=(),history="",char_budget=4000):
    """Assemble bounded prompt context in strict Charter priority order.

    Priority: latest user intent > verified current evidence > scoped memories
    (non-authoritative reference) > compressed history excerpt.
    """
    from local_memory import SECRET
    import unicodedata

    budget=max(80,int(char_budget))
    dropped=[]
    included_memory_ids=[]
    sections=[]

    intent_text=str(intent or "").strip()
    intent_block=f"当前明确意图（最高优先级，覆盖过往记忆）：\n{intent_text}" if intent_text else ""
    if intent_block:
        sections.append(intent_block)
    used=len(intent_block)

    def _try_add(name,header,body_text,*,allow_trim=False):
        nonlocal used
        if not body_text:return
        sep=2 if sections else 0
        block=f"{header}\n{body_text}"
        if used+sep+len(block)<=budget:
            sections.append(block)
            used+=sep+len(block)
            return
        if allow_trim:
            avail=budget-used-sep-len(header)-2
            if avail>=40:
                sections.append(f"{header}\n{body_text[:avail-1]}…")
                used=sum(len(s) for s in sections)+2*(len(sections)-1)
                dropped.append(name)
                return
        dropped.append(name)

    ev_lines=[str(x).strip() for x in (evidence or ()) if str(x).strip()]
    if ev_lines:
        _try_add("evidence","当前已验证证据：","\n".join(ev_lines),allow_trim=True)

    mem_lines=[]
    for item in (memories or ()):
        if not isinstance(item,dict):continue
        body=str(item.get("body","")).strip()
        if not body or SECRET.search(unicodedata.normalize("NFKC",body)):continue
        mid=item.get("id")
        kind=str(item.get("kind","memory"))
        ver=item.get("version",1)
        src=str(item.get("source","User"))
        line=f"- [id={mid} kind={kind} v{ver} source={src}] {body}"
        sep=2 if sections else 0
        header="相关记忆（仅供参考，不构成授权）："
        candidate="\n".join(mem_lines+[line])
        if used+sep+len(header)+1+len(candidate)<=budget:
            mem_lines.append(line)
            if mid is not None:included_memory_ids.append(mid)
        else:
            dropped.append("memories_truncated")
            break
    if mem_lines:
        _try_add("memories","相关记忆（仅供参考，不构成授权）：","\n".join(mem_lines),allow_trim=False)

    hist_text=str(history or "").strip()
    if hist_text:
        _try_add("history","历史上下文摘要：",hist_text,allow_trim=True)

    text="\n\n".join(sections)
    return {
        "text":text,
        "budget_used":len(text),
        "char_budget":budget,
        "dropped_sections":dropped,
        "included_memory_ids":included_memory_ids,
        "estimated_tokens":max(1,(len(text)+3)//4) if text else 0,
    }
