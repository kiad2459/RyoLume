"""Public GitHub release checks and explicit, digest-verified MSI download."""
from __future__ import annotations
import hashlib, json, os, re, threading, time
from pathlib import Path
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from release_version import version_key, preview_version
from urllib.parse import quote, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

REPO="kiad2459/RyoLume"
API="https://api.github.com/repos/"+REPO+"/releases?per_page=100"
PAGE="https://github.com/"+REPO+"/releases"
FEED="https://raw.githubusercontent.com/"+REPO+"/update-feed/releases.json"
MAX_METADATA=2*1024*1024
MAX_ASSET=256*1024*1024
_DIGEST=re.compile(r"sha256:([0-9a-fA-F]{64})\Z")
class UpdateError(Exception): pass


def untrusted_path(path):
    """Downloads must not lead through an alias outside the update folder."""
    try:
        for p in [path,*path.parents]:
            if p.is_symlink() or (hasattr(p,"is_junction") and p.is_junction()):
                return True
        if path.exists() and path.is_file() and path.stat().st_nlink != 1:
            return True
        return False
    except OSError:
        return True


def valid_asset_url(url):
    if not isinstance(url,str) or "\\" in url or any(ord(c)<33 for c in url):
        return False
    try:
        p=urlparse(url)
        return (p.scheme=="https" and p.username is None and p.password is None and p.port in (None,443)
                and not p.fragment and p.hostname in ("github.com","release-assets.githubusercontent.com","objects.githubusercontent.com"))
    except ValueError:
        return False

class RestrictedRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url in (API,FEED) or not valid_asset_url(newurl):
            raise UpdateError("Unexpected update redirect.")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def open_public(url, timeout=None, *, offset=0):
    if timeout is None:timeout=15 if url in (API,FEED) else 60
    if url not in (API,FEED) and not valid_asset_url(url):
        raise UpdateError("Untrusted download address.")
    if type(offset) is not int or offset<0 or offset and url in (API,FEED):
        raise UpdateError("Invalid download offset.")
    headers={"User-Agent":"RyoLume-Updates","Accept":"application/vnd.github+json" if url==API else "application/json" if url==FEED else "application/octet-stream","Accept-Encoding":"identity"}
    if url in (API,FEED):headers.update({"Cache-Control":"no-cache","Pragma":"no-cache"})
    if offset:headers["Range"]="bytes="+str(offset)+"-"
    return build_opener(RestrictedRedirect()).open(Request(url,headers=headers),timeout=timeout)

def _read_release_list(url):
    with open_public(url) as f:
        raw=f.read(MAX_METADATA+1)
    if len(raw)>MAX_METADATA:raise UpdateError("Release metadata too large.")
    result=json.loads(raw)
    if not isinstance(result,list):raise UpdateError("Invalid release list.")
    return result


class ReleaseIndex(list):
    def __init__(self,records,source):super().__init__(records);self.source=source


def fetch_releases():
    # Two independent public sources, in parallel: a stale mirror cannot mask a
    # newer GitHub record. Duplicate tags use API records (including draft state).
    failures=(OSError,ValueError,TypeError,UpdateError)
    with ThreadPoolExecutor(max_workers=2,thread_name_prefix="update-index") as pool:
        api_future=pool.submit(_read_release_list,API)
        feed_future=pool.submit(_read_release_list,FEED)
        try: primary=api_future.result()
        except failures as primary_error:
            try:return ReleaseIndex(feed_future.result(),"mirror")
            except failures:raise primary_error
        try:mirror=feed_future.result()
        except failures:return ReleaseIndex(primary,"api")
    records={}
    for r in [*mirror,*primary]:
        if isinstance(r,dict) and isinstance(r.get("tag_name"),str) and version_key(r["tag_name"]):
            records[r["tag_name"]]=r
    return ReleaseIndex(records.values(),"both")


# Migration releases use a legacy-compatible tag only for 0.4.1 clients.
# Current clients select the real version tag and must never loop on the alias.
_BRIDGE_TAG=re.compile(r"v0\.4\.2-beta\.([0-9]+)\Z")
_BRIDGE_NOTE=re.compile(r"<!-- ryolume-legacy-bridge: v0\.4\.1\.([0-9]{2})beta -->")


def is_legacy_bridge(release):
    tag=release.get("tag_name")
    body=release.get("body")
    a=_BRIDGE_TAG.fullmatch(tag) if isinstance(tag,str) else None
    b=_BRIDGE_NOTE.search(body) if isinstance(body,str) else None
    if release.get("prerelease") is not True or not a:return False
    # The public v0.4.2-beta.7 bridge switched to the four-part .00 target.
    # Only the documented legacy marker excludes an alias, never a real tag
    # with coincidentally similar version numbers.
    if tag=="v0.4.2-beta.7" and isinstance(body,str) and "<!-- ryolume-legacy-bridge: v0.4.2.00beta -->" in body:
        return True
    return bool(b and len(a.group(1))<=2 and int(a.group(1))==int(b.group(1)))


