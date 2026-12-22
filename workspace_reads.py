"""Small, closed grammar. Parsed reads NEVER enter PowerShell."""
from dataclasses import dataclass,replace
from pathlib import Path
import re
import stat
import fnmatch

@dataclass(frozen=True)
class Read:
    verb: str
    path: str = "."
    flags: frozenset = frozenset()
    pattern: str = "*"
    limit: int = 0

# Deliberately exclude expansions, separators, comments, escapes and script blocks.
WORD = re.compile(r"""(?:'([\w .:\\/*-]+)'|"([\w .:\\/*-]+)"|([\w.:\\/*-]+))(?=[ \t]|\Z)""")
VERBS = {"get-childitem","get-item","get-location","test-path","get-content"}

def parse(command):
    if not isinstance(command,str) or len(command)>8000:return None
    source=command.strip(" \t")
    args=[]
    while source:
        token=WORD.match(source)
        if not token:return None
        value=next(x for x in token.groups() if x is not None)
        if token.group(3) is None and (not args or value.startswith("-")):return None
        args.append(value)
        source=source[token.end():].lstrip(" \t")
    if not args:return None
    verb=args.pop(0).lower()
    if verb not in VERBS:return None
    if verb=="get-location":return None if args else Read(verb)
    path=pattern=None
    limit=0
    flags=set()
    while args:
        word=args.pop(0)
        switch=word.lower()
        if switch in ("-name","-file","-directory","-force"):
            if verb!="get-childitem" or switch in flags:return None
            flags.add(switch)
        elif switch=="-totalcount":
            if verb!="get-content" or limit or not args or not re.fullmatch("[1-9][0-9]{0,3}",args[0]):return None
            limit=int(args.pop(0))
        elif switch=="-filter":
            if verb!="get-childitem" or pattern is not None or not args:return None
            pattern=args.pop(0)
            if not re.fullmatch(r"[\w.*-]+",pattern) or pattern.startswith("-"):return None
        else:
            if path is not None:return None
            if switch in ("-path","-literalpath") and args:word=args.pop(0)
            if word.startswith(("-","/","\\")) or "*" in word:return None
            path=word
    if {"-file","-directory"}<=flags or (not path and verb!="get-childitem"):return None
    return Read(verb,path or ".",frozenset(flags),pattern or "*",limit)

def checked(root,raw):
    from core import resolve,sensitive
    root=Path(root)
    rel=Path(raw)
    if rel.anchor or any(part in ("..",".") or part.endswith((" ",".")) or ":" in part or
                         Path(part).is_reserved() or sensitive(part) for part in rel.parts):
        raise ValueError("Protected path")
    current=root
    for part in (None,*rel.parts):
        if part:current=current/part
        try:s=current.lstat()
        except FileNotFoundError:continue
        if (stat.S_ISLNK(s.st_mode) or getattr(s,"st_file_attributes",0)&1024 or
                (stat.S_ISREG(s.st_mode) and s.st_nlink>1)):
            raise ValueError("Links are not eligible")
    p=resolve(root,raw,True)
    if current!=p:raise ValueError("Path changed")
    return p

def classify(command,root=None):
    read=parse(command)
    if not read:return None
    if root is None:return read if read.path=="." else None
    try:
        if Path(read.path).is_absolute():
            read=replace(read,path=str(Path(read.path).relative_to(root)))
        checked(root,read.path)
    except (OSError,ValueError,RuntimeError):return None
    return read

def execute(tools,read):
    root=tools.root
    path=checked(root,read.path)
    if read.verb=="get-location":return str(root)
    if read.verb=="test-path":return str(path.exists())
    if read.verb=="get-item":
        meta=path.stat()
        return f"{read.path}  {'Directory' if path.is_dir() else 'File'}  {meta.st_size} bytes  mtime_ns={meta.st_mtime_ns}"
    if read.verb=="get-content":
        return tools.act({"action":"read_file","path":read.path,"end_line":read.limit})
    if not path.is_dir():raise ValueError("Directory required")
    rows=[]
    for child in sorted(path.iterdir(),key=lambda x:x.name.casefold()):
        if not fnmatch.fnmatchcase(child.name.casefold(),read.pattern.casefold()):continue
        try:
            safe=checked(root,str(child.relative_to(root)))
            info=safe.lstat()
        except (OSError,ValueError,RuntimeError):continue
        if "-force" not in read.flags and getattr(info,"st_file_attributes",0)&6:continue
        directory=stat.S_ISDIR(info.st_mode)
        if ("-file" in read.flags and directory) or ("-directory" in read.flags and not directory):continue
        prefix="" if "-name" in read.flags else ("[DIR] " if directory else "[FILE] ")
        rows.append(prefix+safe.name)
        if len(rows)>=150:break
    return "\n".join(rows) or "(空目录)"

def repeatable(command):
    # Only single, literal, side-effect-free invocations may receive a task grant.
    return bool(re.fullmatch(r"""(?:Get-Date|Get-Culture|Get-TimeZone|Get-UICulture|Write-Output[ \t]+(?:'[\w .-]+'|"[\w .-]+"|[\w.]+))""",
                             command,re.ASCII|re.I))
