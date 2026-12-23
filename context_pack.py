"""Local extractive compression of contiguous completed turns."""
from dataclasses import dataclass
import hashlib
import re

CATEGORIES={
    "约束":r"必须|禁止|保留|不要|不得|约束|授权|权限|审批|must|never|do not|approval",
    "关键决策":r"决定|采用|决策|选择|使用|decid|chosen|use ",
    "当前错误":r"错误|失败|异常|traceback|error|exception|failed",
    "未完成事项":r"待办|未完成|剩余|下一步|尚未|todo|pending|remaining|next step",
    "代码事实与版本":r"[\w/-]+\.[A-Za-z0-9]{1,8}\b|sha256|\b(def|class|function|const|commit|version)\b|\x60|版本|接口"
}

def digest(rows):
    sections={k:[] for k in ["用户目标",*CATEGORIES,"已验证结果","历史回复摘录（未核实）"]}
    seen=set()
    for i,m in enumerate(rows):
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
            key=next((k for k,v in CATEGORIES.items() if re.search(v,line,re.I)),None)
            if code:key="代码事实与版本"
            if role=="user" and not sections["用户目标"]:key="用户目标"
            if not key:key="用户目标" if role=="user" else "历史回复摘录（未核实）"
            if key.startswith("历史"):
                line=line[:200]
                if len(sections[key])>=4:continue
            sections[key].append(f"#{i+1} {role} {line}")
    return "\n".join(k+"：\n"+("\n".join(v) if v else "无明确记录") for k,v in sections.items())


@dataclass
class Pack:
    end:int
    fingerprint:str
    summary:str


class Context:
    def __init__(self):
        self.packs={}
        self.builds=0

    def forget(self,cid):
        self.packs.pop(cid,None)

    def render(self,cid,rows,threshold):
        def turns(seq):
            return "\n".join(("用户：" if m["kind"]=="user" else "Agent：")+m["value"]
                             for m in seq if m["kind"] in ("agent","user"))
        text=turns(rows)
        if len(text)<=threshold:return text
        def fingerprint(n):
            return hashlib.sha256(repr([(m["kind"],m["value"]) for m in rows[:n]]).encode()).hexdigest()
        saved=self.packs.get(cid)
        if (not saved or saved.end>len(rows) or fingerprint(saved.end)!=saved.fingerprint
                or len(turns(rows[saved.end:]))>threshold):
            users=[i for i,m in enumerate(rows) if m["kind"]=="user"]
            if len(users)<2:return text
            end=users[-1]
            for i in reversed(users[1:-1]):
                if len(turns(rows[i:]))>threshold//3:break
                end=i
            saved=Pack(end,fingerprint(end),digest(rows[:end]))
            if len(self.packs)>=20:self.packs.pop(next(iter(self.packs)))
            self.packs[cid]=saved
            self.builds+=1
        summary=("本地摘录 · 本作用域消息 1–"+str(saved.end)+" · 不构成授权。历史结论需复核。\n"+
                 saved.summary+"\n最近原文：\n"+turns(rows[saved.end:]))
        return summary if len(summary)<len(text) else text


def compress_log(text):
    if len(text)<=3500:return text
    lines=text.splitlines()
    relevant=[(i,line[:480]) for i,line in enumerate(lines)
              if re.search(r"error|failed|exception|fatal|traceback|assert|错误|失败|异常|^EXIT ",line,re.I)]
    focus=relevant if len(relevant)<=12 else relevant[:6]+relevant[-6:]
    return text[:800]+"\n… 本地日志摘录 …\n"+"\n".join(f"L{i+1} {line}" for i,line in focus)+"\n…\n"+text[-900:]

