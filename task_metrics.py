"""Per-task provider-reported usage, wall time and budget accounting.

Unknown fields stay zero with explicit *_known flags; no billing amount is
invented without an explicit price input.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import threading
import time

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def _nonneg_int(value):
    if isinstance(value,bool) or not isinstance(value,int) or value<0:return None
    return value

def _first_int(mapping,*paths):
    if not isinstance(mapping,dict):return None
    for path in paths:
        cur=mapping
        for part in path.split("."):
            if isinstance(cur,dict):cur=cur.get(part)
            else:cur=None;break
        value=_nonneg_int(cur)
        if value is not None:return value
    return None

def parse_provider_usage(usage):
    """Normalize OpenAI/DeepSeek-style usage without inventing absent fields."""
    if not isinstance(usage,dict):return None
    prompt=_first_int(usage,"prompt_tokens","input_tokens")
    completion=_first_int(usage,"completion_tokens","output_tokens")
    total=_first_int(usage,"total_tokens")
    if prompt is None and completion is None and total is None:return None
    cache_read=_first_int(usage,"prompt_cache_hit_tokens","cache_read_input_tokens",
                          "prompt_tokens_details.cached_tokens","input_tokens_details.cached_tokens")
    cache_write=_first_int(usage,"cache_creation_input_tokens","cache_creation_tokens","prompt_cache_write_tokens")
    cache_miss=_first_int(usage,"prompt_cache_miss_tokens")
    if prompt is not None and ((cache_read is not None and cache_read>prompt) or
            (cache_miss is not None and cache_miss>prompt) or
            (cache_read is not None and cache_miss is not None and cache_read+cache_miss!=prompt)):
        # Contradictory usage cannot support a hit rate.
        cache_read=cache_miss=None
    if cache_miss is None and cache_read is not None and prompt is not None:
        cache_miss=max(0,prompt-cache_read)
    if cache_read is None and cache_miss is not None and prompt is not None:
        cache_read=max(0,prompt-cache_miss)
    cache_known=cache_read is not None or cache_miss is not None
    if total is None and prompt is not None and completion is not None:total=prompt+completion
    return {"prompt_tokens":prompt,"completion_tokens":completion,"total_tokens":total,
            "cache_read_tokens":cache_read,"cache_miss_tokens":cache_miss,"cache_write_tokens":cache_write,
            "cache_known":bool(cache_known)}

class BudgetExceeded(RuntimeError):
    def __init__(self,code="budget",message="达到任务预算上限"):
        self.code=code
        super().__init__(message)

class TaskBudget:
    def __init__(self,max_model_requests=12,max_total_tokens=50000,max_seconds=300,clock=time.perf_counter,*,pricing=None,warn=None):
        self.pricing=pricing or {}
        self.max_usd=self.pricing.get("max_usd",0)
        self.cost=0.0
        self.cost_known=all(self.pricing.get(k) is not None for k in ("price_in","price_out"))
        self.warn=warn
        self.warned=set()
        if self.max_usd and not self.cost_known:raise ValueError("Missing price")
        self.clock=clock;self.started=clock()
        self.max_model_requests=max(1,int(max_model_requests))
        self.max_total_tokens=max(1,int(max_total_tokens))
        self.max_seconds=float(max_seconds)
        self.requests_started=0;self.observed_total_tokens=0;self.exceeded=False
        self.exceeded_code=None;self.exceeded_message=""
    def elapsed_seconds(self):return max(0.0,self.clock()-self.started)
    def remaining_seconds(self):return max(0.0,self.max_seconds-self.elapsed_seconds())
    def _mark(self,code,message):
        if not self.exceeded:
            self.exceeded=True;self.exceeded_code=code;self.exceeded_message=message
        return BudgetExceeded(code,self.exceeded_message)
    def warn_if_close(self):
        if not self.warn:return
        for name,current,cap in [("requests",self.requests_started,self.max_model_requests),
                ("tokens",self.observed_total_tokens,self.max_total_tokens),("seconds",self.elapsed_seconds(),self.max_seconds),
                ("USD",self.cost,self.max_usd)]:
            if cap and current>=cap*.8 and name not in self.warned:
                self.warned.add(name)
                self.warn(f"预算提醒 / Budget · {name} {current:g} / {cap:g}")

    def charge(self,parsed):
        if not parsed or parsed["prompt_tokens"] is None or parsed["completion_tokens"] is None:
            self.cost_known=False
        if self.cost_known:
            self.cost=(self.cost+(self.pricing["price_in"]*parsed["prompt_tokens"]+
                        self.pricing["price_out"]*parsed["completion_tokens"])/1_000_000)
        if self.max_usd and (not self.cost_known or self.cost>=self.max_usd):
            self._mark("cost_budget","费用已达上限或缺少实际用量，已停止后续请求")
        self.warn_if_close()

    def should_stop(self):
        self.warn_if_close()
        if self.exceeded:return True
        if self.elapsed_seconds()>=self.max_seconds:
            self._mark("time_budget",f"达到任务时长预算上限（{self.max_seconds:g} 秒）")
            return True
        return False
    def ensure_next_request(self):
        """Check before allowing an action that would require another model step."""
        if self.exceeded:raise BudgetExceeded(self.exceeded_code,self.exceeded_message)
        if self.elapsed_seconds()>=self.max_seconds:
            raise self._mark("time_budget",f"达到任务时长预算上限（{self.max_seconds:g} 秒）")
        if self.requests_started>=self.max_model_requests:
            raise self._mark("request_budget",f"达到模型请求预算上限（{self.max_model_requests} 次）")
        if self.observed_total_tokens>=self.max_total_tokens:
            raise self._mark("token_budget",f"达到 Token 预算上限（{self.max_total_tokens}；已观测 {self.observed_total_tokens}）")
    def check_retry_delay(self,delay):
        self.ensure_next_request()
        if delay>=self.remaining_seconds():
            raise self._mark("time_budget","限流等待将超出剩余任务时间，已停止重试")

    def before_attempt(self):
        self.ensure_next_request()
        self.requests_started+=1
        self.warn_if_close()
    def constrain_request(self,request):
        remaining=self.remaining_seconds();ext=request.extensions.get("timeout")
        if isinstance(ext,dict):
            patched={}
            for key,value in ext.items():
                if isinstance(value,(int,float)):patched[key]=max(0.001,min(float(value),remaining))
                else:patched[key]=value
            request.extensions["timeout"]=patched
    def add_tokens(self,total):
        if not total or total<0:return
        self.observed_total_tokens+=int(total)
        if self.observed_total_tokens>=self.max_total_tokens and not self.exceeded:
            self._mark("token_budget",f"达到 Token 预算上限（{self.max_total_tokens}；已观测 {self.observed_total_tokens}）")
    def snapshot(self):
        return {"max_usd":self.max_usd,"price_in":self.pricing.get("price_in"),"price_out":self.pricing.get("price_out"),"max_model_requests":self.max_model_requests,"max_total_tokens":self.max_total_tokens,
                "max_seconds":self.max_seconds,"requests_started":self.requests_started,
                "observed_total_tokens":self.observed_total_tokens,"elapsed_seconds":round(self.elapsed_seconds(),3),
                "exceeded":self.exceeded,"exceeded_code":self.exceeded_code,"reason":self.exceeded_message}

class TaskMetrics:
    def __init__(self,task_id,conversation_id="",workspace="",provider_id="",model="",provider_kind="",kind="agent",budget=None):
        self.task_id=task_id;self.conversation_id=conversation_id;self.workspace=workspace
        self.provider_id=provider_id;self.model=model;self.provider_kind=provider_kind;self.kind=kind
        self.budget=budget or TaskBudget()
        self.started_at=utc_now();self.started_mono=time.perf_counter()
        self.api_calls=0;self.successful_responses=0;self.rate_limited_responses=0;self.duplicate_model_requests_blocked=0
        self.retries=0;self.retry_wait_seconds=0.0;self.errors=0;self.error_types={}
        self.input_tokens=0;self.output_tokens=0;self.total_tokens=0
        self.cache_read_tokens=0;self.cache_miss_tokens=0;self.cache_write_tokens=0
        self.full_usage=True
        self.usage_responses=0;self.unknown_usage_responses=0;self.cache_reporting_responses=0
        self.first_text_ms=None;self.first_request_ms=None
        self.api_duration_ms=0.0;self._attempt_starts=[];self.finished=False;self.last_prompt_tokens=0
        self.finished_at=None;self.duration_ms=0;self.state=None;self.result_summary=""
    def before_attempt(self,request=None):
        self.budget.before_attempt()
        if request is not None:self.budget.constrain_request(request)
        start=time.perf_counter()
        if self.first_request_ms is None:self.first_request_ms=round((start-self.started_mono)*1000,2)
        self.api_calls+=1;self._attempt_starts.append(start)

    def on_text(self,text):
        from conversation_flow import visible_text
        if self.first_text_ms is None and self._attempt_starts and visible_text(text):
            self.first_text_ms=round((time.perf_counter()-self._attempt_starts[-1])*1000,2)
    def after_response(self,response):
        start=self._attempt_starts.pop() if self._attempt_starts else time.perf_counter()
        self.api_duration_ms+=max(0.0,(time.perf_counter()-start)*1000.0)
        code=response.status_code
        if code==429:self.rate_limited_responses+=1;return
        if code>=400:
            self.errors+=1;self.error_types["http_"+str(code)]=self.error_types.get("http_"+str(code),0)+1;return
        if not (200<=code<300):return
        self.successful_responses+=1
        try:
            # httpx transport responses are streaming until read; read() caches bytes so the caller can parse them again.
            response.read()
            payload=response.json()
        except Exception:payload=None
        usage=payload.get("usage") if isinstance(payload,dict) else None
        self._observe_usage(usage)

    def after_runtime_usage(self,usage):
        """An observed model completion, without inventing an HTTP status."""
        if self._attempt_starts:
            self.api_duration_ms+=max(0.0,(time.perf_counter()-self._attempt_starts.pop())*1000.0)
        self.successful_responses+=1
        self._observe_usage(usage)

    def _observe_usage(self,usage):
        parsed=parse_provider_usage(usage)
        self.budget.charge(parsed)
        if not parsed or parsed["prompt_tokens"] is None or parsed["completion_tokens"] is None:
            self.full_usage=False
        if not parsed:
            self.last_prompt_tokens=None
            self.unknown_usage_responses+=1;return
        self.usage_responses+=1
        prompt=parsed["prompt_tokens"] if parsed["prompt_tokens"] is not None else 0
        completion=parsed["completion_tokens"] if parsed["completion_tokens"] is not None else 0
        total=parsed["total_tokens"]
        if total is None:total=prompt+completion
        self.last_prompt_tokens=parsed["prompt_tokens"]
        self.input_tokens+=prompt;self.output_tokens+=completion;self.total_tokens+=total
        if parsed["cache_known"] and parsed["cache_read_tokens"] is not None and parsed["cache_miss_tokens"] is not None and parsed["prompt_tokens"] is not None:
            self.cache_reporting_responses+=1
            self.cache_read_tokens+=parsed["cache_read_tokens"] or 0
            self.cache_miss_tokens+=parsed["cache_miss_tokens"] or 0
            self.cache_write_tokens+=parsed["cache_write_tokens"] or 0
        self.budget.add_tokens(total)
        self.budget.warn_if_close()
    def after_transport_error(self,exc):
        start=self._attempt_starts.pop() if self._attempt_starts else time.perf_counter()
        self.api_duration_ms+=max(0.0,(time.perf_counter()-start)*1000.0)
        self.errors+=1;name=type(exc).__name__;self.error_types[name]=self.error_types.get(name,0)+1
    def on_retry(self,info):
        if not isinstance(info,dict):return
        if info.get("will_retry"):
            self.retries+=1;self.retry_wait_seconds+=float(info.get("delay") or 0)
    def finish(self,state,result):
        if self.finished:return self
        self.finished=True;self.finished_at=utc_now();self.duration_ms=round((time.perf_counter()-self.started_mono)*1000.0)
        self.state=state;self.result_summary=str(result or "")[:2000]
        return self
    def cache_stats_known(self):
        return self.usage_responses>0 and self.cache_reporting_responses==self.successful_responses
    def conversation_usage(self):
        return {"known":self.full_usage and self.usage_responses>0,"prompt_tokens":self.input_tokens,"completion_tokens":self.output_tokens,
                "total_tokens":self.total_tokens,"cache_read_tokens":self.cache_read_tokens,
                "cache_write_tokens":self.cache_write_tokens,"cache_miss_tokens":self.cache_miss_tokens,
                "cache_known":self.cache_stats_known(),"model_requests":self.api_calls,
                "unknown_requests":self.unknown_usage_responses,"api_calls":self.api_calls,"duplicate_model_requests_blocked":self.duplicate_model_requests_blocked,
                "retries":self.retries,"errors":self.errors,"unknown_usage_responses":self.unknown_usage_responses}
    def to_record(self):
        return {"task_id":self.task_id,"conversation_id":self.conversation_id,"workspace":self.workspace,
                "provider_id":self.provider_id,"provider_kind":self.provider_kind,"model":self.model,"kind":self.kind,
                "started_at":self.started_at,"finished_at":self.finished_at,"duration_ms":self.duration_ms,
                "api_duration_ms":round(self.api_duration_ms,1),"api_calls":self.api_calls,"duplicate_model_requests_blocked":self.duplicate_model_requests_blocked,
                "first_text_ms":self.first_text_ms,"first_request_ms":self.first_request_ms,
                "observed_output_tps":round(self.output_tokens*1000/self.api_duration_ms,2) if
                    self.api_duration_ms>0 and self.output_tokens and self.full_usage and not self.errors else None,
                "successful_responses":self.successful_responses,"rate_limited_responses":self.rate_limited_responses,
                "retries":self.retries,"retry_wait_ms":round(self.retry_wait_seconds*1000,1),"errors":self.errors,
                "error_types":dict(self.error_types),"input_tokens":self.input_tokens,"output_tokens":self.output_tokens,
                "total_tokens":self.total_tokens,"cache_read_tokens":self.cache_read_tokens,
                "cache_miss_tokens":self.cache_miss_tokens,"cache_write_tokens":self.cache_write_tokens,
                "usage_known":self.full_usage and self.usage_responses>0,"cache_stats_known":self.cache_stats_known(),
                "unknown_usage_responses":self.unknown_usage_responses,"last_prompt_tokens":self.last_prompt_tokens,"state":self.state,
                "result_summary":self.result_summary,"estimated_cost":self.budget.cost if self.budget.cost_known and self.usage_responses else None,"generation_speed_tps":None,"generation_speed_note":"供应商未提供独立生成耗时，未估算。",
                "cost_note":"USD · 用户提供的每百万输入/输出单价 × API usage，未计折扣" if self.budget.cost_known and self.usage_responses else "缺少完整实际用量或单价，费用未知。",
                "budget":self.budget.snapshot()}

class TaskMetricsStore:
    def __init__(self,directory):
        self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True);self._lock=threading.RLock()
    def _path(self,task_id):
        if not isinstance(task_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",task_id):raise ValueError("无效任务 ID")
        p=(self.directory/(task_id+".json")).resolve()
        if p.parent!=self.directory.resolve():raise ValueError("任务路径越界")
        return p
    def save(self,record):
        task_id=record.get("task_id");p=self._path(task_id)
        with self._lock:
            tmp=p.with_name(p.name+".tmp-"+str(os.getpid())+str(threading.get_ident()))
            tmp.write_text(json.dumps(record,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
            os.replace(tmp,p)
    def list(self,limit=30,conversation_id=None,workspace=None):
        limit=max(1,min(200,int(limit)));out=[]
        with self._lock:
            for path in self.directory.glob("*.json"):
                try:row=json.loads(path.read_text(encoding="utf-8-sig"))
                except Exception:continue
                if not isinstance(row,dict):continue
                if conversation_id and row.get("conversation_id")!=conversation_id:continue
                if workspace and row.get("workspace")!=workspace:continue
                out.append(row)
        out.sort(key=lambda r:str(r.get("started_at") or ""),reverse=True)
        return out[:limit]