def choose_release(releases,current,include_preview=True,only_preview=False, *, allow_stable_switch=False, asset_kind="msi"):
    cur=version_key(current)
    if not cur or not isinstance(releases,list):raise UpdateError("Invalid version or release response.")
    options=[]
    for r in releases:
        if not isinstance(r,dict) or r.get("draft") is not False or is_legacy_bridge(r):continue
        tag=r.get("tag_name"); key=version_key(tag)
        if not key:continue
        is_preview=bool(r.get("prerelease")) or preview_version(key)
        if (not include_preview and is_preview) or (only_preview and not is_preview):continue
        switch=allow_stable_switch and preview_version(cur) and not is_preview and not include_preview and not only_preview
        if key<=cur and not switch:continue
        options.append((key,tag,r))
    if not options:return {"status":"current","current":current}
    _,tag,r=max(options,key=lambda x:x[0])
    version=tag[1:] if tag[0] in "vV" else tag
    if asset_kind not in ("msi","portable"):raise UpdateError("Invalid update asset kind.")
    # Channel changes always use the independent MSI family; only an in-family
    # portable upgrade may replace the running application directory.
    same_family=preview_version(version_key(version))==preview_version(cur)
    name="RyoLume-v"+version+"-Windows-x64"+("-portable.zip" if asset_kind=="portable" and same_family else ".msi")
    page=PAGE+"/tag/"+quote(tag,safe="")
    url=PAGE+"/download/"+quote(tag,safe="")+"/"+name
    asset=None
    assets = r.get("assets") if isinstance(r.get("assets"),list) else []
    matches = [a for a in assets if isinstance(a,dict) and a.get("name")==name and a.get("state")=="uploaded"]
    for a in matches if len(matches)==1 else []:
        if not isinstance(a,dict) or a.get("name")!=name or a.get("state")!="uploaded":continue
        if a.get("browser_download_url")!=url:continue
        n=a.get("size"); digest=a.get("digest")
        if type(n) is int and 0<n<=MAX_ASSET:
            match=_DIGEST.fullmatch(digest) if isinstance(digest,str) else None
            asset={"name":name,"size":n,"sha256":match.group(1).lower() if match else None,"url":url}
            break
    # Independent MSI channels are never in-place updates, even if the other
    # channel has a numerically higher version.
    status="switch_available" if not same_family else "available"
    return {"status":status,"current":current,"version":version,"tag":tag,"page":page,
            "prerelease":bool(r.get("prerelease")) or preview_version(version_key(tag)),"notes":str(r.get("body") or "")[:12000],"asset":asset}

