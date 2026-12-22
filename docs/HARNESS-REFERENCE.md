# Harness 源码参考记录

2026-12-23 读取 [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness/tree/9e7a0955611d0ce6ad198b8b750cbb90ee1d120b/packages) 的提交 9e7a0955611d0ce6ad198b8b750cbb90ee1d120b。下列路径相对于 packages。参考项目使用 MIT，版权归 DeepSeek。仅参考机制，没有引入其源码、界面或品牌。

| 文件 | 在该提交中观察到的机制 | RyoLume 适用范围及限制 |
|---|---|---|
| interaction/permission-presets/src/index.ts 127 | 预设、沙箱和审批策略分别更新 | 保留权限枚举，拆分工具判断与审批生命周期。没有新增 Windows 沙箱 |
| interaction/user-approval/src/index.ts 243、294 | 请求在派发前检查取消和策略。无法确认时拒绝 | 仅匹配当前任务和请求，拒绝不重放。禁止询问不等于同意执行 |
| core/tools/src/pipeline.ts 305 | 执行准备阶段先判定 allow、ask 或 cancel | Python 注册表串行派发，保留原有循环和范围检查 |
| client/ui-conversation/src/client/conversation/assembler.ts 255 | 事件按序列组织，记录需更新的节点 | 当前流式回答局部更新，完成才入档，不复制客户端技术栈 |
| client/ui-trajectory/src/client/timeline.ts 75 | 按轮次组织时序或时长 | 只展示已有工具与重试证据，不把普通等待当工具事件 |
| attachment/attachment/src/index.ts 135 | 对整批内容验证并保留顺序，支持引用已存图像 | 本项目处理文本、PDF 和 DOCX。复用本地解析，按批授权，不提供图像能力 |
| core/session/src/session.ts 29 | 有序事件与创建元数据分离 | 复用 JSON 历史，隔离供应商、工作区、权限和会话 |
| compaction/compaction/src/tool-pairing.ts 29 | 在调用和结果平衡的边界切分上下文 | 已完成的跨轮对话才被摘录，保留当前任务工具对 |
| compaction/compaction-tool-result-pruner/src/index.ts 77 | 依据字符量保留头尾，舍弃过长中段 | 日志保留状态、关键错误和位置，阈值用字符，不把字符数当 Token |
| llm/llm-pi-ai/src/stream.ts 24、52、269–304 | 区分正文、推理、工具及终止事件，识别断流 | 仅把公开正文流式传给 WebView2。工具参数完整解析后才能进入原有权限层，不推测缺失用量 |
| boot/plugin-manager/src/index.ts 150、255 | 安装前读取清单的包名、版本和来源，再解析用户配置所选集合 | 保持本地声明式插件与按次启用，没有引入包安装器或执行插件脚本 |

本地只读工具、SQLite 记忆、授权撤销和有限 HTTP 退避均沿用既有实现。真实模型行为和服务端缓存命中不能由源码或本地模拟推断。
