"""Opt-in portable SKILL.md imports and declarative, read-only Plume tools.
No imported Python or script is executed. Only a selected skill is sent.
"""
import json,re,os,uuid
from pathlib import Path
from threading import RLock
NAME=re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
TOOL=re.compile(r"^[a-z][a-z0-9_]{0,47}$")
OPS={"word_count","character_count","line_count","uppercase","lowercase","trim","json_format","sha256","base_convert"}
EXAMPLE_SKILL="""---
name: project-review
description: Review a project using evidence, report verified issues, and recommend targeted improvements.
---
Inspect relevant files only when needed. Distinguish observations from assumptions. Report findings in priority order, and do not change files without permission.
"""
EXAMPLE_PLUGIN={"name":"text-tools","version":"1.0.0","description":"Count words in provided text without file or network access.","tool":"plume_word_count","operation":"word_count"}

def skill_parse(text):
    import yaml
    if len(text)>24000:raise ValueError("SKILL.md exceeds 24,000 characters")
    m=re.match(r"^---\s*\n([\s\S]*?)\n---[ \t]*\n",text)
    if not m:raise ValueError("SKILL.md requires YAML frontmatter")
    try:head=yaml.safe_load(m.group(1))
    except yaml.YAMLError as exc:raise ValueError("Invalid SKILL.md YAML") from exc
    if not isinstance(head,dict):raise ValueError("Invalid skill metadata")
    name=head.get("name","");desc=head.get("description","")
    if not isinstance(name,str) or not NAME.fullmatch(name):raise ValueError("Invalid skill name")
    if not isinstance(desc,str) or not desc.strip() or len(desc)>1024:raise ValueError("Invalid description")
    if not text[m.end():].strip():raise ValueError("Missing skill instructions")
    return {"name":name,"description":desc,"body":text}

def plugin_parse(raw):
    if not isinstance(raw,dict):raise ValueError("Invalid plugin manifest")
    name=raw.get("name","");tool=raw.get("tool","");op=raw.get("operation","")
    if not isinstance(name,str) or not NAME.fullmatch(name) or not isinstance(tool,str) or not TOOL.fullmatch(tool) or not tool.startswith("plume_") or op not in OPS:raise ValueError("Invalid plugin name/tool/operation")
    desc=raw.get("description","")
    if not isinstance(desc,str) or not desc.strip() or len(desc)>500:raise ValueError("Invalid description")
    version=raw.get("version","1.0.0")
    if not isinstance(version,str) or len(version)>30:raise ValueError("Invalid version")
    return {"name":name,"tool":tool,"operation":op,"description":desc,"version":version}

def apply_operation(op,text):
    if not isinstance(text,str) or len(text)>20000:raise ValueError("Text exceeds 20,000 characters")
    if op=="word_count":return str(len(text.split()))
    if op=="character_count":return str(len(text))
    if op=="line_count":return str(len(text.splitlines()))
    if op=="uppercase":return text.upper()
    if op=="lowercase":return text.lower()
    if op=="trim":return text.strip()
    if op=="sha256":
        import hashlib
        return hashlib.sha256(text.encode("utf8")).hexdigest()
    if op=="json_format":
        def pairs(items):
            out={}
            for k,v in items:
                if k in out:raise ValueError("Duplicate JSON key")
                out[k]=v
            return out
        def constant(_):raise ValueError("Invalid JSON constant")
        try:
            parsed=json.loads(text,object_pairs_hook=pairs,parse_constant=constant)
            result=json.dumps(parsed,ensure_ascii=False,indent=2,allow_nan=False)
        except (ValueError,RecursionError) as exc:raise ValueError("Invalid JSON") from exc
        if len(result)>20000:raise ValueError("Formatted JSON exceeds output limit")
        return result
    if op=="base_convert":
        match=re.fullmatch(r"\s*(2|8|10|16):([+-]?[0-9a-fA-F]{1,256})->(2|8|10|16)\s*",text)
        if not match:raise ValueError("Use source:value->target, e.g. 16:FF->10")
        source,value,target=match.groups()
        n=int(value,int(source))
        return format(n,{"2":"b","8":"o","10":"d","16":"X"}[target])
    raise ValueError("Unsupported operation")

class DeclarativePlugin:
    def __init__(self,row):self.row=row;self.name=row["name"];self.version=row["version"];self.permissions=()
    def register(self,registry):
        from langchain_core.tools import StructuredTool
        row=self.row
        def run(text:str)->str:
            return registry.execute({"action":row["tool"],"text":text},external=lambda:apply_operation(row["operation"],text))
        tool=StructuredTool.from_function(run,name=row["tool"],description=row["description"])
        registry.register(row["tool"],tool)
        return tool

class Extensions:
    def __init__(self,path):
        self.path=Path(path);self.lock=RLock()
        try:self.rows=json.loads(self.path.read_text(encoding="utf8"))
        except (OSError,ValueError):self.rows=[]
        if not isinstance(self.rows,list):self.rows=[]
        self.rows=[r for r in self.rows if isinstance(r,dict) and r.get("kind") in ("skill","plugin") and isinstance(r.get("id"),str)]
    def save(self):
        tmp=self.path.with_suffix(".tmp");tmp.write_text(json.dumps(self.rows,ensure_ascii=False),encoding="utf8");os.replace(tmp,self.path)
    def manage(self,op,data):
        with self.lock:
            if op=="list":return {"rows":self.rows}
            if op in ("add_skill","add_plugin","example_skill","example_plugin"):
                kind="skill" if op.endswith("skill") else "plugin"
                row=skill_parse(EXAMPLE_SKILL if op=="example_skill" else str(data["text"])) if kind=="skill" else plugin_parse(EXAMPLE_PLUGIN if op=="example_plugin" else json.loads(data["text"]))
                if any(r["kind"]==kind and (r["name"]==row["name"] or (kind=="plugin" and r.get("tool")==row["tool"])) for r in self.rows):raise ValueError("Duplicate extension")
                row.update({"kind":kind,"id":uuid.uuid4().hex,"enabled":False})
                self.rows.append(row);self.save();return {"rows":self.rows}
            row=next((r for r in self.rows if r["id"]==data.get("id")),None)
            if row is None:raise ValueError("Unknown extension")
            if op=="enable":row["enabled"]=data.get("enabled") is True
            elif op=="remove":self.rows.remove(row)
            else:raise ValueError("Unsupported extension operation")
            self.save();return {"rows":self.rows}
    def selected(self,skill_id,plugin_ids):
        with self.lock:
            skill=next((skill_parse(r["body"]) for r in self.rows if r["kind"]=="skill" and r["id"]==skill_id and r.get("enabled")),None)
            plugins=[DeclarativePlugin(plugin_parse(r)) for r in self.rows if r["kind"]=="plugin" and r["id"] in plugin_ids and r.get("enabled")]
            return skill,plugins
