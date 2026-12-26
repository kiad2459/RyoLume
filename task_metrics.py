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

SOFT_DEFAULTS = {"max_model_requests":12, "max_total_tokens":50000, "max_seconds":300}
GUARD_DEFAULTS = {"maxInputTokensPerTask":60000, "maxSteps":20, "maxWallTimeMs":120000}


def explicit_limits(budgets, guard, saved=()):
    """A pre-.13 non-default value is a user limit even without provenance."""
    hard = set(saved if isinstance(saved,(list,tuple,set)) else ())
    for settings,defaults in ((budgets,SOFT_DEFAULTS),(guard,GUARD_DEFAULTS)):
        hard.update(k for k,v in defaults.items() if settings.get(k,v) != v)
    return sorted(hard & (SOFT_DEFAULTS.keys() | GUARD_DEFAULTS.keys()))


class TaskBudget:
    """One synchronized attempt ledger. Estimation is never provider usage.

    The legacy positional API limits observed usage. Desktop callers supply
    persisted hard-limit provenance for preflight. Default batches can advance
    only on new evidence. They never authorize side effects or change models.
    """
    def __init__(self,max_model_requests=12,max_total_tokens=50000,max_seconds=300,clock=time.perf_counter,
                 *,pricing=None,warn=None,hard=None,guard=None,source="legacy"):
        self.lock=threading.RLock()
        self.pricing=pricing or {}
        self.max_usd=self.pricing.get("max_usd",0)
        self.cost=0.0
        self.cost_known=all(self.pricing.get(k) is not None for k in ("price_in","price_out"))
        if self.max_usd and not self.cost_known:raise ValueError("Missing price")
        self.warn=warn
        self.warned=set()
        self.clock=clock
        self.started=clock()
        self.elapsed_base=0
        self.max_model_requests=max(1,int(max_model_requests))
        self.max_total_tokens=max(1,int(max_total_tokens))
        self.max_seconds=float(max_seconds)
        self.source=source
        self.hard=set(SOFT_DEFAULTS if hard is None else hard)
        self.preflight=hard is not None
        self.max_input=0
        self.step_limit=0
        self.requests_started=self.observed_total_tokens=self.estimated_tokens=0
        self.input_charged=self.estimated_input=self.estimated_output=0
        self.uncertain=self.unknown_attempts=0
        self.exceeded=False
        self.exceeded_code=None
        self.exceeded_message=""
        self.pending={}
        self.events=[]
        self.sequence=self.progress=self.batches=self.continuation=0
        self.batch_start=self.batch_calls=self.batch_tokens=0
        self.last_progress=0
        self.phase="READY"
        self.granted=False
        self.before_send=None
        self.task_id=self.provider_id=self.model=""
        self.configure_guard(guard or {})

    @classmethod
    def from_settings(cls,budgets,guard=None,*,hard=(),persistent=False,**kwargs):
        limits=explicit_limits(budgets,guard or {},hard)
        if persistent:limits=list(set(limits) | SOFT_DEFAULTS.keys())
        return cls(**{k:budgets.get(k,v) for k,v in SOFT_DEFAULTS.items()},guard=guard,hard=limits,
                   source="persistent" if persistent else "profile",**kwargs)

    def configure_guard(self,guard):
        with self.lock:
            if self.continuation:return
            self.hard.update(explicit_limits({},guard))
            if "maxInputTokensPerTask" in self.hard:
                self.max_input=guard.get("maxInputTokensPerTask") or self.max_input
            if "maxSteps" in self.hard:
                self.step_limit=guard.get("maxSteps") or self.step_limit
            if "maxWallTimeMs" in self.hard and guard.get("maxWallTimeMs"):
                seconds=guard["maxWallTimeMs"]/1000
                self.max_seconds=min(self.max_seconds,seconds) if "max_seconds" in self.hard else seconds
                self.hard.add("max_seconds")

    def elapsed_seconds(self):
        return self.elapsed_base+max(0.,self.clock()-self.started)

    def remaining_seconds(self):
        base=0 if "max_seconds" in self.hard else self.batch_start
        return max(0.,base+self.max_seconds-self.elapsed_seconds())

    def _mark(self,code,message):
        if not self.exceeded:
            self.exceeded=True
            self.exceeded_code=code
            self.exceeded_message=message
            self.phase="PAUSED_BUDGET" if code!="no_progress" else "LOOP_GUARD"
        return BudgetExceeded(self.exceeded_code,self.exceeded_message)

    def _warn(self,key,text):
        if key in self.warned:return
        self.warned.add(key)
        if self.warn:
            try:self.warn(text)
            except Exception:pass

    @property
    def used(self):
        return self.observed_total_tokens+self.estimated_tokens

    def warn_if_close(self):
        for key,name,current,cap in (("max_model_requests","requests",self.requests_started,self.max_model_requests),
                ("max_total_tokens","tokens",self.used,self.max_total_tokens),
                ("max_seconds","seconds",self.elapsed_seconds(),self.max_seconds),
                ("max_usd","USD",self.cost,self.max_usd)):
            if cap and current>=cap*.8:
                label="预算提醒 / Budget" if key in self.hard or key=="max_usd" else "分批处理 / Adaptive"
                self._warn(name,f"{label} · {name} {current:g} / {cap:g}")

    def verified_progress(self):
        """Only the local verifier may advance this, never a model assertion."""
        with self.lock:
            self.progress+=1
            self.phase="VERIFY_PROGRESS"
            self._adapt()

    def _adapt(self,forecast=0):
        changed=self.progress>self.last_progress
        if (("max_model_requests" not in self.hard and self.requests_started-self.batch_calls>=self.max_model_requests)
            or ("max_seconds" not in self.hard and not self.remaining_seconds())
            or ("max_total_tokens" not in self.hard and self.used+forecast-self.batch_tokens>=self.max_total_tokens)):
            self.phase="ADAPT"
            if changed:
                self.batches+=1
                self.batch_calls=self.requests_started
                self.batch_start=self.elapsed_seconds()
                self.batch_tokens=self.used
                self.last_progress=self.progress
            self._warn("adapt","已按进度重新分批，保留已完成证据。 / Processing in bounded batches.")

    def should_stop(self):
        with self.lock:
            self.warn_if_close()
            if self.exceeded:return True
            if not self.remaining_seconds():
                # A soft batch scheduling threshold must not interrupt an
                # in-flight response. Transport idle timeout and cancellation
                # still apply; explicit wall-time limits remain hard.
                if "max_seconds" not in self.hard and any(p["sent"] for p in self.pending.values()):
                    return False
                self._adapt()
                if not self.remaining_seconds():
                    self._mark("time_budget",f"达到本批任务时长上限（{self.max_seconds:g} 秒）")
            return self.exceeded

    def ensure_next_request(self):
        with self.lock:
            self._adapt()
            if self.should_stop():raise BudgetExceeded(self.exceeded_code,self.exceeded_message)
            count=self.requests_started+sum(not p["sent"] for p in self.pending.values())
            if self.step_limit and count>=self.step_limit:
                raise self._mark("budget_steps",f"达到指定步骤上限（{self.step_limit}）")
            if "max_model_requests" in self.hard:
                if count>=self.max_model_requests:
                    raise self._mark("request_budget",f"达到模型请求预算上限（{self.max_model_requests} 次）")
            elif count-self.batch_calls>=self.max_model_requests:
                raise self._mark("no_progress","本批请求没有新的已验证进度，已停止重复调用。")
            if "max_total_tokens" in self.hard and self.used>=self.max_total_tokens:
                raise self._mark("token_budget",f"达到 Token 预算上限（{self.max_total_tokens}）")

    def check_retry_delay(self,delay):
        self.ensure_next_request()
        if delay>=self.remaining_seconds():
            raise self._mark("time_budget","限流等待将超出剩余任务时间，已停止重试")

    def before_attempt(self):
        # Legacy callers with no payload. Metered transports use reserve+dispatch.
        with self.lock:
            self.ensure_next_request()
            self.requests_started+=1
            self.warn_if_close()

    def constrain_request(self,request):
        if "max_seconds" not in self.hard:return
        remaining=self.remaining_seconds()
        ext=request.extensions.get("timeout")
        if isinstance(ext,dict):
            request.extensions["timeout"]={k:max(.001,min(float(v),remaining)) if isinstance(v,(int,float)) else v
                                           for k,v in ext.items()}

    def _reserved(self):
        return sum(p["input"] for p in self.pending.values()),sum(p["output"] for p in self.pending.values())

    def _room(self,incoming):
        pending_in,pending_out=self._reserved()
        available=None
        if self.max_input and self.input_charged+pending_in+incoming>self.max_input:
            raise self._mark("budget_tokens",f"预计输入超过用户设置的输入上限 {self.max_input} Token")
        if self.preflight and "max_total_tokens" in self.hard:
            available=self.max_total_tokens-self.used-pending_in-pending_out-incoming
            if available<1:
                raise self._mark("token_budget",f"本次预计输入 {incoming} Token，剩余硬预算不足")
        if self.max_usd:
            if not self.cost_known:raise self._mark("cost_budget","缺少实际用量，已停止后续请求")
            credit=(self.max_usd-self.cost)*1_000_000-self.pricing["price_in"]*(pending_in+incoming)
            rate=self.pricing["price_out"]
            if credit<0 or (rate and credit<rate*(pending_out+1)):
                raise self._mark("cost_budget","剩余费用不足以提交本次请求")
            if rate:
                count=int(credit/rate)-pending_out
                available=min(count,available) if available is not None else count
        return available

    def reserve(self,payload,*,adjustable=False):
        from token_estimation import estimate_request
        body=payload if isinstance(payload,dict) else {}
        incoming,method=estimate_request(body,self.model) if payload is not None else (0,"runtime")
        field=next((k for k in ("max_completion_tokens","max_tokens","max_output_tokens")
                    if type(body.get(k)) is int and body[k]>0),None)
        requested=body[field] if field else 0
        with self.lock:
            self.ensure_next_request()
            self.phase="PLAN"
            self._adapt(incoming)  # A transport ceiling is not forecast consumption.
            room=self._room(incoming)
            if payload is not None and room is not None and (not field or requested>room):
                if not field or not adjustable or room<min(requested,64):
                    code="cost_budget" if self.max_usd else "token_budget"
                    raise self._mark(code,"无法在剩余硬预算内预留本次输出，尚未发送该请求。")
                requested=room
            self.sequence+=1
            aid=f"{self.task_id or 'model'}:{self.sequence}"
            self.pending[aid]={"id":aid,"input":incoming,"output":requested,"method":method,
                               "sent":False,"field":field}
            self.phase="REQUEST_RESERVED"
            return aid

    def dispatch(self,aid):
        with self.lock:
            row=self.pending[aid]
            if row["sent"]:raise RuntimeError("Attempt already dispatched")
            if self.should_stop():
                self.release(aid)
                raise BudgetExceeded(self.exceeded_code,self.exceeded_message)
            row["sent"]=True
            self.requests_started+=1
            self.phase="DISPATCHED"
            if self.before_send:
                try:self.before_send()
                except BaseException:
                    self.requests_started-=1
                    row["sent"]=False
                    self.release(aid)
                    raise
            self.warn_if_close()
            if self.preflight and "max_total_tokens" in self.hard:
                committed=self.used+sum(self._reserved())
                if committed>=.8*self.max_total_tokens:
                    self._warn("reserve",f"含预计预留 {committed} / {self.max_total_tokens} Token")

    def _record(self,row,status):
        self.events.append({**row,"status":status})
        del self.events[:-64]

    def release(self,aid,status="not_sent"):
        with self.lock:
            row=self.pending.pop(aid,None)
            if row is None:return False
            self._record(row,status)
            if not self.exceeded:self.phase="READY"
            return True

    def settle(self,aid,parsed=None,*,estimated_output=0,status="ok"):
        """CAS on attempt ID. Rejected requests and ambiguous sends differ."""
        with self.lock:
            row=self.pending.get(aid)
            if row is None:return False
            if not row["sent"] or status in ("not_sent","rejected","rate_limited"):
                return self.release(aid,status)
            self.pending.pop(aid)
            self.phase="SETTLED"
            p=parsed or {}
            i,o,total=p.get("prompt_tokens"),p.get("completion_tokens"),p.get("total_tokens")
            # A total-only report still settles total usage exactly.
            inp=i if i is not None else row["input"]
            out=o if o is not None else estimated_output
            self.input_charged+=inp
            if i is None:self.estimated_input+=inp
            if o is None:self.estimated_output+=out
            if total is not None:
                self.observed_total_tokens+=max(total,(i or 0)+(o or 0))
            else:
                self.observed_total_tokens+=(i or 0)+(o or 0)
                self.estimated_tokens+=(inp if i is None else 0)+(out if o is None else 0)
            if i is None or o is None:
                self.unknown_attempts+=1
            if status=="uncertain":
                self.uncertain+=1
            row.update(actual_input=i,actual_output=o,actual_total=total,
                       estimated_output=out if o is None else None)
            self._record(row,status)
            self.charge(parsed)
            if self.max_input and self.input_charged>=self.max_input:
                self._mark("budget_tokens","已用完指定的输入预算")
            if "max_total_tokens" in self.hard and self.used>=self.max_total_tokens:
                self._mark("token_budget",f"达到任务上限（{self.max_total_tokens} Token）")
            if self.preflight and "max_total_tokens" in self.hard and total is None:
                self._mark("token_budget","已发送请求，但供应商未报告完整用量，无法确认剩余硬预算。")
            if not self.exceeded:self.phase="VERIFY_PROGRESS"
            return True

    def charge(self,parsed):
        if not parsed or parsed["prompt_tokens"] is None or parsed["completion_tokens"] is None:
            self.cost_known=False
        if self.cost_known:
            self.cost+=(self.pricing["price_in"]*parsed["prompt_tokens"]+
                        self.pricing["price_out"]*parsed["completion_tokens"])/1_000_000
        if self.max_usd and (not self.cost_known or self.cost>=self.max_usd):
            self._mark("cost_budget","费用已达上限或缺少实际用量，已停止后续请求")
        self.warn_if_close()

    def add_tokens(self,total):
        if not total or total<0:return
        with self.lock:
            self.observed_total_tokens+=int(total)
            if "max_total_tokens" in self.hard and self.used>=self.max_total_tokens:
                self._mark("token_budget",f"达到 Token 预算上限（{self.max_total_tokens}）")

    def checkpoint(self):
        """Persist counters and limits, never message bodies or request headers."""
        with self.lock:
            data=self.snapshot()
            data.pop("attempts",None)
            data.update(max_input=self.max_input,step_limit=self.step_limit,known_cost=self.cost_known,
                        cost=self.cost,granted=self.granted,sequence=self.sequence,
                        pending=sum(bool(p["sent"]) for p in self.pending.values()))
            return data

    def restore(self,saved,*,extension=None):
        """Restore only after the caller has verified the same read-only job.

        A user can tighten a limit while paused. The old hard cap otherwise
        sticks until a specific one-task increment is explicitly confirmed.
        """
        with self.lock:
            if self.requests_started or self.pending:raise ValueError("Task already active")
            self.granted=saved["granted"]
            self.continuation=saved["continuation"]+1
            self.progress=saved["progress"]
            self.sequence=saved["sequence"]
            self.last_progress=self.progress
            self.observed_total_tokens=saved["observed_total_tokens"]
            self.estimated_tokens=saved["estimated_tokens"]
            self.estimated_input=saved["estimated_input"]
            self.estimated_output=saved["estimated_output"]
            self.input_charged=saved["input_charged"]
            self.requests_started=self.batch_calls=saved["requests_started"]
            self.batch_tokens=self.used
            self.batches=saved["batches"]+1
            self.unknown_attempts=saved["unknown_attempts"]
            self.uncertain=saved["uncertain"]
            self.elapsed_base=self.batch_start=saved["elapsed_seconds"]
            self.cost=saved["cost"]
            if (saved["max_usd"] or self.max_usd) and (
                    not saved["known_cost"] or self.pricing.get("price_in")!=saved["price_in"] or
                    self.pricing.get("price_out")!=saved["price_out"]):
                raise ValueError("无法核对费用上限或计价已改变，请检查预算与价格。")
            self.cost_known=self.cost_known and saved["known_cost"]
            for field in SOFT_DEFAULTS:
                if field in saved["hard"]:
                    old=saved[field]
                    setattr(self,field,min(old,getattr(self,field)) if field in self.hard else old)
            for field in ("step_limit","max_input","max_usd"):
                if saved[field]:
                    setattr(self,field,min(saved[field],getattr(self,field) or saved[field]))
            self.hard.update(saved["hard"])
            if saved["pending"]:
                self.unknown_attempts+=saved["pending"]
                self.uncertain+=saved["pending"]
                self.estimated_input+=saved["reserved_input"]
                self.estimated_tokens+=saved["reserved_input"]
                self.input_charged+=saved["reserved_input"]
                self.cost_known=False
            if ((saved["pending"] or saved["uncertain"] or saved["unknown_attempts"]) and
                    (self.max_usd or self.max_input or "max_total_tokens" in self.hard)):
                raise ValueError("上次已发送但用量未确认，不能自动越过硬预算。")
            if extension:
                field,amount=extension
                if (self.granted or field not in ("max_total_tokens","max_input","max_model_requests",
                    "step_limit","max_seconds","max_usd") or not getattr(self,field) or
                    type(amount) not in (int,float) or not 0<amount<=2_000_000):
                    raise ValueError("Invalid budget increment")
                setattr(self,field,getattr(self,field)+amount)
                self.granted=True
            self.source="continuation"

    def snapshot(self):
        with self.lock:
            reserved_in,reserved_out=self._reserved()
            return {"max_usd":self.max_usd,"price_in":self.pricing.get("price_in"),"price_out":self.pricing.get("price_out"),
                    "max_model_requests":self.max_model_requests,"max_total_tokens":self.max_total_tokens,
                    "max_seconds":self.max_seconds,"requests_started":self.requests_started,
                    "observed_total_tokens":self.observed_total_tokens,"elapsed_seconds":round(self.elapsed_seconds(),3),
                    "exceeded":self.exceeded,"exceeded_code":self.exceeded_code,"reason":self.exceeded_message,
                    "phase":self.phase,"hard":sorted(self.hard),"source":self.source,"dispatched":bool(self.requests_started),
                    "input_charged":self.input_charged,"estimated_tokens":self.estimated_tokens,
                    "estimated_input":self.estimated_input,"estimated_output":self.estimated_output,
                    "unknown_attempts":self.unknown_attempts,"uncertain":self.uncertain,
                    "reserved_input":reserved_in,"reserved_output":reserved_out,"attempts":list(self.events),
                    "remaining_tokens":max(0,self.max_total_tokens-self.used-reserved_in-reserved_out) if "max_total_tokens" in self.hard else None,
                    "continuation":self.continuation,"progress":self.progress,"batches":self.batches}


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
        self.api_duration_ms=0.0;self._attempt_starts={};self.finished=False;self.last_prompt_tokens=0
        self.finished_at=None;self.duration_ms=0;self.state=None;self.result_summary=""
        self.budget.task_id=task_id
        self.budget.provider_id=provider_id
        self.budget.model=model
        self._lock=threading.RLock()

    def before_attempt(self,request=None,*,payload=None):
        """Called on every transport attempt, including 429 re-dispatch."""
        if request is not None and payload is None:
            payload=json.loads(request.content)
        with self._lock:
            aid=self.budget.reserve(payload,adjustable=request is not None)
            try:
                if request is not None:
                    self.budget.constrain_request(request)
                    reservation=self.budget.pending[aid]
                    field=reservation["field"]
                    if field and reservation["output"]!=payload[field]:
                        request.extensions["budget_limit"]=(field,reservation["output"])
                self.budget.dispatch(aid)
            except BaseException:
                self.budget.release(aid)
                raise
            start=time.perf_counter()
            if self.first_request_ms is None:self.first_request_ms=round((start-self.started_mono)*1000,2)
            self.api_calls+=1
            self._attempt_starts[aid]=start
            return aid

    def on_text(self,text):
        from conversation_flow import visible_text
        if self.first_text_ms is None and self._attempt_starts and visible_text(text):
            self.first_text_ms=round((time.perf_counter()-next(reversed(self._attempt_starts.values())))*1000,2)

    def _take(self,attempt_id):
        if attempt_id is None:
            if len(self._attempt_starts)!=1:return None
            attempt_id=next(iter(self._attempt_starts))
        start=self._attempt_starts.pop(attempt_id,None)
        if start is None:return None
        self.api_duration_ms+=max(0.,time.perf_counter()-start)*1000
        return attempt_id

    def after_response(self,response,attempt_id=None):
        from token_estimation import estimate_response
        try:
            response.read()
            payload=response.json()
        except Exception:payload=None
        usage=payload.get("usage") if isinstance(payload,dict) else None
        parsed=parse_provider_usage(usage)
        with self._lock:
            aid=self._take(attempt_id)
            if not aid:return
            code=response.status_code
            if code==429:self.rate_limited_responses+=1
            elif code>=400:
                self.errors+=1
                self.error_types["http_"+str(code)]=self.error_types.get("http_"+str(code),0)+1
            if not 200<=code<300 and not parsed:
                status="rate_limited" if code==429 else "uncertain" if code>=500 or code==408 else "rejected"
                self.budget.settle(aid,status=status)
                if status=="uncertain":
                    self.full_usage=False
                    self.unknown_usage_responses+=1
                return
            if 200<=code<300:self.successful_responses+=1
            estimate=estimate_response(payload) if not parsed or parsed["completion_tokens"] is None else 0
            self.budget.settle(aid,parsed,estimated_output=estimate)
            self._observe_usage(parsed)
            return usage

    def after_runtime_usage(self,usage,attempt_id=None):
        """An observed model completion, without inventing an HTTP status."""
        with self._lock:
            aid=self._take(attempt_id)
            if not aid:return
            self.successful_responses+=1
            parsed=parse_provider_usage(usage)
            self.budget.settle(aid,parsed)
            self._observe_usage(parsed)

    def _observe_usage(self,parsed):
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
    def after_transport_error(self,exc,attempt_id=None):
        with self._lock:
            aid=self._take(attempt_id)
            if not aid:return
            self.errors+=1
            name=type(exc).__name__
            self.error_types[name]=self.error_types.get(name,0)+1
            status="not_sent" if name in ("ConnectTimeout","ConnectError","PoolTimeout") else "uncertain"
            self.budget.settle(aid,status=status)
            if status=="uncertain":
                self.full_usage=False
                self.unknown_usage_responses+=1
    def on_retry(self,info):
        if not isinstance(info,dict):return
        if info.get("will_retry"):
            self.retries+=1;self.retry_wait_seconds+=float(info.get("delay") or 0)
    def finish(self,state,result):
        if self.finished:return self
        for aid in list(self._attempt_starts):
            self.after_transport_error(RuntimeError("Missing end of attempt"),aid)
        if not self.budget.exceeded:self.budget.phase=state.upper()
        self.finished=True;self.finished_at=utc_now();self.duration_ms=round((time.perf_counter()-self.started_mono)*1000.0)
        self.state=state;self.result_summary=str(result or "")[:2000]
        if getattr(self,"governance",None) is not None:
            try:
                mapping={"request_budget":"budget_steps","token_budget":"budget_tokens","time_budget":"budget_wall_time"}
                self.governance.finish(state=="complete",mapping.get(self.budget.exceeded_code,""))
            except Exception:self.governance.fail_open()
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
        try:guard_record=self.governance.snapshot() if getattr(self,"governance",None) is not None else {}
        except Exception:guard_record={}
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
                "budget":self.budget.snapshot(),
                "agent_guard":guard_record}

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
