"""Local, explicitly reviewed task graph for published group text artifacts.

No shell, browser, arbitrary workspace access or additional model calls.
Each output is grounded in a completed specialist reply; verification is a
real deterministic readback and hash, never a model's assertion.
"""
from __future__ import annotations
import hashlib, json, os, re, stat
from copy import deepcopy
from pathlib import Path
from agent_studio import StudioError, _write, _read, _safe_text
from account_access import SECRET_VALUE
from history_store import utc_now

RUN_ID = re.compile(r"^[0-9a-f]{32}$")
MAX_BYTES = 40000
MAX_NODES = 10


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def plan_digest(plan):
    return digest(json.dumps(plan,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf8"))


def _child(parent, name):
    """Only a single internally generated component; never follow links."""
    parent=Path(parent)
    if not parent.is_absolute() or parent.resolve()!=parent or not parent.is_dir():
        raise StudioError("Task storage boundary is not a real directory")
    if parent.is_symlink() or getattr(parent.lstat(),"st_file_attributes",0)&1024:
        raise StudioError("Linked task directory is not permitted")
    if not isinstance(name,str) or not re.fullmatch(r"[a-zA-Z0-9_.-]+",name) or name in (".","..") or name.endswith("."):
        raise StudioError("Invalid task storage name")
    p=parent/name
    try:
        info=p.lstat()
    except FileNotFoundError:
        return p
    if (stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&1024 or
            (stat.S_ISREG(info.st_mode) and info.st_nlink!=1)):
        raise StudioError("Linked task path is not permitted")
    if p.resolve()!=p:raise StudioError("Task path escapes local storage")
    return p


def _run_folder(studio,group_id,run_id,create=False):
    if not isinstance(run_id,str) or not RUN_ID.fullmatch(run_id):raise StudioError("Invalid discussion run")
    group_dir=studio._record("groups",group_id).parent
    base=_child(group_dir,"task-runs")
    if create:base.mkdir(exist_ok=True)
    if not base.exists():return None
    folder=_child(base,run_id)
    if create:folder.mkdir()  # exclusive, never replay an interrupted run
    return folder if folder.exists() else None


def _payload(text):
    if not isinstance(text,str) or not text or SECRET_VALUE.search(text):
        raise StudioError("Unsafe or empty task output")
    raw=text.encode("utf8")
    if len(raw)>MAX_BYTES or any(ord(c)<32 and c not in "\n\r\t" for c in text):
        raise StudioError("Task output exceeds allowed plain text")
    return raw


def build_plan(studio,group_id):
    """Pure preview from the current completed discussion, not a model instruction."""
    with studio._lock:
        if studio._running:raise StudioError("Wait for the active Studio request")
        group=studio.get_group(group_id);rid=group.get("run_id")
        if group["status"]!="discussion_complete" or not isinstance(rid,str) or not RUN_ID.fullmatch(rid):
            raise StudioError("Complete a group discussion before preparing artifacts")
        rows=[m for m in group["messages"] if m.get("run_id")==rid]
        results=[m for m in rows if m.get("phase")=="assigned"]
        synthesis=[m for m in rows if m.get("phase")=="synthesis"]
        if not results or len(results)>4 or len(synthesis)!=1:
            raise StudioError("Discussion evidence is incomplete")
        if len({m["agent_id"] for m in results})!=len(results) or any(m["agent_id"] not in group["members"] or m["agent_id"]==group["manager"] for m in results) or synthesis[0]["agent_id"]!=group["manager"]:
            raise StudioError("Discussion members do not match current group")
        if _run_folder(studio,group_id,rid) is not None:
            raise StudioError("This discussion already has a task-run record; no automatic replay")
        nodes=[]; checks=[]
        for i,m in enumerate(results+synthesis,1):
            is_summary=i>len(results)
            content=_safe_text(m["text"])
            raw=_payload(content)
            filename="coordinator-summary.md" if is_summary else "agent-%02d.md"%i
            write_id="write-%02d"%i; verify_id="verify-%02d"%i
            nodes.append(dict(id=write_id,agent_id=m["agent_id"],agent_name=m["agent_name"],model=m["model"],
                              operation="write_artifact",filename=filename,depends_on=checks[:] if is_summary else [],
                              content=content,bytes=len(raw),sha256=digest(raw)))
            nodes.append(dict(id=verify_id,agent_id="system",agent_name="LumeGlide",model="",
                              operation="verify_artifact",filename=filename,depends_on=[write_id],
                              bytes=len(raw),sha256=digest(raw)))
            checks.append(verify_id)
        if len(nodes)>MAX_NODES:raise StudioError("Too many task nodes")
        plan={"schema":1,"group_id":group_id,"discussion_id":rid,"roster":studio.roster(group_id),
              "scope":"group-owned artifact directory only","nodes":nodes}
        plan["approval_digest"]=plan_digest(plan)
        return plan


def status(studio,group_id):
    """Read metadata only; never execute, repair or silently resume a failed task."""
    with studio._lock:
        g=studio.get_group(group_id);rid=g.get("run_id")
        if not isinstance(rid,str) or not RUN_ID.fullmatch(rid):return None
        folder=_run_folder(studio,group_id,rid)
        if folder is None:return None
        f=_child(folder,"record.json")
        if not f.is_file():return {"state":"interrupted","group_id":group_id,"discussion_id":rid,"nodes":[]}
        rec=_read(f)
        if rec.get("group_id")!=group_id or rec.get("discussion_id")!=rid:
            raise StudioError("Invalid task record identity")
        if rec["state"]=="running" and group_id not in studio._running:
            rec["state"]="interrupted"
        return rec


def execute(studio,group_id,approved_plan):
    """Exact approval, real parallel artifact DAG and independent hash receipts."""
    from studio_scheduler import DAGScheduler, build_plan as scheduler_plan, verify_file_readback
    if not isinstance(approved_plan,dict):raise StudioError("Review exact task graph first")
    with studio._lock:
        expected=build_plan(studio,group_id)
        if expected!=approved_plan:raise StudioError("Task plan changed; review it again")
        rid=expected["discussion_id"]
        folder=_run_folder(studio,group_id,rid,create=True)
        out=_child(folder,"artifacts");out.mkdir()
        scheduler_dir=_child(folder,"scheduler");scheduler_dir.mkdir()
        record_path=_child(folder,"record.json")
        rec={"group_id":group_id,"discussion_id":rid,"state":"running","approval_digest":expected["approval_digest"],
             "started":utc_now(),"output_directory":str(out),"scheduler_workers":2,
             "nodes":[{**{k:v for k,v in n.items() if k!="content"},"state":"pending","evidence":None} for n in expected["nodes"]]}
        import threading
        stop=threading.Event();studio._running.add(group_id);studio._cancel[group_id]=stop
        try:_write(record_path,rec)
        except Exception:
            studio._running.discard(group_id);studio._cancel.pop(group_id,None);raise
    by_id={n["id"]:n for n in expected["nodes"]}
    rows={n["id"]:n for n in rec["nodes"]}
    def persist():
        with studio._lock:_write(record_path,rec)
    def observe(ledger):
        for n in ledger["nodes"]:
            row=rows[n["id"]]
            row["state"]=n["state"]
            row["attempt"]=n["attempt"]
            row["started_at"]=n["started_at"];row["finished_at"]=n["finished_at"]
            if n["error"]:row["error"]=n["error"]
            if n["evidence"]:
                proof=n["evidence"]["proof"]
                row["evidence"]={"path":proof["path"],"bytes":proof["bytes"],"sha256":proof["sha256"],"method":n["evidence"]["method"]}
        rec["scheduler_operations"]=ledger["operations_used"]
        rec["scheduler_state"]=ledger["state"]
        persist()
    def perform(ctx):
        ctx.check_cancelled()
        node=by_id[ctx.node_id]  # server-generated, never a model-provided path
        if ctx.agent_id!=node["agent_id"] or ctx.operation!=node["operation"]:
            raise StudioError("Unexpected scheduler identity")
        target=_child(out,node["filename"])
        if ctx.operation=="write_artifact":
            raw=_payload(node["content"])
            if digest(raw)!=node["sha256"] or len(raw)!=node["bytes"]:raise StudioError("Approved output changed")
            with target.open("xb") as f:
                if os.fstat(f.fileno()).st_nlink!=1:raise StudioError("Unexpected file link")
                f.write(raw);f.flush();os.fsync(f.fileno())
        elif ctx.operation!="verify_artifact":raise StudioError("Unapproved operation")
        return verify_file_readback(out,node["filename"],expected_bytes=node["bytes"],expected_sha256=node["sha256"])
    nodes=[];caps={}
    for n in expected["nodes"]:
        resource="artifact:"+n["filename"].casefold()
        op=n["operation"];caps.setdefault(n["agent_id"],[])
        if op not in caps[n["agent_id"]]:caps[n["agent_id"]].append(op)
        nodes.append(dict(id=n["id"],agent_id=n["agent_id"],operation=op,depends_on=n["depends_on"],
                          reads=[resource] if op=="verify_artifact" else [],
                          writes=[resource] if op=="write_artifact" else [],payload={},
                          expected_evidence_type="artifact_readback"))
    # The internal scheduler plan is derived only after exact user review; no extra capabilities are granted.
    dag=scheduler_plan(plan_id=rid,nodes=nodes,max_workers=2,max_nodes=MAX_NODES,
                      max_operations=len(nodes),capabilities=caps,scope="group-owned artifacts only")
    try:
        ledger=DAGScheduler({"write_artifact":perform,"verify_artifact":perform}).run(
            dag,base_dir=scheduler_dir,run_id="execution",cancel_event=stop,on_update=observe)
        rec["state"]=ledger["state"]
        # Verify completed artifacts again at the overall transaction boundary.
        # A valid early receipt is not a promise that an external edit cannot alter bytes.
        if rec["state"]=="verified":
            for n in expected["nodes"]:
                if n["operation"]=="verify_artifact":
                    try:verify_file_readback(out,n["filename"],expected_bytes=n["bytes"],expected_sha256=n["sha256"])
                    except Exception:
                        rows[n["id"]]["state"]="failed";rows[n["id"]]["error"]="Final artifact readback changed"
                        rec["state"]="failed"
    except Exception:
        rec["state"]="cancelled" if stop.is_set() else "failed"
        for row in rec["nodes"]:
            if row["state"]=="running":row["state"]="interrupted"
            elif row["state"]=="pending":row["state"]="blocked"
    finally:
        rec["finished"]=utc_now()
        try:persist()
        finally:
            with studio._lock:
                studio._running.discard(group_id);studio._cancel.pop(group_id,None)
    return deepcopy(rec)
