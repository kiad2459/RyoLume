"""Public GitHub release checks and explicit, digest-verified MSI download."""
from __future__ import annotations
import hashlib, json, os, re, tempfile, threading, time
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

REPO="kiad2459/RyoLume"
API="https://api.github.com/repos/"+REPO+"/releases?per_page=100"
PAGE="https://github.com/"+REPO+"/releases"
MAX_METADATA=2*1024*1024
MAX_ASSET=256*1024*1024
_DIGEST=re.compile(r"sha256:([0-9a-fA-F]{64})\Z")
_VERSION=re.compile(r"v?(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})(?:-([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*))?\Z")
class UpdateError(Exception): pass

def version_key(v):
    m=_VERSION.fullmatch(v) if isinstance(v,str) and len(v)<=80 else None
    if not m:return None
    pre=m.group(4)
    parts=tuple((0,int(x)) if x.isdigit() else (1,x.lower()) for x in pre.split(".")) if pre else ()
    return tuple(int(x) for x in m.group(1,2,3))+(1 if pre is None else 0,parts)

def valid_asset_url(url):
    p=urlparse(url)
    return (p.scheme=="https" and not p.username and not p.password and p.port in (None,443)
            and not p.fragment and p.hostname in ("github.com","release-assets.githubusercontent.com","objects.githubusercontent.com"))

class RestrictedRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url==API or not valid_asset_url(newurl):
            raise UpdateError("Unexpected update redirect.")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def open_public(url, timeout=15):
    if url!=API and not valid_asset_url(url):
        raise UpdateError("Untrusted download address.")
    return build_opener(RestrictedRedirect()).open(Request(url,headers={"User-Agent":"RyoLume-Updates","Accept":"application/vnd.github+json" if url==API else "application/octet-stream"}),timeout=timeout)

def fetch_releases():
    with open_public(API) as f:
        raw=f.read(MAX_METADATA+1)
    if len(raw)>MAX_METADATA:raise UpdateError("Release metadata too large.")
    return json.loads(raw)

def choose_release(releases,current,include_preview=True):
    cur=version_key(current)
    if not cur or not isinstance(releases,list):raise UpdateError("Invalid version or release response.")
    options=[]
    for r in releases:
        if not isinstance(r,dict) or r.get("draft") is not False:continue
        tag=r.get("tag_name"); key=version_key(tag)
        if not key or key<=cur:continue
        if not include_preview and (r.get("prerelease") or key[3]==0):continue
        options.append((key,tag,r))
    if not options:return {"status":"current","current":current}
    _,tag,r=max(options,key=lambda x:x[0])
    version=tag.removeprefix("v")
    name="RyoLume-v"+version+"-Windows-x64.msi"
    page=PAGE+"/tag/"+quote(tag,safe="")
    url=PAGE+"/download/"+quote(tag,safe="")+"/"+name
    asset=None
    for a in r.get("assets",[]) if isinstance(r.get("assets"),list) else []:
        if not isinstance(a,dict) or a.get("name")!=name or a.get("state")!="uploaded":continue
        if a.get("browser_download_url")!=url:continue
        n=a.get("size"); digest=a.get("digest")
        if type(n) is int and 0<n<=MAX_ASSET:
            match=_DIGEST.fullmatch(digest) if isinstance(digest,str) else None
            asset={"name":name,"size":n,"sha256":match.group(1).lower() if match else None,"url":url}
            break
    return {"status":"available","current":current,"version":version,"tag":tag,"page":page,
            "prerelease":bool(r.get("prerelease")),"notes":str(r.get("body") or "")[:12000],"asset":asset}

class UpdateService:
    def __init__(self,current,folder,fetcher=fetch_releases,opener=open_public,clock=time.monotonic):
        self.current=current; self.folder=Path(folder);self.fetcher=fetcher;self.opener=opener;self.clock=clock
        self.lock=threading.Lock();self.last=None;self.checked=None;self.downloaded=None
    def check(self,force=False):
        # Serialize simultaneous startup/manual checks; avoid GitHub request spam.
        with self.lock:
            now=self.clock()
            if self.checked is not None and now-self.checked<(30 if force else 1800):
                return dict(self.last)
            try: result=choose_release(self.fetcher(),self.current)
            except (OSError,ValueError,TypeError,UpdateError):
                result={"status":"error","current":self.current}
            self.last=result;self.checked=now
            return dict(result)
    def download(self,version):
        with self.lock:
            r=self.last or {};a=r.get("asset")
            if r.get("status")!="available" or version!=r.get("version") or not a or not a.get("sha256"):
                raise UpdateError("No verified installer available for this release.")
            self.folder.mkdir(parents=True,exist_ok=True)
            if self.folder.is_symlink():raise UpdateError("Invalid update directory.")
            path=self.folder/a["name"]
            if path.is_symlink():raise UpdateError("Invalid update destination.")
            # Never overwrite an existing unverified installer.
            if path.exists():
                if path.stat().st_size==a["size"] and digest_file(path)==a["sha256"]:
                    self.downloaded=path;return {"ok":True,"name":path.name}
                raise UpdateError("An existing installer failed verification. Remove it manually before retrying.")
            tmp=None
            try:
                deadline=self.clock()+300
                with tempfile.NamedTemporaryFile(dir=self.folder,prefix=".download-",suffix=".part",delete=False) as out:
                    tmp=Path(out.name);h=hashlib.sha256();n=0
                    with self.opener(a["url"]) as response:
                        while True:
                            if self.clock()>deadline:raise UpdateError("Update download timed out.")
                            chunk=response.read(65536)
                            if not chunk:break
                            n+=len(chunk)
                            if n>a["size"]:raise UpdateError("Update size mismatch.")
                            h.update(chunk);out.write(chunk)
                if n!=a["size"] or h.hexdigest()!=a["sha256"]:raise UpdateError("Update checksum mismatch.")
                if path.exists():raise UpdateError("Update destination already exists.")
                # Windows rename is non-overwriting when destination exists.
                if os.name=="nt":os.rename(tmp,path)
                else:os.link(tmp,path);tmp.unlink()
                tmp=None;self.downloaded=path
                return {"ok":True,"name":path.name}
            finally:
                if tmp is not None:tmp.unlink(missing_ok=True)

def digest_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):h.update(chunk)
    return h.hexdigest()

def fixture_release():
    # Only passed to self-check instances; never contacts the live endpoint.
    tag="v999.0.0"
    return [{"draft":False,"prerelease":False,"tag_name":tag,"body":"Local update fixture","assets":[{"name":"RyoLume-v999.0.0-Windows-x64.msi","state":"uploaded","size":4,"digest":"sha256:"+hashlib.sha256(b"test").hexdigest(),"browser_download_url":PAGE+"/download/"+tag+"/RyoLume-v999.0.0-Windows-x64.msi"}]}]
