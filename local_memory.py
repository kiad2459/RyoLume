"""Explicit human-authored memory. No model write interface or remote index."""
from contextlib import closing,contextmanager
from datetime import datetime,timezone
import json
import math
import re
import sqlite3
import time
import unicodedata

SECRET = re.compile(r"(?i)api[ _-]?key|password|passphrase|access[_ -]?token|private[ _-]?key|"
                    r"authorization\s*:|bearer\s+\S+|(?:secret|token|pwd)\s*[:=]|密码|密钥|令牌|口令|"
                    r"(?:sk-|gh[pousr]_|github_pat_|AKIA|xox[baprs]-)\S+|://[^/\s]+:[^/\s]+@|"
                    r"\b[a-z0-9_+/=-]{32,}\b")
DEFAULTS=dict(enabled=False,threshold=12000,vector=False,price_in=None,price_out=None,max_usd=0)

def clean(value,limit):
    if not isinstance(value,str):raise ValueError("Text required")
    value=value.strip()
    if not 0<len(value)<=limit or SECRET.search(unicodedata.normalize("NFKC",value)) or any(unicodedata.category(c)=="Cf" for c in value):
        raise ValueError("空值、超长或疑似秘密，拒绝保存 / Invalid or sensitive entry")
    return value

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
                updated REAL NOT NULL,expires REAL NOT NULL,active INTEGER NOT NULL);
              CREATE INDEX IF NOT EXISTS by_scope ON notes(scope,cid,active);
              CREATE TABLE IF NOT EXISTS terms(
                word TEXT NOT NULL,nid INTEGER REFERENCES notes(id) ON DELETE CASCADE,
                PRIMARY KEY(word,nid));
            """)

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

    def manage(self,op,scope,cid,d):
        with self.db() as db:
            if op=="settings":
                cfg=settings({**self.config(scope),**d})
                db.execute("INSERT OR REPLACE INTO options VALUES(?,?)",(scope,json.dumps(cfg)))
            elif op=="save":
                # Serialize duplicate detection and insertion against concurrent saves.
                db.execute("BEGIN IMMEDIATE")
                kind=d["kind"]
                if kind not in ("project","preference","session"):raise ValueError("Unknown scope")
                if kind=="session" and not cid:raise ValueError("Conversation required")
                body=clean(d["body"],600)
                tags=clean(d["tags"],120)
                source=clean(d.get("source","User"),160)
                if not terms(tags):raise ValueError("Keyword required")
                expires=float(d.get("expires") or 0)
                if not 0<=expires<=253402300799:raise ValueError("Invalid expiration")
                vals=(scope,cid if kind=="session" else "",kind,body,tags,source,time.time(),expires,int(d.get("active",True) is True))
                nid=d.get("id")
                if nid:
                    r=db.execute("""UPDATE notes SET scope=?,cid=?,kind=?,body=?,tags=?,source=?,updated=?,expires=?,active=?
                        WHERE id=? AND scope=? AND (cid='' OR cid=?) AND updated=?""",
                        (*vals,nid,scope,cid,d.get("updated")))
                    if not r.rowcount:raise ValueError("Stale or unavailable entry")
                    db.execute("DELETE FROM terms WHERE nid=?",(nid,))
                else:
                    existing=db.execute("""SELECT id FROM notes WHERE scope=? AND cid=? AND kind=? AND
                        body=? AND tags=? AND source=? AND expires=? AND active=? ORDER BY id LIMIT 1""",
                        (*vals[:6],vals[7],vals[8])).fetchone()
                    if existing:
                        nid=existing["id"]
                    else:
                        nid=db.execute("INSERT INTO notes VALUES(NULL,?,?,?,?,?,?,?,?,?)",vals).lastrowid
                db.executemany("INSERT OR IGNORE INTO terms VALUES(?,?)",[(t,nid) for t in sorted(terms(tags))])
            elif op=="delete":
                db.execute("DELETE FROM notes WHERE id=? AND scope=? AND (cid='' OR cid=?)",(d["id"],scope,cid))
            elif op!="list":raise ValueError("Unknown operation")
            rows=[dict(r) for r in db.execute("""SELECT id,kind,body,tags,source,updated,expires,active FROM notes
                WHERE scope=? AND (cid='' OR cid=?) ORDER BY updated DESC""",(scope,cid))]
        return dict(ok=True,entries=rows,settings=self.config(scope))

    def retrieve(self,scope,cid,query):
        cfg=self.config(scope)
        words=sorted(terms(query))[:400]
        if not cfg["enabled"] or not words:return []
        with self.db() as db:
            rows=db.execute("""SELECT n.*,count(*) AS hits FROM terms t JOIN notes n ON n.id=t.nid
                WHERE scope=? AND (cid='' OR cid=?) AND active=1 AND (expires=0 OR expires>?)
                AND t.word IN ("""+",".join("?" for _ in words)+""")
                GROUP BY n.id ORDER BY hits DESC, updated DESC LIMIT 64""",(scope,cid,time.time(),*words)).fetchall()
        eligible=[]
        for row in rows:
            tags=re.split(r"[,，\s;；]+",row["tags"].casefold())
            if not any(t and (t in query.casefold() if re.search('[一-鿿]',t)
                               else re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',query.casefold())) for t in tags):continue
            score=row["hits"]
            if cfg["vector"]:
                # Optional binary term vectors; deterministic cosine, no network.
                score/=math.sqrt(len(words)*len(terms(row["tags"])))
            eligible.append((score,row))
        eligible.sort(key=lambda x:-x[0])
        result=[]
        seen=set()
        for _,r in eligible:
            # Preserve separate saved records, but never send identical text twice.
            body=unicodedata.normalize("NFC",r["body"])
            if body in seen:continue
            seen.add(body)
            result.append(dict(id=r["id"],body=r["body"],source=r["source"],updated=r["updated"]))
            if len(result)==3:break
        return result

