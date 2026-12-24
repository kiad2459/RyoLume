"""Bounded, resumable installer transfer. No bytes become installable before validation."""
from __future__ import annotations
import hashlib
import os
import re
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from urllib.error import HTTPError

class DownloadInterrupted(OSError):
    """Recoverable network interruption; saved bytes remain untrusted."""

class TransferInvalid(ValueError):pass
class TransferCancelled(ValueError):pass

_CONTENT_RANGE=re.compile(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)\Z")

def _digest(path):
    with path.open("rb") as stream:return hashlib.file_digest(stream,"sha256").hexdigest()

def receive_partial(folder,asset,opener,clock,stop,progress,untrusted,*,attempts=3,deadline_seconds=900):
    """Use a private digest-keyed partial, request only verified range offsets.
    
    A partial's contents are never trusted; only the completed SHA-256 and size
    are authoritative. A server that ignores Range must restart from byte zero.
    """
    target=folder/(".download-"+asset["sha256"]+".part")
    total=asset["size"]
    if untrusted(target):raise TransferInvalid("Invalid partial download destination.")
    if target.exists() and (not target.is_file() or target.stat().st_size>total):
        raise TransferInvalid("Invalid existing partial download.")
    deadline=clock()+deadline_seconds

    def check():
        if stop.is_set():raise TransferCancelled("Download cancelled.")
        if clock()>=deadline:raise TimeoutError("Update download timed out.")

    def offset():
        if untrusted(target):raise TransferInvalid("Partial download destination changed.")
        return target.stat().st_size if target.is_file() else 0

    def discard():
        if target.exists() and not untrusted(target):target.unlink()

    def complete():
        if offset()!=total:return False
        if _digest(target)!=asset["sha256"]:raise TransferInvalid("Update checksum mismatch.")
        progress(total)
        return True

    def transfer():
        check();start=offset();progress(start)
        if complete():return True
        try:response=opener(asset["url"],offset=start) if start else opener(asset["url"])
        except HTTPError:raise
        except (OSError,IncompleteRead,RemoteDisconnected) as exc:raise DownloadInterrupted("Unable to connect to update server.") from exc
        with response:
            status=getattr(response,"status",None) or 200
            header=getattr(response,"headers",{})
            end=total-1
            if status==206:
                value=header.get("Content-Range","")
                match=_CONTENT_RANGE.fullmatch(value)
                if not start or not match:raise TransferInvalid("Invalid resumed Content-Range.")
                first,last,length=map(int,match.groups())
                if first!=start or length!=total or not first<=last<total:
                    raise TransferInvalid("Resumed byte range does not match installer.")
                end=last
            elif status==200:
                # Server ignored Range; restart, never append a full response.
                start=0;progress(0)
            else:raise TransferInvalid("Unexpected update download status: "+str(status))
            if str(header.get("Content-Encoding","identity")).casefold()!="identity":
                raise TransferInvalid("Unexpected update download encoding.")
            reported=header.get("Content-Length")
            if reported is not None and (not str(reported).isdigit() or int(reported)!=end-start+1):
                raise TransferInvalid("Update Content-Length mismatch.")
            if untrusted(target):raise TransferInvalid("Partial download destination changed.")
            n=start
            # Never truncate an unchecked alias. Open without O_TRUNC and compare
            # its identity to the same checked path before modifying any bytes.
            flags=os.O_CREAT|os.O_RDWR|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)
            fd=os.open(target,flags,0o600)
            with os.fdopen(fd,"r+b") as out:
                stat=os.fstat(out.fileno())
                if untrusted(target):raise TransferInvalid("Partial download destination changed.")
                current=target.stat()
                if (stat.st_nlink!=1 or (stat.st_dev,stat.st_ino)!=(current.st_dev,current.st_ino)
                        or (start and stat.st_size!=start)):
                    raise TransferInvalid("Partial file changed.")
                if not start:out.truncate(0)
                out.seek(start)
                try:
                    read=getattr(response,"read1",response.read)
                    while True:
                        check()
                        try:chunk=read(65536)
                        except (OSError,IncompleteRead,RemoteDisconnected) as exc:
                            raise DownloadInterrupted("Update connection was interrupted.") from exc
                        if not chunk:break
                        n+=len(chunk)
                        if n>end+1 or n>total:raise TransferInvalid("Update size mismatch.")
                        out.write(chunk);progress(n)
                finally:
                    out.flush();os.fsync(out.fileno())
            check()
            if n!=end+1 or n<total:raise DownloadInterrupted("Connection ended before complete installer was received.")
            return complete()

    try:
        for attempt in range(attempts):
            try:
                if transfer():return target
                raise DownloadInterrupted("Incomplete installer transfer.")
            except HTTPError as exc:
                retry=exc.code in (408,429,500,502,503,504)
                if exc.code==416 and offset()>0:
                    discard();retry=True
                exc.close()
                if not retry:raise
            except DownloadInterrupted:
                pass
            check()
            if attempt+1<attempts:
                if stop.wait(min(.25*(2**attempt),2)):raise TransferCancelled("Download cancelled.")
        raise DownloadInterrupted("Download interrupted. Retry to resume saved bytes.")
    except (TransferInvalid,TransferCancelled):
        discard();raise
