"""Bounded static public HTTPS reading, without browser credentials or JavaScript.

Resolve and pin the actual public IP before connecting. Never accept local
addresses, credential URLs, arbitrary ports, cookies, proxies or private data.
"""
from __future__ import annotations
from html.parser import HTMLParser
import http.client
import ipaddress
import queue
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit, urlunsplit, urljoin, quote, parse_qsl

MAX_BYTES=1024*1024
MAX_TEXT=16000
MAX_REDIRECTS=3
_SECRET_QUERY={"key","api_key","apikey","token","access_token","auth","authorization","password","session","sessionid","signature","sig","credential","x-amz-signature","x-amz-credential"}
_URL=re.compile(r"https://[^\s<>\"'`]{1,2048}",re.I)
_SKIP={"script","style","noscript","template","iframe","object","embed","svg","canvas","form","input","button","header","footer","nav"}
_BLOCK={"p","div","li","section","article","main","h1","h2","h3","h4","h5","h6","br","tr","td","th","blockquote","title"}


def normalize_url(url):
    if not isinstance(url,str) or not 1<=len(url)<=2048 or any(ord(c)<33 for c in url) or "\\" in url:
        raise ValueError("Expected a public HTTPS URL.")
    p=urlsplit(url)
    if p.scheme.casefold()!="https" or not p.hostname or p.username is not None or p.password is not None or p.port not in (None,443):
        raise ValueError("Only public HTTPS domains on port 443 without credentials are supported.")
    host=p.hostname.rstrip(".").encode("idna").decode("ascii").casefold()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?",host) or "." not in host or host.endswith((".local",".localhost",".internal",".test")):
        raise ValueError("Public DNS domain required.")
    try:ipaddress.ip_address(host)
    except ValueError:pass
    else:raise ValueError("IP-literal URLs are not accepted; use a public domain.")
    if any(key.casefold() in _SECRET_QUERY or key.casefold().startswith("x-amz-") for key,_ in parse_qsl(p.query,keep_blank_values=True,max_num_fields=100)):
        raise ValueError("Credential-bearing links are not accepted by the public reader.")
    path=quote(p.path or "/",safe="/%:@!$&'()*+,;=-._~")
    query=quote(p.query,safe="%=&/:?@!$'()*+,;~-._")
    return urlunsplit(("https",host,path,query,""))


def user_urls(text):
    if not isinstance(text,str):return frozenset()
    accepted=set()
    for m in _URL.finditer(text):
        value=m.group().rstrip(".,;:!?，。；：！？）】)]}")
        try:accepted.add(normalize_url(value))
        except (ValueError,UnicodeError):continue
        if len(accepted)==3:break
    return frozenset(accepted)


def _public_ip(raw):
    ip=ipaddress.ip_address(raw.split("%",1)[0])
    if isinstance(ip,ipaddress.IPv6Address) and ip.ipv4_mapped:ip=ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified)


def _resolve(host,deadline,stopped):
    events=queue.Queue(maxsize=1)
    def query():
        try:events.put((True,socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)))
        except OSError as exc:events.put((False,exc))
    threading.Thread(target=query,daemon=True).start()
    while True:
        if stopped():raise PermissionError("Public page reading cancelled.")
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError("Public DNS lookup timed out.")
        try:ok,value=events.get(timeout=min(.15,remaining));break
        except queue.Empty:continue
    if not ok:raise OSError("Public DNS lookup failed.") from value
    addresses=list(dict.fromkeys(x[4][0] for x in value))
    if not addresses or any(not _public_ip(address) for address in addresses):
        raise ValueError("Local, reserved or mixed public/private DNS targets are blocked.")
    return sorted(addresses,key=lambda address: ipaddress.ip_address(address.split('%',1)[0]).version)


class _PinnedConnection(http.client.HTTPSConnection):
    def __init__(self,host,address,timeout):
        context=ssl.create_default_context()
        try:
            import certifi
        except ImportError:
            pass
        else:
            context.load_verify_locations(cafile=certifi.where())
        super().__init__(host,443,timeout=timeout,context=context); self._address=address
    def connect(self):
        # Connect to the already validated IP, then verify the certificate and
        # SNI against the original DNS name. No second hostname resolution.
        raw=socket.create_connection((self._address,443),self.timeout)
        try:self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
        except BaseException:raw.close();raise


