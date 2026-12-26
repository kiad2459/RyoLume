"""Local deterministic operations. No interpreter execution or network."""
import difflib
import hashlib
import json
from pathlib import Path
import re

from core import Tools,read_snapshot
from workspace_reads import checked
from local_memory import SECRET


def inspect_files(root,op,paths,query):
    if not 1<=len(paths)<=12:raise ValueError("1–12 paths")
    if op=="compare" and len(paths)!=2:raise ValueError("Two files required")
    root=Path(root).resolve(strict=True)
    reader=Tools(root,lambda *_:False,lambda *_:None)
    results=[]
    for name in dict.fromkeys(paths):
        p=checked(root,name)
        if p.is_dir():
            if op!="find":raise ValueError("File required")
            listing=reader.act(dict(action="list_files",path=name))
            results.append("\n".join(l for l in listing.splitlines() if query.casefold() in l.casefold()))
            continue
        raw=read_snapshot(root,name).data
        text=raw.decode("utf-8-sig")
        from account_access import SECRET_VALUE
        if SECRET_VALUE.search(text):raise ValueError("访问拒绝：文件可能包含凭据。")
        if op=="compare":
            results.append(text)
            continue
        if op=="compile":
            compile(text,name,"exec")
            value="Python syntax OK"
        elif op=="stats":
            value=f"{len(raw)} bytes · {len(text.splitlines())} lines · {len(text.split())} words"
        elif op=="find":
            lines=text.splitlines()
            selected=set()
            for i,line in enumerate(lines):
                if (query.casefold() in line.casefold() if query else re.match(r"^\s*(async\s+)?(def|class|function|const|interface)\s",line)):
                    selected.update(range(max(0,i-1),min(len(lines),i+2)))
                if len(selected)>=120:break
            value="\n".join(f"{j+1}  {lines[j][:480]}" for j in sorted(selected))
        else:raise ValueError("Unknown operation")
        results.append(name+" · sha256 "+hashlib.sha256(raw).hexdigest()[:16]+"\n"+value)
    if op=="compare":
        if len(results)!=2:raise ValueError("Choose distinct files")
        return "\n".join(difflib.unified_diff(*(v.splitlines() for v in results),*paths,lineterm=""))[:48000] or "Identical"
    return "\n\n".join(results)[:48000] or "No matches"


def archive(directory,cid,task_id,stream,status,key):
    directory=directory/cid
    directory.mkdir(parents=True,exist_ok=True)
    name=task_id+"-"+str(len(list(directory.glob(task_id+"-*.txt")))+1)+".txt"
    raw=stream.read(8*1024*1024+1)
    oversized=len(raw)>8*1024*1024
    text=raw.decode("utf8","replace")
    if key:text=text.replace(key,"[redacted]")
    safe="\n".join("[redacted]" if SECRET.search(line) else line for line in text.splitlines())
    if oversized:
        return "",status+"\n[日志超过 8 MiB，仅保留前段摘录]\n"+safe[:3000]
    full=status+"\n"+safe
    (directory/name).write_text(full,encoding="utf8")
    return name,full


_BINARY_EDIT_SUFFIXES = frozenset({".xlsx", ".docx", ".xlsm", ".docm", ".pdf", ".png", ".jpg", ".jpeg", ".webp"})
_SKIP_REPO_DIRS = frozenset({".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build", ".mypy_cache", ".pytest_cache"})


def _closest_line_hints(text: str, needle: str, max_hints: int = 3) -> list[dict]:
    lines = re.split(r"\r\n|\n|\r", text)
    first_line = next((ln.strip() for ln in re.split(r"\r\n|\n|\r", needle) if ln.strip()), "").strip()
    if not first_line:
        return []
    scored = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s:
            continue
        ratio = difflib.SequenceMatcher(None, first_line[:160], s[:160]).ratio()
        if ratio >= 0.35 or first_line[:32].casefold() in s.casefold():
            scored.append((ratio, idx, ln[:160]))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [{"line": idx, "score": round(r, 2), "snippet": sn} for r, idx, sn in scored[:max_hints]]