class UpdateService:
    def __init__(self,current,folder,fetcher=fetch_releases,opener=open_public,clock=time.monotonic,*,asset_kind="msi"):
        if asset_kind not in ("msi","portable"):raise UpdateError("Invalid update asset kind.")
        self.asset_kind=asset_kind
        self.current=current; self.folder=Path(folder);self.fetcher=fetcher;self.opener=opener;self.clock=clock
        self.lock=threading.Lock();self.last=None;self.checked=None;self.downloaded=None
        self._releases=None
        self._download_lock=threading.Lock()
        self._signal_lock=threading.Lock()
        self._stop=None
        self._verified=None
        self._retry_after=0
        self._progress={"active":False,"received":0,"total":0}
    def progress(self):
        with self._signal_lock:return dict(self._progress)
    def _selection(self,releases,channel):
        choices={"stable":choose_release(releases,self.current,include_preview=False,allow_stable_switch=True,asset_kind=self.asset_kind),
                 "beta":choose_release(releases,self.current,include_preview=True,only_preview=True,asset_kind=self.asset_kind)}
        selected=deepcopy(choices[channel]);selected["channel"]=channel;selected["source"]=getattr(releases,"source","fixture")
        selected["channels"]={k:{"status":v["status"],"version":v.get("version"),"prerelease":v.get("prerelease",False)} for k,v in choices.items()}
        return selected
    def check(self,force=False,channel="stable"):
        if channel not in ("stable","beta"):raise UpdateError("Invalid update channel.")
        # Serialize simultaneous startup/manual checks; avoid GitHub request spam.
        with self.lock:
            now=self.clock()
            if self.checked is not None and ((self._retry_after and now<self._retry_after)
                    or (not self._retry_after and now-self.checked<(30 if force else 1800))):
                if self._releases is not None:
                    self.last=self._selection(self._releases,channel)
                self.last["channel"]=channel
                return deepcopy(self.last)
            self._retry_after=0
            self._releases=None
            try:
                releases=self.fetcher()
                result=self._selection(releases,channel)
                self._releases=releases
            except HTTPError as exc:
                headers=exc.headers or {}
                result={"status":"error","current":self.current}
                if exc.code==429 or (exc.code==403 and (headers.get("X-RateLimit-Remaining")=="0" or "Retry-After" in headers)):
                    try:
                        delay=int(headers["Retry-After"]) if "Retry-After" in headers else int(headers["X-RateLimit-Reset"])-int(time.time())+1
                    except (KeyError,TypeError,ValueError,OverflowError):delay=300
                    self._retry_after=now+max(30,min(delay,86400))
                    result["reason"]="rate_limit"
                exc.close()
            except (OSError,ValueError,TypeError,UpdateError):
                result={"status":"error","current":self.current}
            result["channel"]=channel
            self.last=result;self.checked=now
            return deepcopy(result)
    def cancel(self):
        with self._signal_lock:
            if self._stop is None:return False
            self._stop.set()
            return True

    def verified_folder(self):
        with self._signal_lock:
            path=self.downloaded
            expected=self._verified
        if not path or not expected or untrusted_path(path):return None
        try:
            if (path.is_file() and path.stat().st_size==expected["size"]
                    and digest_file(path)==expected["sha256"]):
                return path.parent
        except OSError:pass
        return None

    def verified_installer(self,version,channel):
        with self.lock:
            r=self.last or {}
            if r.get("status")!="available" or r.get("version")!=version or r.get("channel")!=channel:return None
            asset=deepcopy(r.get("asset"))
        with self._signal_lock:
            path=self.downloaded
            expected=deepcopy(self._verified)
        if not path or not asset or asset!=expected or not self.verified_folder():return None
        if path.name!=asset["name"]:return None
        return path,asset

    def download(self,version,channel="stable"):
        with self.lock:
            r=self.last or {};a=deepcopy(r.get("asset"))
            if (channel not in ("stable","beta") or r.get("channel")!=channel
                    or (channel=="stable" and r.get("prerelease"))
                    or r.get("status") not in ("available","switch_available") or version!=r.get("version") or not a or not a.get("sha256")):
                raise UpdateError("No verified installer available for this release.")
        if not self._download_lock.acquire(blocking=False):
            raise UpdateError("A download is already running.")
        stop=threading.Event()
        with self._signal_lock:
            self._stop=stop
            self.downloaded=None
            self._verified=None
            self._progress={"active":True,"received":0,"total":a["size"]}
        try:
            self._receive(a,stop)
            return {"ok":True,"name":a["name"]}
        finally:
            with self._signal_lock:
                self._stop=None
                self._progress["active"]=False
            self._download_lock.release()

    def _receive(self,a,stop):
        path=self.folder/a["name"]
        if untrusted_path(path):raise UpdateError("Invalid update destination.")
        self.folder.mkdir(parents=True,exist_ok=True)
        tmp=None
        try:
            if path.exists():
                if not path.is_file() or path.stat().st_size!=a["size"] or digest_file(path)!=a["sha256"]:
                    raise UpdateError("An existing installer failed verification. Review it before retrying.")
            else:
                from resumable_download import receive_partial,TransferInvalid,TransferCancelled
                def report(n):
                    with self._signal_lock:self._progress["received"]=n
                try:
                    tmp=receive_partial(self.folder,a,self.opener,self.clock,stop,report,untrusted_path)
                except (TransferInvalid,TransferCancelled) as exc:
                    raise UpdateError(str(exc)) from exc
                if untrusted_path(tmp) or tmp.stat().st_size!=a["size"] or digest_file(tmp)!=a["sha256"]:
                    raise UpdateError("Staging verification failed.")
            with self._signal_lock:
                if stop.is_set():raise UpdateError("Download cancelled.")
                if untrusted_path(path):raise UpdateError("Destination changed.")
                if tmp is not None:
                    if path.exists():raise UpdateError("Update destination already exists.")
                    if os.name=="nt":os.rename(tmp,path)
                    else:os.link(tmp,path);tmp.unlink()
                    tmp=None
                self._verified=a
                self._progress["received"]=a["size"]
                self.downloaded=path
                self._stop=None
        finally:
            if tmp is not None and not untrusted_path(tmp):tmp.unlink(missing_ok=True)


def digest_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):h.update(chunk)
    return h.hexdigest()

def fixture_channels():
    stable=fixture_release()[0]
    beta=deepcopy(stable)
    beta["tag_name"]="v999.0.0.01beta";beta["prerelease"]=True;beta["body"]="Local beta update fixture"
    a=beta["assets"][0];a["name"]=a["name"].replace("999.0.0","999.0.0.01beta");a["browser_download_url"]=a["browser_download_url"].replace("999.0.0","999.0.0.01beta")
    return [stable,beta]

def fixture_release():
    # Only passed to self-check instances; never contacts the live endpoint.
    tag="v999.0.0"
    return [{"draft":False,"prerelease":False,"tag_name":tag,"body":"Local update fixture","assets":[{"name":"RyoLume-v999.0.0-Windows-x64.msi","state":"uploaded","size":4,"digest":"sha256:"+hashlib.sha256(b"test").hexdigest(),"browser_download_url":PAGE+"/download/"+tag+"/RyoLume-v999.0.0-Windows-x64.msi"}]}]
