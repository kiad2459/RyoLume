"""Portable image-only companion pack; no preferences, user identity, scripts or paths."""
from __future__ import annotations
import base64,hashlib,json,re

FORMAT="ryolume-companion"
ROLES=("default","idle","thinking","receiving","working","complete","error")
MAX_PACK=8*1024*1024
MAX_ENCODED=((5*1024*1024+2)//3)*4
SHA=re.compile(r"[a-f0-9]{64}\Z")

def _unique(pairs):
    value={}
    for key,item in pairs:
        if key in value:raise ValueError("Duplicate pack field")
        value[key]=item
    return value

def encode(images):
    if not images or set(images)-set(ROLES):raise ValueError("No valid images")
    payload={"format":FORMAT,"version":1,"images":{}}
    for role in ROLES:
        if role not in images:continue
        raw=images[role]
        if not isinstance(raw,bytes) or not raw:raise ValueError("Missing image")
        payload["images"][role]={"sha256":hashlib.sha256(raw).hexdigest(),"png":base64.b64encode(raw).decode("ascii")}
    output=(json.dumps(payload,ensure_ascii=True,separators=(",",":"))+"\n").encode("utf8")
    if len(output)>MAX_PACK:raise ValueError("Pack too large")
    return output

def decode(raw,normalize_png):
    if not isinstance(raw,bytes) or not raw or len(raw)>MAX_PACK:raise ValueError("Invalid pack size")
    data=json.loads(raw.decode("utf8"),object_pairs_hook=_unique)
    if (not isinstance(data,dict) or set(data)!={"format","version","images"}
        or data["format"]!=FORMAT or type(data["version"]) is not int or data["version"]!=1):raise ValueError("Unsupported pack")
    images=data["images"]
    if not isinstance(images,dict) or not images or set(images)-set(ROLES):raise ValueError("Invalid pack roles")
    checked={}
    for role,record in images.items():
        if not isinstance(record,dict) or set(record)!={"sha256","png"}:raise ValueError("Invalid image record")
        sha,encoded=record["sha256"],record["png"]
        if not isinstance(sha,str) or not SHA.fullmatch(sha) or not isinstance(encoded,str) or len(encoded)>MAX_ENCODED:raise ValueError("Invalid image record")
        png=base64.b64decode(encoded,validate=True)
        if not png.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(png).hexdigest()!=sha:raise ValueError("Image integrity check failed")
        # Re-encode the image: no metadata or embedded payload is carried over.
        clean=normalize_png(encoded)
        checked[role]=(hashlib.sha256(clean).hexdigest(),clean)
    return checked