def edit_text_file(
    root,
    path: str,
    old_text: str,
    new_text: str,
    *,
    expected_occurrences: int = 1,
    permission=None,
    approve=None,
    stopped=None,
    log=None,
    receipt=None,
    evidence=None,
    read_cache=None,
    executor=None,
) -> str:
    """Atomic, unique-match local text edit reusing workspace security, approval, anti-drift, and receipts."""
    import os
    import secrets
    from core import MAX_FILE
    if not isinstance(path, str) or not path.strip():
        raise ValueError("路径无效")
    if not isinstance(old_text, str) or not old_text:
        raise ValueError("old_text 不能为空")
    if not isinstance(new_text, str):
        raise ValueError("new_text 必须是字符串")
    if isinstance(expected_occurrences, bool) or not isinstance(expected_occurrences, int) or expected_occurrences < 1:
        raise ValueError("expected_occurrences 必须是正整数")

    root = Path(root).resolve()
    p = checked(root, path)
    if p.suffix.lower() in _BINARY_EDIT_SUFFIXES:
        raise ValueError("二进制格式不能用文本工具编辑，请使用正确的文档工具")
    if not p.exists() or not p.is_file():
        raise ValueError("目标文件不存在或不是普通文件")
    if p.stat().st_size > MAX_FILE:
        raise ValueError("目标文件超过上限")

    original = p.read_bytes()
    has_bom = original.startswith(b"\xef\xbb\xbf")
    body_bytes = original[3:] if has_bom else original
    try:
        prev = body_bytes.decode("utf-8")
    except UnicodeError as exc:
        raise ValueError("文件不是 UTF-8 文本") from exc

    file_eol = "\r\n" if "\r\n" in prev else "\n"
    target_old = old_text
    target_new = new_text
    count = prev.count(target_old)
    if count == 0 and file_eol == "\r\n" and "\r\n" not in old_text and "\n" in old_text:
        alt_old = old_text.replace("\n", "\r\n")
        alt_count = prev.count(alt_old)
        if alt_count > 0:
            target_old = alt_old
            target_new = new_text.replace("\r\n", "\n").replace("\n", "\r\n")
            count = alt_count

    if count != expected_occurrences:
        hints = _closest_line_hints(prev, old_text)
        detail = {
            "error": "match_count_mismatch",
            "path": path,
            "expectedOccurrences": expected_occurrences,
            "actualOccurrences": count,
            "closestLines": hints,
            "hint": "请提供更精确且唯一的上下文片段，或先用 read_file/outline_file 确认行内容后再编辑。",
        }
        return "操作失败：匹配次数不符，已拒绝写入（0 局部污染）。" + json.dumps(detail, ensure_ascii=False)

    if target_old == target_new:
        return "文件内容没有变化"

    first_pos = prev.find(target_old)
    start_line = prev[:first_pos].count("\n") + 1
    end_line = start_line + max(target_old.count("\n"), target_new.count("\n"))
    updated = prev.replace(target_old, target_new, expected_occurrences)
    expected = (b"\xef\xbb\xbf" if has_bom else b"") + updated.encode("utf-8")
    if len(expected) > MAX_FILE:
        raise ValueError("写入超过上限")

    diff_lines = list(difflib.unified_diff(
        prev.splitlines(True),
        updated.splitlines(True),
        fromfile="before/" + path,
        tofile="after/" + path,
        n=2,
    ))
    diff = "".join(diff_lines)

    action = {"action": "edit_file", "path": path}
    if permission is not None and permission.needs_approval(action):
        if not callable(approve) or not approve("文件修改", str(p) + "\n\n" + (diff or "(空修改)")):
            if executor is not None:
                executor.file_denied = True
            return "用户拒绝修改；不要绕过"
    elif callable(log):
        log("受信任工作区：自动批准局部文本编辑 " + path)

    if callable(stopped) and stopped():
        return "已停止"

    p = checked(root, path)
    now = p.read_bytes() if p.exists() and p.stat().st_size <= MAX_FILE else None
    if now != original:
        return "预览后文件发生变化，拒绝覆盖"

    tmp = p.parent / f".{p.name}.{os.getpid()}.{secrets.token_hex(6)}.tmp"
    try:
        with open(tmp, "wb") as out:
            out.write(expected)
            out.flush()
            try:
                os.fsync(out.fileno())
            except OSError:
                pass
        p = checked(root, path)
        if not p.exists() or p.read_bytes() != original:
            return "预览后文件发生变化，拒绝覆盖"
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass

    if checked(root, path).read_bytes() != expected:
        raise OSError("写入后回读不一致")

    digest = hashlib.sha256(expected).hexdigest()
    if callable(receipt) and executor is not None:
        from task_files import text_receipt
        text_receipt(executor, p, expected, digest)
    if callable(evidence):
        evidence(f"{path} edited L{start_line}-{end_line} sha256 {digest}")
    if read_cache is not None:
        read_cache.invalidate(p.relative_to(Path(root).resolve()).as_posix())

    compact_diff = diff[:600] + ("\n...[diff truncated]" if len(diff) > 600 else "")
    return f"已编辑 {path} (L{start_line}-{end_line}, replacements={expected_occurrences}, sha256={digest[:12]})\n{compact_diff}"


def _py_signature(node) -> str:
    import ast
    args = node.args
    parts = [a.arg for a in getattr(args, "posonlyargs", ())]
    if parts:
        parts.append("/")
    parts.extend(a.arg for a in args.args)
    if args.vararg:
        parts.append("*" + args.vararg.arg)
    elif args.kwonlyargs:
        parts.append("*")
    parts.extend(a.arg for a in args.kwonlyargs)
    if args.kwarg:
        parts.append("**" + args.kwarg.arg)
    return "(" + ", ".join(parts[:12]) + (", ..." if len(parts) > 12 else "") + ")"


