"""Verify purelib/platlib wheels for the embedded CPython 3.12 x64 runtime.

No installation scripts, pip hooks, dependency resolution or network during
packaging. Download the locked wheels separately with --fetch if needed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile

LOCK = Path(__file__).with_name("document-wheels.json")


def unpack(cache, dest=None, fetch=False):
    for r in json.loads(LOCK.read_text(encoding="utf8")):
        name = r["file"]
        if not name.endswith(("-none-any.whl", "-cp312-cp312-win_amd64.whl")) or Path(name).name != name:
            raise ValueError("Unsupported wheel")
        path = Path(cache) / name
        if fetch and not path.exists():
            import httpx
            if not r["url"].startswith("https://files.pythonhosted.org/"):
                raise ValueError("Unexpected wheel host")
            response = httpx.get(r["url"], trust_env=False, timeout=45)
            response.raise_for_status()
            data = response.content
            if hashlib.sha256(data).hexdigest() != r["sha256"]:
                raise ValueError("Wheel integrity failure")
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as f:
                f.write(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != r["sha256"]:
            raise ValueError("Wheel integrity failure: " + name)
        if dest is None:
            continue
        with zipfile.ZipFile(path) as z:
            for entry in z.infolist():
                member = PurePosixPath(entry.filename)
                if (member.is_absolute() or ".." in member.parts or ":" in entry.filename or
                        "\\" in entry.filename or member.parts[0].endswith(".data") or
                        member.suffix.casefold() in (".pth", ".pyc", ".exe", ".bat", ".cmd")):
                    raise ValueError("Unexpected wheel layout")
                if entry.is_dir():
                    continue
                out = Path(dest) / member
                if not out.resolve().is_relative_to(Path(dest).resolve()):
                    raise ValueError("Invalid wheel member")
                out.parent.mkdir(exist_ok=True, parents=True)
                data=z.read(entry)
                if out.exists():
                    if not out.is_file() or out.read_bytes()!=data:
                        raise ValueError("Existing wheel entry differs from verified wheel")
                    continue
                with out.open("xb") as f:
                    f.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--dest", type=Path)
    args = parser.parse_args()
    unpack(args.wheelhouse, args.dest, args.fetch)
