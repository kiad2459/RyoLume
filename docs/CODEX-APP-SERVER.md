# ChatGPT 订阅与本地 Codex 运行时

本页记录 0.4.1.07beta 的实验路径。原有[订阅登录](CHATGPT-PLAN.md)和文字预览继续可用。使用当前账号目录选择模型，点输入区的 Codex 可检查本地运行时，再选择“仅下一条”。检查过程不需要推理授权。明确点发送才会为这一轮使用订阅额度。要取消选择，再点一次 Codex。运行中点停止。

## 隔离与执行

1. 从 RyoLume 自己的 SIWC 动态注册取得授权。沿用已有加密的本地凭据与串行续期机制。运行时检测不打开账号令牌。任务开始前检查必要授权范围与有效期。在新的临时目录中启动经审核的 Windows x64 进程。只在该进程的环境变量中设置 ACCESS_TOKEN，拒绝沿用调用方的其他模型密钥、登录、项目配置和工具环境。程序不读取消费者客户端的登录文件。
2. 使用[官方的 SIWC 配置](https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server)，固定 Responses 地址，使用 stdio、HTTP 流式响应。initialize 成功后通知 initialized。model/list 仅用于运行时能力检查，模型必须与[当前账号列表](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)完全一致。不会自动替换模型或退回付费 API。只有真实完成的请求才能说明本次模型可用。
3. thread/start 使用一次性的 isolatedDynamicTools 线程，明确提供两类指令，环境为空。进入 turn/start 前核对模型、供应商、只读且无沙箱网络的配置、人工审批人和隔离标志。动态工具经当前版本的官方进程编码为 additional_tools。在子进程外由 RyoLume 现有工具注册层执行，逐项核对会话、权限、用户授权工作区与工具签名。原生提权、非登记工具、重复请求、错配会话、重定向模型和协议错误均中止。对话、附件问答不注入工作区工具。此路径暂不接入第三方扩展、图片、协作模式。
4. 仅在选定的账号、工作区、会话、模型、权限档位内签发一次性本地选择标识，15 分钟过期，与账号令牌无关。更改范围需重新检查，撤销权限或停止会中断任务。工作区发送授权按订阅配置与目录隔离。附件接收方仍在发送前显示。无授权时不向运行时发送本地内容。
5. 增量正文来自 item/agentMessage/delta，最终回复要求完整的 agentMessage 和完成态。turn/start 确认前可能已有通知，先有界暂存，再校验线程和本轮 ID。断线不重放。停止会发 turn/interrupt，退出时关闭管道，回收进程和临时目录。没有后台续跑或跨会话恢复 Codex 私有状态。RyoLume 本地历史规则保持不变。
6. 应用控制时长、可见请求步数、工具上限及已报告的 Token 预算。预算不足以继续时在工具执行前中断。Token 来自 thread/tokenUsage/updated。RPC 报告可能晚于当前工具请求，因此不能把观测上限当作精确的账单上限。任务中的请求计数是客户端观察到的推理步骤，无法独立审计服务端重试。取消不能撤销已完成操作，也不免除已发生的订阅用量。订阅额度以 [ChatGPT 用量页面](https://chatgpt.com/settings/usage)为准。

## 核验记录

- 2026-12-23 查阅 [App Server](https://learn.chatgpt.com/docs/app-server)、[长期任务](https://learn.chatgpt.com/docs/long-running-work)、[SIWC 限制](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)、[账号与会话](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)和[原生持续推理](https://developers.openai.com/api/docs/guides/persistent-reasoning)。网页版或官方交互界面的功能不自动推断为订阅接入权限。
- 已检查本机官方程序的 Windows 签名为有效的 OpenAI OpCo, LLC，版本 0.180.0-alpha.5，审核的 SHA-256 见 codex_transport.py。采用此版本实际导出的实验协议。运行时不随安装包分发，版本或哈希不匹配时保留文字预览并提示。后续修改白名单须先重新核验签名与协议兼容性。
- 实测独立线程拒绝 thread/goal/set、get、clear。模型目录列出 persistent 后，在该隔离配置下测试传入此档只得到 disabled，未观察到官方长期任务契约。Ultra 的请求也被换成 xhigh。两者不开放，不移除隔离来换取 Goal，不用循环代替。其他 API 的客户端限额任务仍单独提供。Fast 仅在账号和运行时都声明 priority 且用户选择后，向本轮指定优先级。未实测真实服务速度、计费或额度。
- 在仓库根目录运行 `python -B -m unittest test_codex_runtime test_plan_bridge test_chatgpt_plan` 复查异常与授权。另运行 `python -B benchmarks/codex_offline.py --out codex-check.json` 测试真实签名 CLI 与回环模拟服务。该命令需要匹配的本地官方程序。模拟回包仅用于验证协议。真实订阅推理为 **NOT_RUN**，须经用户单独授权。