def outline_file(root, path: str, *, max_symbols: int = 200) -> str:
    """Return a compact, pure-stdlib AST/regex structural outline for one workspace file."""
    import ast
    import json
    root = Path(root).resolve()
    p = checked(root, path)
    if not p.is_file():
        raise ValueError("需要普通文件")
    snap = read_snapshot(root, path)
    text = snap.data.decode("utf-8-sig")
    from account_access import SECRET_VALUE
    if SECRET_VALUE.search(text):
        return "访问拒绝：文件可能包含凭据。"
    lines = re.split(r"\r\n|\n|\r", text)
    if lines and lines[-1] == "" and text.endswith(("\n", "\r")):
        lines.pop()
    total_lines = len(lines)
    suffix = p.suffix.lower()
    symbols = []
    lang = "text"

    if suffix == ".py":
        lang = "python"
        try:
            tree = ast.parse(text, filename=path)
            def visit(body, prefix=""):
                for node in body:
                    if len(symbols) >= max_symbols:
                        return
                    if isinstance(node, ast.ClassDef):
                        name = f"{prefix}{node.name}"
                        symbols.append({
                            "kind": "class",
                            "name": name,
                            "startLine": node.lineno,
                            "endLine": getattr(node, "end_lineno", node.lineno),
                        })
                        visit(node.body, prefix=name + ".")
                    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        kind = "async_method" if prefix and isinstance(node, ast.AsyncFunctionDef) else (
                            "method" if prefix else ("async_function" if isinstance(node, ast.AsyncFunctionDef) else "function")
                        )
                        symbols.append({
                            "kind": kind,
                            "name": f"{prefix}{node.name}",
                            "signature": _py_signature(node),
                            "startLine": node.lineno,
                            "endLine": getattr(node, "end_lineno", node.lineno),
                        })
            visit(tree.body)
        except SyntaxError:
            for i, ln in enumerate(lines, 1):
                m = re.match(r"^\s*(async\s+)?(def|class)\s+([A-Za-z_][\w]*)", ln)
                if m:
                    symbols.append({"kind": m.group(2), "name": m.group(3), "startLine": i, "endLine": i})
                    if len(symbols) >= max_symbols:
                        break
    elif suffix in (".md", ".markdown"):
        lang = "markdown"
        for i, ln in enumerate(lines, 1):
            m = re.match(r"^(#{1,6})\s+(.+)$", ln)
            if m:
                symbols.append({"kind": f"h{len(m.group(1))}", "name": m.group(2).strip()[:120], "startLine": i, "endLine": i})
                if len(symbols) >= max_symbols:
                    break
    elif suffix == ".json":
        lang = "json"
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                for k, v in list(obj.items())[:max_symbols]:
                    symbols.append({"kind": "key", "name": str(k), "valueType": type(v).__name__})
        except ValueError:
            pass
    else:
        lang = suffix.lstrip(".") or "text"
        for i, ln in enumerate(lines, 1):
            m = re.match(r"^\s*(?:export\s+)?(?:async\s+)?(class|function|interface|type|const|let|def)\s+([A-Za-z_$][\w$]*)", ln)
            if m:
                symbols.append({"kind": m.group(1), "name": m.group(2), "startLine": i, "endLine": i})
                if len(symbols) >= max_symbols:
                    break

    return json.dumps({
        "path": p.relative_to(Path(root).resolve()).as_posix(),
        "language": lang,
        "totalLines": total_lines,
        "sha256": snap.digest[:12],
        "symbols": symbols,
    }, ensure_ascii=False)


def repo_map(root, path: str = ".", *, max_files: int = 60) -> str:
    """Return a compact, workspace-bounded symbol map across files using pure stdlib."""
    import json
    base = Path(root).resolve(strict=True)
    target = checked(base, path)
    if target.is_file():
        return outline_file(base, str(target.relative_to(base).as_posix()))
    if not target.is_dir():
        raise ValueError("目标必须是目录或文件")
    limit = max(1, min(200, int(max_files)))
    entries = []
    truncated = False

    def walk(dir_path: Path):
        nonlocal truncated
        try:
            children = sorted(dir_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.casefold()))
        except OSError:
            return
        for child in children:
            if len(entries) >= limit:
                truncated = True
                return
            if child.name in _SKIP_REPO_DIRS or child.name.startswith("."):
                continue
            try:
                rel = child.relative_to(base).as_posix()
                safe = checked(base, rel)
            except (OSError, ValueError, RuntimeError):
                continue
            if safe.is_dir():
                walk(safe)
            elif safe.is_file():
                try:
                    raw = outline_file(base, rel, max_symbols=12)
                    if raw.startswith("访问拒绝"):
                        continue
                    meta = json.loads(raw)
                    entries.append({
                        "path": meta["path"],
                        "lines": meta["totalLines"],
                        "symbols": [f"{s['name']}:L{s.get('startLine', '')}" for s in meta["symbols"][:10]],
                    })
                except (OSError, ValueError, UnicodeError):
                    continue

    walk(target)
    return json.dumps({
        "root": target.relative_to(base).as_posix() if target != base else ".",
        "fileCount": len(entries),
        "truncated": truncated,
        "files": entries,
    }, ensure_ascii=False)