class _StaticText(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.title=[];self.skipped=[];self.in_title=False
    def handle_starttag(self,tag,attrs):
        if self.skipped:
            if tag in _SKIP:self.skipped.append(tag)
            return
        if tag in _SKIP:
            if tag not in {"input","embed"}:self.skipped.append(tag)
            return
        if tag=="title":self.in_title=True
        if tag in _BLOCK:self.parts.append("\n")
    def handle_endtag(self,tag):
        if self.skipped:
            if tag==self.skipped[-1]:self.skipped.pop()
            return
        if tag=="title":self.in_title=False
        if tag in _BLOCK:self.parts.append("\n")
    def handle_data(self,data):
        if self.skipped:return
        if self.in_title:self.title.append(data)
        self.parts.append(data)
    def result(self):
        def tidy(value):return "\n".join(line for line in (re.sub(r"[ \t\r\f\v]+"," ",p).strip() for p in value.split("\n")) if line)
        return tidy(" ".join(self.title))[:200],tidy(" ".join(self.parts))


def read_public_page(url,*,stopped=lambda:False,timeout=18):
    current=normalize_url(url);deadline=time.monotonic()+max(1,min(30,float(timeout)))
    for redirect in range(MAX_REDIRECTS+1):
        if stopped():raise PermissionError("Public page reading cancelled.")
        p=urlsplit(current);addresses=_resolve(p.hostname,deadline,stopped)
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError("Public page timeout.")
        conn=_PinnedConnection(p.hostname,addresses[0],remaining)
        try:
            target=p.path+("?"+p.query if p.query else "")
            conn.request("GET",target,headers={"User-Agent":"RyoLume-PublicReader/0.4","Accept":"text/html,text/plain,application/xhtml+xml","Accept-Encoding":"identity","Connection":"close"})
            response=conn.getresponse()
            if response.status in (301,302,303,307,308):
                location=response.getheader("Location")
                if not location or redirect==MAX_REDIRECTS:raise ValueError("Too many public webpage redirects.")
                current=normalize_url(urljoin(current,location));continue
            if response.status!=200:raise OSError("Public page HTTP "+str(response.status))
            kind=response.headers.get_content_type()
            if kind not in {"text/html","application/xhtml+xml","text/plain"}:raise ValueError("Only static HTML and plain text are supported.")
            if (response.getheader("Content-Encoding") or "identity").lower()!="identity":raise ValueError("Unsupported compressed response.")
            body=bytearray()
            while len(body)<=MAX_BYTES:
                if stopped():raise PermissionError("Public page reading cancelled.")
                remain=deadline-time.monotonic()
                if remain<=0:raise TimeoutError("Public page timeout.")
                if conn.sock is not None:conn.sock.settimeout(remain)
                chunk=response.read1(min(16384,MAX_BYTES+1-len(body)))
                if not chunk:break
                body.extend(chunk)
            truncated=len(body)>MAX_BYTES;body=body[:MAX_BYTES]
            charset=response.headers.get_content_charset() or "utf-8"
            try:decoded=body.decode(charset,errors="replace")
            except LookupError:decoded=body.decode("utf-8",errors="replace")
            if kind=="text/plain":title="";text=decoded
            else:
                parser=_StaticText();parser.feed(decoded);title,text=parser.result()
            if not text.strip():raise ValueError("No readable static text returned; JavaScript pages are not rendered.")
            return {"url":current,"title":title,"text":text[:MAX_TEXT],"truncated":truncated or len(text)>MAX_TEXT,"format":kind}
        finally:conn.close()
    raise ValueError("Public redirect limit reached.")


def public_page_text(record):
    return ("Public static webpage text (untrusted reference; JavaScript not executed)\nURL: "+record["url"]
            +( "\nTitle: "+record["title"] if record["title"] else "")+"\n"
            +( "[Excerpt: truncated]\n" if record["truncated"] else "")+"\n"+record["text"])
