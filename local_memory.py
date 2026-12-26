"""Explicit human-authored memory. No model write interface or remote index."""
from contextlib import closing,contextmanager
from datetime import datetime,timezone
import json
import math
import os
import re
import sqlite3
import time
import unicodedata

SECRET = re.compile(r"(?i)api[ _-]?key|password|passphrase|access[_ -]?token|private[ _-]?key|"
                    r"authorization\s*:|bearer\s+\S+|(?:secret|token|pwd)\s*[:=]|密码|密钥|令牌|口令|"
                    r"(?:sk-|gh[pousr]_|github_pat_|AKIA|xox[baprs]-)\S+|://[^/\s]+:[^/\s]+@|"
                    r"\b[a-z0-9_+/=-]{32,}\b")
DEFAULTS=dict(enabled=False,threshold=12000,vector=False,price_in=None,price_out=None,max_usd=0)
VALID_KINDS=("project","preference","session","task","workspace")
KIND_PRIORITY={"task":4,"session":3,"workspace":2,"project":2,"preference":1}

def clean(value,limit):
    if not isinstance(value,str):raise ValueError("Text required")
    value=value.strip()
    if not 0<len(value)<=limit or SECRET.search(unicodedata.normalize("NFKC",value)) or any(unicodedata.category(c)=="Cf" for c in value):
        raise ValueError("空值、超长或疑似秘密，拒绝保存 / Invalid or sensitive entry")
    return value

def _clean_optional(value,limit):
    if value in (None,""):return ""
    return clean(str(value),limit)

def _norm_workspace(value):
    text=_clean_optional(value,1000)
    if not text:return ""
    try:return os.path.normcase(os.path.abspath(text))
    except (OSError,ValueError):return text

def _norm_body(value):
    return re.sub(r"\s+"," ",unicodedata.normalize("NFKC",str(value)).strip())

def terms(text):
    text=text.casefold()
    return set(re.findall(r"(?=([一-鿿]{2}))",text))|set(re.findall(r"[a-z0-9_]{2,}",text))

def settings(raw):
    result=dict(DEFAULTS)
    for k in ("enabled","vector"):result[k]=raw.get(k) is True
    result["threshold"]=min(100000,max(1000,int(raw.get("threshold",12000))))
    for k in ("price_in","price_out","max_usd"):
        if raw.get(k) not in ("",None):
            n=float(raw[k])
            if not math.isfinite(n) or not 0<=n<=1000000:raise ValueError("Invalid USD")
            result[k]=n
    if result["max_usd"] and any(result[k] is None for k in ("price_in","price_out")):
        raise ValueError("请填写输入与输出单价 / Both prices required")
    return result


