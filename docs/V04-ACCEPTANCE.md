# 0.4.0-preview.1 · 本机验收

2026-12-23，Windows x64，屏幕缩放 150%。源码回退点为本地 58a195f。未公开发布。测试使用临时配置、回环 HTTP、独立示例 MCP 和可清理工作区。没有使用用户文件或真实供应商密钥。

## 回归

- 133 项 unittest、5 项离线端到端、3 项模拟协议及 133 项真实 WebView2 窗口检查通过。[通过项索引](evidence/v04/checks.json)
- 700×520 和常规窗口、明暗主题、键盘焦点与菜单、模型切换、本地手动命令、连续审批、撤销、消息格式、MCP、记忆与托盘均有测试覆盖。流式用例把服务端第二段锁住，直到第一段在真实窗口出现，再放行结束事件。另一次在等待第二段时停止。
- 开发中暴露并处理过终端轨迹丢失、撤销与拒绝并发、权限列表焦点丢失。完整本机日志独立保存。通过项索引避开了机器绝对路径和用户目录。

## 速度基线

同一个固定 DOCX 含 230 个段落和文末 END_74，回环服务等待 240 毫秒，流式模式分三段。两版使用相同的 deepseek-flash 标识、high 推理参数、同一工具集（空）、逐项审批和新会话。三轮交替运行，每版每轮新进程一个冷样本及五个热样本。下表为中位数，单位毫秒，阶段时间有包含关系，不能求和。[原始记录](evidence/v04/latency.json)

| 版本与进程 | 本地解析 | 摘录及附件序列化 | 请求到达 | HTTP 时长 | 首次可见正文事件 | 完整回复 |
|---|---:|---:|---:|---:|---:|---:|
| Alpha 4 冷 | 1.60 | 0.04 | 1920.23 | 242.7 | 2174.29 | 2174.29 |
| 0.4 冷 | 1.59 | 0.04 | 107.26 | 274.4 | 190.35 | 360.41 |
| Alpha 4 热 | 0.69 | 0.03 | 66.54 | 252.1 | 318.75 | 318.75 |
| 0.4 热 | 0.19 | 0.04 | 29.28 | 246.9 | 111.71 | 286.48 |

首段延迟从选择文件开始计到 Bridge.poll 收到可见正文，包含文件处理。旧版不流式，供应商首 Token 未知，旧版首次可显示正文来自最终回答。HTTP 时间为客户端观测，旧版 transport 在交给上层读取 JSON 前计时。该指标不是推理时长。每次恰好 1 个模型协议请求。新版 15 次热样本全部复用了本机正文。真实 API、模型质量、推理用量、单价、服务端缓存命中及费用对照均为 NOT_RUN，不能推断商业模型的节省比例。

## 十项场景

| 任务 | 结果 | 模拟干预 | 回环请求 | 耗时 ms |
|---|---|---:|---:|---:|
| 1. greeting and conversation | PASS | 0 | 1 | 237.69 |
| 2. DOCX and PDF summary | PASS | 0 | 1 | 312.03 |
| 3. generate an openable document or spreadsheet | NOT_IMPLEMENTED | — | — | — |
| 4. write code, run tests and repair | PASS | 3 | 5 | 4146.76 |
| 5. batch file organization | NOT_IMPLEMENTED | — | — | — |
| 6. public information with sources | NOT_IMPLEMENTED | — | — | — |
| 7. authorized browser or desktop action | NOT_IMPLEMENTED | — | — | — |
| 8. recover scoped project knowledge | PASS | 1 | 2 | 317.57 |
| 9. background execution, stop and recovery | NOT_IMPLEMENTED | — | — | — |
| 10. call an external extension | PASS | 2 | 2 | 5493.64 |

[十项原始数据](evidence/v04/field.json) 中包含错误恢复和消耗字段。干预次数按模拟点击授权计，不含任务发起。场景 4 确实执行失败脚本、改写并得到 EXIT 0。场景 8 在重新加载配置后验证项目记忆，同一条记忆删除后下一次未再出现。场景 10 使用独立 stdio 服务器完成发现、启用、真实调用及禁用。场景 6 已有实验性搜索，完整来源验收尚未建立。模拟服务给出固定决策和摘要，只能验证工具链、字段、状态和结果，不能代替真实模型能力测评。

## 边界和复现

- 路由依据用户文本及显式工具选择，不发第二个分类请求，模糊任务可能进入工具链。助手消息仅渲染安全 Markdown 子集和 MathML。链接供复制，图片不自动加载。扫描 PDF 无 OCR。单批最多 5 个文件，每个 5 MiB，PDF 最多 150 页，提取文本每份上限 512,000 字符。模型容量未知时，超过 30,000 字符需明确选范围。已知容量使用本地保守检查，不当作 Token 统计。
- 授权和停止对后续操作生效。已经发出的请求、服务商计费或已完成的本地写入无法事后撤回。完整系统权限隔离、真实付费模型、独立 Windows 安装环境没有验证。
- 在安装项目依赖的 Python 3.12 x64 中运行 python -m unittest discover -v、python acceptance_v02.py --out e2e.json、python benchmarks/offline_baseline.py --out protocol.json、python benchmarks/field_tasks.py --out field.json。通过 PLUME_WEBVIEW_REPORT 指定临时报告文件后运行 python desktop_shell.py --self-check。配对命令为 python benchmarks/compare_latency.py --before <Alpha4源码目录> --out latency.json。输出目录请放在仓库外。
