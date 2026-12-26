"""Honest build identity for UI diagnostics; not a release publication record."""
APP_VERSION="0.4.3.14beta"
# Notes belong to a specific installed version, not a network response.
RELEASE_NOTICE_VERSION="0.4.3.14beta"
RELEASE_NOTICE={
    "zh-CN":[
        "0.4.3.14beta 开发候选版，公开发布状态以 GitHub Releases 为准。",
        "取消固定的默认 4096 Token 输出限额；自动模式按照供应商公布的模型输出和上下文能力发送请求。原有非默认上限保留为自定义，明确硬预算仍执行。",
        "输出容量不是预计消费。只有实际用量和已验证的任务进展驱动默认分批，不中止正在正常返回的模型请求。",
        "修复 DeepSeek 等模型单次输出达到上限时，文档任务中断、继续又重复发送同一全文的问题。已确认输出截断时自动拆分未核验部分，保留已完成证据。",
        "最终摘要输出受限时自动尝试精简综合；仍不足则保留分段摘要与进度，不伪造完成。显式预算、权限与失败熔断不变。",
        "修复中文长 Word 被错误判断为预算耗尽。实际用量与估算分开记录，每次实际请求只结算一次。",
        "文档总结按模型上下文及硬件资源进行分段，追踪所选范围的完整覆盖；不再将默认调度阈值作为硬上限，用户明确的预算和权限仍严格执行。",
        "选定文档进度本地加密保存，用户核对后可在原工作区、模型和授权范围内继续剩余部分；不会将未完成任务标记为成功。",
        "GPT 订阅文本与普通 API 均使用分段调度和实际请求记账。订阅接口没有已验证的硬输出限制时，仍不会越过用户设置的硬预算。",
        "修复原生启动器在 Windows 11 被系统兼容层误报告为 Windows 8 的问题，恢复光学功能的系统版本判定。",
        "修复 Beta 与正式版之间的错误自动安装；跨渠道版本始终可独立下载安装，同渠道才允许自动替换。",
        "继承 .12 原生 LumeGlide.exe 启动器、桌宠及历史兼容修复。"
    ],
    "en":[
        "0.4.3.14beta development candidate; publication status is on GitHub Releases.",
        "Replaces the inherited 4096 default with adaptive provider-declared output capacity. Existing non-default custom limits and explicit hard budgets are preserved.",
        "An output allowance is not consumption. Soft scheduling follows actual usage and verified progress, without cancelling an in-flight response merely because the default batch time passed.",
        "Recovers provider-confirmed output truncation by splitting only unverified document ranges; old incomplete direct jobs resume via a new partition instead of resending the full document.",
        "Final synthesis retries a compact answer once; persistent limits preserve verified evidence, without false completion or exceeding explicit budgets.",
        "Fixes early budget pauses on long Chinese Word documents. Provider usage is separate from estimates; each dispatch settles once.",
        "Document synthesis adapts to context and resources, tracks selected coverage, and keeps explicit hard caps and permissions.",
        "Selected-document progress is locally encrypted and may resume after explicit review; incomplete work is never marked complete.",
        "The subscription text route now also uses partitioned synthesis and actual request accounting; an unverified output cap never overrides explicit hard constraints.",
        "Corrects the native host Windows version declaration so Windows 11 is not reported as Windows 8 compatibility mode and optical eligibility is evaluated correctly.",
        "Stable and Beta channel switches always use independent installation, even when the other channel is newer; automatic replacement stays within the current channel.",
        "Retains the .12 native launcher, companion and history compatibility fixes."
    ]
}
BUILD_ID="0.4.3.14beta+preview"
BUILD_DATE="2026-12-26"
LICENSE_STATUS="MIT"
PROJECT_HOMEPAGE="https://github.com/kiad2459/RyoLume"
ISSUE_TRACKER="https://github.com/kiad2459/RyoLume/issues"
UPDATE_CHANNEL="GitHub Releases · public and preview"
CONTRIBUTORS=["纸谢"]
