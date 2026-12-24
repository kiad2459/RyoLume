"""One-time, opt-in separation of older Windows package profiles.

Earlier MSI and portable launchers overrode both channels with RyoLume.
The directory name alone cannot establish whose conversations it contains.
Never merge into an existing profile, follow redirects or transfer grants.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import stat
import sqlite3
import tempfile


def _ordinary(path, *, folder=False):
    info=path.lstat()
    if (getattr(info,"st_file_attributes",0)&stat.FILE_ATTRIBUTE_REPARSE_POINT or
            (not stat.S_ISDIR(info.st_mode) if folder else
             not stat.S_ISREG(info.st_mode) or info.st_nlink!=1)):
        raise ValueError("Untrusted profile path")
    return info


def _stamp(info):
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns


def seed_beta(local, choose):
    """Run under the Beta instance gate. No data bytes read before opt-in."""
    from config_store import CONFIG_VERSION, ConfigStore, normalize_config
    from history_store import ID_RE,normalize_conversation
    base=Path(local)
    if not base.is_absolute() or base.resolve(strict=True)!=base:raise ValueError("Invalid profile parent")
    _ordinary(base,folder=True)
    previous=base/"RyoLume"
    target=base/"RyoLumeBeta"
    if os.path.lexists(target):
        _ordinary(target,folder=True)
        return "existing" if any(target.iterdir()) else "fresh"
    has_old=False
    if os.path.lexists(previous):
        _ordinary(previous,folder=True)
        has_old=os.path.lexists(previous/"settings.json")
    choice=choose() if has_old else "fresh"
    if choice=="cancel":return "cancel"
    if choice not in ("import","fresh"):raise ValueError("Invalid setup choice")
    if choice=="fresh":
        # The normal Bridge will initialize a fresh profile, including any
        # explicitly installed, local theme. No legacy files are read.
        return "fresh"

    remaining=512*1024*1024
    seen={}
    def take(path,limit):
        nonlocal remaining
        _ordinary(previous,folder=True)
        if path.parent!=previous:_ordinary(path.parent,folder=True)
        before=_ordinary(path)
        if path.resolve(strict=True)!=path or before.st_size>min(limit,remaining):
            raise ValueError("Unsafe or oversized import")
        with path.open("rb") as f:
            if _stamp(before)!=_stamp(os.fstat(f.fileno())):raise ValueError("Profile changed")
            data=f.read(before.st_size+1)
        if len(data)!=before.st_size:raise ValueError("Profile changed")
        seen[path]=_stamp(before)
        remaining-=len(data)
        return data

    raw=json.loads(take(previous/"settings.json",4*1024*1024).decode("utf-8-sig"))
    if not isinstance(raw,dict) or raw.get("schema_version",0)>CONFIG_VERSION:
        raise ValueError("Unsupported preferences")
    cfg=normalize_config(raw)
    if "update_channel" not in raw:cfg["update_channel"]="beta"
    with tempfile.TemporaryDirectory(prefix=".ryolume-import-",dir=base) as temp:
        draft=Path(temp)/"profile"
        ConfigStore(draft/"settings.json").save(cfg)
        app=cfg["appearance"]
        assets=[("appearance-images",key,".jpg") for key in set(app["backgrounds"].values())]
        if app["signature_id"]:assets.append(("appearance-signatures",app["signature_id"],".json"))
        for folder,key,ext in assets:
            name=key+ext
            data=take(previous/folder/name,131072 if ext==".json" else 16*1024*1024)
            if hashlib.sha256(data).hexdigest()!=key:raise ValueError("Profile asset changed")
            (draft/folder).mkdir(exist_ok=True)
            (draft/folder/name).write_bytes(data)
        history=previous/"conversations"
        if os.path.lexists(history):
            _ordinary(history,folder=True)
            (draft/"conversations").mkdir()
            for index,path in enumerate(history.glob("*.json")):
                if index>=10000:raise ValueError("Too many conversations")
                if not ID_RE.fullmatch(path.stem):continue
                conv=normalize_conversation(json.loads(take(path,64*1024*1024).decode("utf-8-sig")))
                if conv["id"]!=path.stem:raise ValueError("Invalid conversation")
                (draft/"conversations"/path.name).write_text(json.dumps(conv,ensure_ascii=False),encoding="utf8")
        db=previous/"memory.sqlite3"
        journals=[db.with_name(db.name+suffix) for suffix in ("-wal","-shm","-journal")]
        if os.path.lexists(db):
            if any(os.path.lexists(p) for p in journals):raise ValueError("Close the older application first")
            data=take(db,256*1024*1024)
            if not data.startswith(b"SQLite format 3\0"):raise ValueError("Invalid memory database")
            (draft/db.name).write_bytes(data)
            import contextlib
            with contextlib.closing(sqlite3.connect((draft/db.name).as_uri()+"?mode=ro&immutable=1",uri=True)) as check:
                check.execute("PRAGMA trusted_schema=OFF")
                if check.execute("PRAGMA quick_check(1)").fetchone()!=("ok",):raise ValueError("Damaged memory database")
        if (any(_stamp(_ordinary(p))!=s for p,s in seen.items()) or
                any(os.path.lexists(p) for p in journals)):
            raise ValueError("Close the older application first")
        if os.path.lexists(target):
            raise ValueError("Beta profile appeared during import")
        draft.rename(target)
    return "import"


def windows_profile_setup():
    """One Windows setup question, only for ambiguous legacy installations."""
    import ctypes
    def ask():
        answer=ctypes.windll.user32.MessageBoxW(None,
            "旧版可能与正式版共用本机资料。请先退出旧版。是否复制到独立的 Beta 目录？\n\n"
            "是  复制设置、工作区引用、对话、本地记忆和正在使用的外观。原件保留。"
            "不复制密钥、登录令牌、授权或插件。\n否  从空白配置开始。\n取消  本次退出，稍后再选。\n\n"
            "Copy settings, workspace references, chats, memory and active appearance from the shared profile? "
            "The original stays intact. No credentials, grants or plugins. No starts fresh. Cancel exits.",
            "LumeGlide Beta · 初次设置 / First run",0x123)
        return {6:"import",7:"fresh"}.get(answer,"cancel")
    try:
        return seed_beta(os.environ["LOCALAPPDATA"],ask)
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError,RuntimeError,sqlite3.Error):
        ctypes.windll.user32.MessageBoxW(None,
            "没有导入旧资料。请退出旧版并检查资料完整性和剩余空间。可再次启动后选择独立配置。\n"
            "Import stopped. Close older versions and check profile integrity and disk space. Original files are unchanged.",
            "LumeGlide Beta",0x30)
        return "cancel"
