"""Loop/progress guard for repeated tool calls and identical errors."""
from __future__ import annotations
import hashlib
import json
import time

class LoopDetected(RuntimeError):
    pass

class LoopGuard:
    def __init__(self,repeat_limit=2,warning_limit=2,error_limit=2,clock=time.monotonic,idle_seconds=90):
        self.repeat_limit=max(2,int(repeat_limit));self.warning_limit=max(1,int(warning_limit));self.error_limit=max(2,int(error_limit))
        self._counts={};self._error_counts={};self.state_version=0
        self.warnings=0;self.duplicates_skipped=0;self.same_error_events=0
        self.clock=clock;self.last_progress=clock();self.idle_seconds=idle_seconds
        self.stalled=0
        self.outputs=set()
        self.halted=False;self.reason=""
    @staticmethod
    def signature(action):
        try:return json.dumps(action,ensure_ascii=False,sort_keys=True,separators=(",",":"))
        except (TypeError,ValueError):return repr(action)
    def _warn(self,message,halt=False):
        self.warnings+=1
        if halt or self.warnings>=self.warning_limit:
            self.halted=True;self.reason="检测到重复工具调用或相同错误且没有带来进展，任务已暂停。请调整指令、范围或方法后再继续。"
            return ("任务已暂停："+self.reason,True)
        return (message,False)
    def before(self,action):
        if self.halted:return ("任务已暂停："+self.reason,True)
        name=action.get("action")
        signature=self.signature(action)
        key=(signature,"write") if name in {"write_file","create_document","organize_files"} else (signature,self.state_version)
        count=self._counts.get(key,0)+1;self._counts[key]=count
        if count<self.repeat_limit:return None
        self.duplicates_skipped+=1
        if name in {"read_file","list_files"}:
            return self._warn("检测到重复工具调用，已跳过本次执行。请使用已有结果，或读取其他文件 / 行范围后继续。")
        if name=="write_file":
            return self._warn("检测到相同写入重复，已跳过本次执行。请检查先前写入结果并继续，不要重复提交相同修改。")
        if name=="run_command":
            return self._warn("检测到相同状态下的重复命令，已跳过本次执行。请改变策略或总结已有结果。")
        return self._warn("检测到重复工具调用，已跳过本次执行。请调整策略后继续。")
    def after(self,action,result):
        text=str(result or "")
        if action.get("action") in ("write_file","create_document","organize_files") and text.startswith(("已写入","已创建并回读","已移动")):
            self.state_version+=1
        outcome=hashlib.sha256(text.encode("utf8","replace")).digest()
        self.stalled=self.stalled+1 if outcome in self.outputs or not text.strip() else 0
        self.outputs.add(outcome)
        if not self.stalled:self.last_progress=self.clock()
        if self.stalled>=4 or (self.stalled and self.clock()-self.last_progress>=self.idle_seconds):
            return self._warn("连续工具调用没有新结果",halt=True)
        is_error=(text.startswith("操作失败：") or "用户拒绝" in text or text.startswith("只读规划模式：")
                  or text.startswith("预览后文件变化") or (text.startswith("EXIT ") and not text.startswith("EXIT 0")))
        if is_error:
            digest=hashlib.sha256(text[:1000].encode("utf-8","replace")).hexdigest()[:16]
            key=digest;self._error_counts[key]=self._error_counts.get(key,0)+1
            if self._error_counts[key]>=self.error_limit:
                self.same_error_events+=1
                message,halt=self._warn("检测到相同错误重复出现。请先查看错误信息并调整参数、路径或方案，不要重复相同调用。")
                return ("任务已暂停："+self.reason,True) if halt else (message,False)
        return None
