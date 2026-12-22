"""Append-only local approval audit; keys must be redacted by the caller."""
from __future__ import annotations

import json
from pathlib import Path
import threading
import time
from datetime import datetime, timezone

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')

class AuditLog:
    def __init__(self, directory):
        self.path=Path(directory)/'approvals.jsonl'
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self._lock=threading.RLock()
    def append(self, title, detail, decision):
        record={'time':utc_now(),'title':str(title)[:120],'detail':str(detail)[:24000],'decision':str(decision)[:30]}
        with self._lock:
            with self.path.open('a',encoding='utf-8',newline='\n') as fh:
                fh.write(json.dumps(record,ensure_ascii=False)+'\n')
        return record
    def recent(self, limit=30):
        limit=max(1,min(100,int(limit)))
        try:
            with self._lock:
                lines=self.path.read_text(encoding='utf-8').splitlines()[-limit:]
        except OSError:
            return []
        out=[]
        for line in lines:
            try:
                row=json.loads(line)
                if isinstance(row,dict): out.append(row)
            except ValueError:
                continue
        return list(reversed(out))
