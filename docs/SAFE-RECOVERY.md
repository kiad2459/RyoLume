# 安全恢复中断任务（实验候选）

普通有工具执行的 Agent 任务中断后，在对话输入框上方显示恢复卡片；仅在确有中断记录时出现。界面显示已记录的可能操作数和未观察到结果数，不公开命令、文件名、内容或账号。打开历史会话也可查询，但普通已完成会话不反复读取日志。用户点击“恢复任务”才继续，不向模型自动提交任务，不动当前草稿。

恢复前校验原会话、原模型/供应商、工作区、权限与原任务指纹，拒绝附加附件、扩展或不匹配的范围。日志不存在、损坏或无法核实则不给恢复按钮；无 checkpoint 的 /resume 不调用模型。恢复中的每个新的操作仍依原权限正常审批。

旧版已有精确操作指纹防重放。此候选在保持旧日志兼容的基础上，增加对文件写入、文档创建和批量移动的规范化目标指纹：即使模型改变文件路径字母大小写、相对/绝对路径形式或修改同一个目标的内容，也不把它当成新的无害操作。原任务触及的源/目的文件先检查实际结果，拒绝自动再次修改；确需修改需用户明确下达新任务。日志只保存哈希，不保存文件路径或内容。

真实隔离 Windows 窗口 + 模拟模型断线：本机实际写入后终止，恢复卡出现，切换权限禁用恢复，损坏日志拒绝恢复，草稿保护，实际回读原文件同时拒绝改变内容的重写，任务完成后清除 checkpoint。此证据不代表公网模型推理或复杂断网网络环境已全覆盖；任意 PowerShell 的语义等价命令不能由此算法识别，保持原有精确指纹和审批。


### Durable local file receipts

Native task checkpoints persist verified output metadata (relative path, size, SHA-256) and complete move-batch provenance before the tool returns. On explicit scoped resume, all carried move destinations and source absence are rechecked; missing or changed files pause the task. Receipts remain local, and the write-ahead journal still stores only fingerprints. A failure to persist evidence or an inherited uncertain mutation requires review rather than automatic replay. Older checkpoints without durable receipts remain compatible but cannot prove completed moves. Process-restart behavior is tested; full power-loss durability is not guaranteed.
