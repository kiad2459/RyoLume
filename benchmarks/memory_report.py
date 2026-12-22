"""Build an auditable paired report from captured samples. No network."""
import json
from pathlib import Path
from statistics import median

base=Path(__file__).resolve().parents[1]/"docs"/"evidence"/"memory"
before,after=[json.loads((base/f).read_text(encoding="utf8")) for f in ("baseline.json","after.json")]
for k in ("fixture","model","reasoning","mode"):
    assert before[k]==after[k]
a,b=before["samples"],after["samples"]
assert len(a)==len(b)==42
assert len({r["system"] for r in a+b})==len({r["tools"] for r in a+b})==1
for first,second in zip(a,b):
    for k in ("case","pair","phase","state"):
        assert first[k]==second[k]
    assert not first["correct"] or second["correct"]
    for r in (first,second):
        assert all(r[k] is None for k in ("input_tokens","output_tokens","cache_hit","cache_miss","estimated_usd"))

def table(case,phase):
    parts=[]
    for rows in (a,b):
        group=[r for r in rows if r["case"]==case and r["phase"]==phase]
        assert len(group)==3
        parts.append([sum(r["correct"] for r in group),sum(r["requests"] for r in group),
                     median(r["message_bytes"] for r in group),round(median(r["ms"] for r in group),1)])
    return " | ".join(str(x)+" → "+str(y) for x,y in zip(*parts))

lines=["# V0.2.1 与记忆候选版 · 离线配对验收","",
"真实供应商、真实缓存冷热、模型质量、人工模型答案评分均为 **NOT_RUN**。没有获批的付费测试预算。本次只评估本地机制和协议，不据此声称节省 Token、费用下降或模型质量持平。","",
"使用本地固定响应端 fixed-v1、严格确认、原四个工具、相同系统提示和文件输入。配置均为 medium，模拟端没有推理能力声明，能力门控不发送该参数。每类三对，cold 为新临时配置及工作区，warm 为同一实例恢复相同文件和历史后的第二轮。重置执行授权。HTTP 桩不模拟缓存，也不返回 usage。首轮可能包含模块加载，耗时只代表本机。","",
"所有数字按 03b9a86 → 记忆候选版 排列。每行三个样本。消息字节为同一样本内捕获的 messages 数组集合按 UTF-8 JSON 序列化后的长度，不含 HTTP 头及工具定义。","",
"| 任务 | 本地轮次 | 满足断言 / 3 | 请求合计 | 消息字节中位数 | 耗时中位数 ms |","|---|---|---:|---:|---:|---:|"]
for k,label in zip(dict.fromkeys(r["case"] for r in a),["读取代码","实现函数","修复函数","长对话接续","项目偏好","拒绝写入","取消并恢复"]):
    for phase in ("cold","warm"):
        lines.append(f"| {label} | {phase} | {table(k,phase)} |")
lines.extend(["",f"满足脚本断言 {sum(x['correct'] for x in a)}/42 → {sum(x['correct'] for x in b)}/42。实际回环模型请求次数 {sum(x['requests'] for x in a)} → {sum(x['requests'] for x in b)}。","",
"输入 Token、输出 Token、缓存命中量、未命中量、命中率、每成功任务估算费用均为未知。独立的 [合成 usage 验证](evidence/memory/efficiency.json) 只用于检查计量，不代入此表。","",
"## 断言与复核边界","",
"读取检查工具回传的减法源码，未评判自然语言理解。实现与修复要求真实写入文件逐字符合预期、取得审批并通过函数断言。拒绝及取消检查禁止生成的文件不存在，恢复用新任务验证。长对话检查首轮接口标识、禁止上传和最新指示同时到达 HTTP 请求。项目偏好由用户预置同一事实，基线没有记忆入口，候选版显式同意后检查文本。后两项是能力覆盖，不能用作同质量模型胜率。","",
"逐项复核观察到，压缩合并了重复的占位回复并保留前后约束，记忆匹配会增加必要的消息字节。其余五类的请求量没有下降。样本是固定脚本，不能证明真实模型在代码理解、复杂修复或长对话中的质量。","",
"## 复现","",
"保留同级 Plume-v0.2.1 工作树或选择 03b9a86 的独立检出目录。使用候选版依赖和项目根目录的 PYTHONPATH，运行以下命令。","","    python benchmarks/memory_pair.py --root ../Plume-v0.2.1 --out docs/evidence/memory/baseline.json","    python benchmarks/memory_pair.py --root . --out docs/evidence/memory/after.json","    python benchmarks/memory_report.py","",
"[原版样本](evidence/memory/baseline.json) · [候选样本](evidence/memory/after.json) · [基线协议](evidence/memory/before-protocol.json)","",
"真实复验需先确认供应商、模型版本、推理档位、单价和总预算。以随机交替顺序运行同快照对照，保留真实 usage、失败样本、缓存字段及盲审结果。服务端缓存状态无证据时仍应记未知。"])
(base.parents[1]/"MEMORY-BENCHMARK.md").write_text("\n".join(lines)+"\n",encoding="utf8")