class Memory:
    def __init__(self,path):
        self.path=path
        with self.db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS options(scope TEXT PRIMARY KEY, data TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS notes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT NOT NULL,cid TEXT NOT NULL,
                kind TEXT NOT NULL,body TEXT NOT NULL,tags TEXT NOT NULL,source TEXT NOT NULL,
                updated REAL NOT NULL,expires REAL NOT NULL,active INTEGER NOT NULL,
                task_id TEXT NOT NULL DEFAULT '',workspace TEXT NOT NULL DEFAULT '',
                version INTEGER NOT NULL DEFAULT 1,created REAL NOT NULL DEFAULT 0);
              CREATE INDEX IF NOT EXISTS by_scope ON notes(scope,cid,active);
              CREATE TABLE IF NOT EXISTS terms(
                word TEXT NOT NULL,nid INTEGER REFERENCES notes(id) ON DELETE CASCADE,
                PRIMARY KEY(word,nid));
            """)
            cols={r["name"] for r in db.execute("PRAGMA table_info(notes)").fetchall()}
            if "task_id" not in cols:
                db.execute("ALTER TABLE notes ADD COLUMN task_id TEXT NOT NULL DEFAULT ''")
            if "workspace" not in cols:
                db.execute("ALTER TABLE notes ADD COLUMN workspace TEXT NOT NULL DEFAULT ''")
            if "version" not in cols:
                db.execute("ALTER TABLE notes ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
            if "created" not in cols:
                db.execute("ALTER TABLE notes ADD COLUMN created REAL NOT NULL DEFAULT 0")
            db.execute("CREATE INDEX IF NOT EXISTS by_scope_task ON notes(scope,task_id,active)")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=5)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:yield db

    def config(self,scope):
        with self.db() as db:
            row=db.execute("SELECT data FROM options WHERE scope=?",(scope,)).fetchone()
            return json.loads(row[0]) if row else dict(DEFAULTS)

    def clear(self,erase):
        with self.db() as db:
            if erase:db.execute("DELETE FROM notes")
            for k,raw in db.execute("SELECT scope,data FROM options").fetchall():
                cfg=json.loads(raw)
                cfg["enabled"]=False
                db.execute("UPDATE options SET data=? WHERE scope=?",(json.dumps(cfg),k))

    def purge_session(self,cid):
        with self.db() as db:db.execute("DELETE FROM notes WHERE cid=?",(cid,))

    def purge_task(self,task_id,scope=None):
        tid=_clean_optional(task_id,80)
        if not tid:return 0
        with self.db() as db:
            if scope:
                return db.execute("DELETE FROM notes WHERE scope=? AND kind='task' AND task_id=?",(scope,tid)).rowcount
            return db.execute("DELETE FROM notes WHERE kind='task' AND task_id=?",(tid,)).rowcount

    def purge_expired(self,scope=None,now=None):
        return self.prune_expired(scope=scope,now=now)

    def prune_expired(self,scope=None,now=None):
        ts=time.time() if now is None else float(now)
        with self.db() as db:
            if scope:
                return db.execute("DELETE FROM notes WHERE scope=? AND expires>0 AND expires<=?",(scope,ts)).rowcount
            return db.execute("DELETE FROM notes WHERE expires>0 AND expires<=?",(ts,)).rowcount

    def manage(self,op,scope,cid,d):
        with self.db() as db:
            if op=="settings":
                cfg=settings({**self.config(scope),**d})
                db.execute("INSERT OR REPLACE INTO options VALUES(?,?)",(scope,json.dumps(cfg)))
            elif op=="save":
                # Serialize duplicate detection and insertion against concurrent saves.
                db.execute("BEGIN IMMEDIATE")
                kind=d["kind"]
                if kind not in VALID_KINDS:raise ValueError("Unknown scope")
                if kind=="session" and not cid:raise ValueError("Conversation required")
                task_id=_clean_optional(d.get("task_id"),80) if kind=="task" else ""
                if kind=="task" and not task_id:raise ValueError("Task ID required")
                if kind=="task" and not cid:raise ValueError("Conversation ID required for task memory")
                if kind in ("preference","project","workspace") and (
                    d.get("verified") is False or str(d.get("step_state","")).lower() in ("failed","paused","cancelled","running")
                ):
                    raise ValueError("Unverified or failed step cannot write long-term memory")
                workspace=_norm_workspace(d.get("workspace")) if kind in ("workspace","task") else ""
                body=clean(d["body"],600)
                tags=clean(d["tags"],120)
                source=clean(d.get("source","User"),160)
                if not terms(tags):raise ValueError("Keyword required")
                expires=float(d.get("expires") or 0)
                if not 0<=expires<=253402300799:raise ValueError("Invalid expiration")
                now_ts=time.time()
                stored_cid=cid if kind in ("session","task") else ""
                active=int(d.get("active",True) in (True,1))
                nid=d.get("id")
                if nid:
                    r=db.execute("""UPDATE notes
                        SET scope=?,cid=?,kind=?,body=?,tags=?,source=?,updated=?,expires=?,active=?,
                            task_id=?,workspace=?,version=version+1
                        WHERE id=? AND scope=? AND (cid='' OR cid=?) AND updated=?""",
                        (scope,stored_cid,kind,body,tags,source,now_ts,expires,active,
                         task_id,workspace,nid,scope,cid,d.get("updated")))
                    if not r.rowcount:raise ValueError("Stale or unavailable entry")
                    db.execute("DELETE FROM terms WHERE nid=?",(nid,))
                else:
                    norm_target=_norm_body(body)
                    candidates=db.execute("""SELECT id,body,tags,source,expires,active FROM notes
                        WHERE scope=? AND cid=? AND kind=? AND task_id=? AND workspace=?
                        ORDER BY id""",
                        (scope,stored_cid,kind,task_id,workspace)).fetchall()
                    existing=next((row for row in candidates if _norm_body(row["body"])==norm_target),None)
                    if existing:
                        nid=existing["id"]
                        if (existing["tags"],existing["source"],existing["expires"],existing["active"])!=(tags,source,expires,active):
                            merged_tags=[]
                            for part in re.split(r"[,，\s;；]+",f"{existing['tags']},{tags}"):
                                p_clean=part.strip()
                                if p_clean and p_clean.casefold() not in {x.casefold() for x in merged_tags}:
                                    merged_tags.append(p_clean)
                            tags_final=",".join(merged_tags)[:120]
                            db.execute("""UPDATE notes SET tags=?,source=?,updated=?,expires=?,active=?,version=version+1
                                WHERE id=?""",(tags_final,source,now_ts,expires,active,nid))
                            db.execute("DELETE FROM terms WHERE nid=?",(nid,))
                            tags=tags_final
                    else:
                        nid=db.execute(
                            "INSERT INTO notes(scope,cid,kind,body,tags,source,updated,expires,active,task_id,workspace,version,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (scope,stored_cid,kind,body,tags,source,now_ts,expires,active,task_id,workspace,1,now_ts)
                        ).lastrowid
                db.executemany("INSERT OR IGNORE INTO terms VALUES(?,?)",[(t,nid) for t in sorted(terms(tags))])
            elif op=="delete":
                db.execute("DELETE FROM notes WHERE id=? AND scope=? AND (cid='' OR cid=?)",(d["id"],scope,cid))
            elif op=="purge_task":
                tid=_clean_optional(d.get("task_id"),80)
                if not tid:raise ValueError("Task ID required")
                db.execute("DELETE FROM notes WHERE scope=? AND kind='task' AND task_id=?",(scope,tid))
            elif op!="list":raise ValueError("Unknown operation")
            rows=[dict(r) for r in db.execute("""SELECT id,kind,body,tags,source,updated,expires,active,version,task_id,workspace,created FROM notes
                WHERE scope=? AND (cid='' OR cid=?) ORDER BY updated DESC""",(scope,cid))]
        return dict(ok=True,entries=rows,settings=self.config(scope))

    def retrieve(self,scope,cid,query,*,task_id="",workspace="",kinds=None,allowed_kinds=None,max_items=3,max_chars=None,include_meta=False,now=None):
        cfg=self.config(scope)
        words=sorted(terms(query))[:400]
        if not cfg["enabled"] or not words:return []
        ts=time.time() if now is None else float(now)
        norm_ws=_norm_workspace(workspace) if workspace else ""
        wanted_tid=_clean_optional(task_id,80) if task_id else ""
        eff_kinds=kinds if kinds is not None else allowed_kinds
        allowed=set(eff_kinds) if eff_kinds is not None else None
        if allowed is not None and not allowed:return []
        clauses=[
            "n.scope=?",
            "n.active=1",
            "(n.expires=0 OR n.expires>?)",
            "((n.kind IN ('session','task') AND n.cid=? AND ?!='') OR (n.kind NOT IN ('session','task') AND (n.cid='' OR n.cid=?)))",
            "(n.kind!='task' OR (n.task_id=? AND ?!='') )",
            "(n.workspace='' OR (n.workspace=? AND ?!='') )",
        ]
        params=[scope,ts,cid,cid,cid,wanted_tid,wanted_tid,norm_ws,norm_ws]
        if allowed is not None:
            sorted_kinds=sorted(allowed)
            clauses.append("n.kind IN ("+",".join("?" for _ in sorted_kinds)+")")
            params.extend(sorted_kinds)
        clauses.append("t.word IN ("+",".join("?" for _ in words)+")")
        params.extend(words)
        sql=("SELECT n.*,count(*) AS hits FROM terms t JOIN notes n ON n.id=t.nid WHERE "
             +" AND ".join(clauses)+" GROUP BY n.id ORDER BY hits DESC, updated DESC LIMIT 64")
        with self.db() as db:
            rows=db.execute(sql,params).fetchall()
        eligible=[]
        qfold=query.casefold()
        for row in rows:
            kind=row["kind"]
            if allowed is not None and kind not in allowed:continue
            if kind=="task" and (not wanted_tid or row["task_id"]!=wanted_tid):continue
            if kind=="session" and (not cid or row["cid"]!=cid):continue
            row_ws=row["workspace"] or ""
            if row_ws and (not norm_ws or row_ws!=norm_ws):continue
            tags=re.split(r"[,，\s;；]+",row["tags"].casefold())
            if not any(t and (t in qfold if re.search('[一-鿿]',t)
                               else re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',qfold)) for t in tags):continue
            score=row["hits"]
            if cfg["vector"]:
                # Optional binary term vectors; deterministic cosine, no network.
                score/=math.sqrt(len(words)*len(terms(row["tags"])))
            eligible.append((score,KIND_PRIORITY.get(kind,0),row["updated"],row))
        eligible.sort(key=lambda x:(-x[0],-x[1],-x[2]))
        result=[]
        seen=set()
        used_chars=0
        cap=max(1,int(max_items))
        for _,_,_,r in eligible:
            # Preserve separate saved records, but never send identical text twice.
            body_key=_norm_body(r["body"])
            if body_key in seen:continue
            body=r["body"]
            if max_chars is not None:
                remaining=int(max_chars)-used_chars
                if remaining<=0:break
                if len(body)>remaining:
                    if result:continue
                    body=body[:remaining]
                used_chars+=len(body)
            seen.add(body_key)
            item=dict(id=r["id"],body=body,source=r["source"],updated=r["updated"])
            if include_meta:
                item.update(kind=r["kind"],version=r["version"],task_id=r["task_id"],
                            workspace=r["workspace"],expires=r["expires"],created=r["created"])
            result.append(item)
            if len(result)>=cap:break
        return result
