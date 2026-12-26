<p align="center"><img src="assets/branding/ryolume/wordmark.svg" alt="LumeGlide" width="220"></p>

**LumeGlide (formerly RyoLume) / 原 RyoLume** — the name is drawn from *plume* (feather/quill) and *glide*. Existing repository, update channels, installation identities, data directories and personal settings stay compatible.

0.4.3.14 Beta (development candidate, not a publication record) adds bounded recovery for provider-confirmed output truncation on top of the .13 adaptive budget and selected-DOCX workflow. Automatic output policy uses declared model capabilities instead of a fixed software default; custom limits remain optional. It never treats a truncated reply as completed or blindly repeats an unchanged document request. Default scheduling adapts rather than stopping a progressing task; explicit hard limits and permissions remain enforced. See [budget and document recovery](docs/BUDGET-DOCX-RECOVERY.md).

0.4.3.12 Beta includes the optional Lume / 露弥 desktop companion with eight bundled original character states and a logo fallback. It reuses the current Agent, task state and permission flow; dropping files onto it stages attachments for explicit review/send in the main chat. Local custom image and state packs remain private. On Windows, the packaged native LumeGlide.exe host integrates the Python runtime and retains legacy update compatibility. [Companion guide](docs/COMPANION-PACKS.md).

<p align="center"><strong>Your Personal Agent. An open foundation to build upon.</strong></p>
<p align="center">English · <a href="#中文简介">简体中文</a></p>

> **0.4.2.07beta · Windows x64 · Installer appearance candidate · MIT**. The current stable 0.4.2 remains available separately.

New: [local quick tasks](docs/LOCAL-QUICK-TASKS.md), [exact file search](docs/LOCAL-EXACT-SEARCH.md), [literal text creation](docs/LOCAL-TEXT-TASKS.md) and [safe task recovery](docs/SAFE-RECOVERY.md). No private character assets are included; the desktop character is deferred.

### This candidate

Use explicit workspace paths for local line lookups, directory listings and SHA-256. Inspect generated files in the result card. With an image-capable endpoint, selecting a supported video creates three local stills for review. The app does not send the video or audio. Stop cancels unfinished imports. Read the [candidate notes](docs/V04202BETA-CANDIDATE.md) and [change log](CHANGELOG.md) before testing.

The Beta MSI and ZIP use the separate RyoLumeBeta profile. Older packaged versions could share RyoLume with the stable build. On first launch, exit the older app before choosing whether to copy local settings, workspace references, chats, memory and active appearance. Credentials, transfer grants and plugins are excluded. Cancel exits without migration. Keep the original profile for rollback. A candidate checksum confirms file identity only. This build is unsigned.

## Beta highlights

- Personalized global accent presets and color picker, including startup ink and live theme elements.
- Right-expanding reasoning slider with strong level-dependent speed and color, SVG-aligned favorites, and a Tools menu for the manual terminal.
- Concurrent public update sources, fresh metadata and highest-version channel selection.

- Original continuous ink-wave vector flow, actual playback speed changes across supported effort settings.
- Model selector shows only the model name; provider sections and favorites remain in the menu.

- Inline and rounded vector reasoning slider with continuous drag and discrete model-supported selection.
- Provider-grouped model picker with a separate local favorites section.
- Unsupported accelerated consumption modes remain unavailable until supported by the actual provider integration.

- Redesigned themed text-edit menu with icons and keyboard shortcuts.
- Wider animated iris reasoning ribbon, responsive to the selected supported effort and respecting reduced motion.
- ChatGPT plan text preview visibly explains why native Codex Persistent is unavailable; no unsupported ability is simulated.


- Discrete animated reasoning controls follow supported model capabilities; opt-in Persistent tasks have explicit request, token, time and tool budgets.
- Duplicate completed model payloads and repeated non-code context are suppressed; no live cost reduction claim.
- Native-feeling right-click editing, clickable saved-file feedback and smooth sidebar transitions.
- Dual update notices, rendered Markdown release notes, an anonymous public metadata fallback, and a legacy migration bridge.

- Real DOCX/XLSX/CSV/TXT/Markdown generation with verified local file receipts; Excel previews render as tables.
- Scoped worksheet and image attachments, cancellation, verified provider capability gates.
- Opt-in text collaboration with `/team your task`: read-only planner and reviewer, one tool-capable executor, one shared budget. Normal tasks retain the single-agent path.
- Memory deduplication, exact file-move manifests, cancellation and recovery tests, original portable Skill and plugin examples.
- Experimental Sign in with ChatGPT: account-specific model catalog, quick switch, text Responses and supported reasoning controls. Not a Codex tool-execution engine.
- Separate Beta install/profile and credentials, distinct startup/sidebar badges, two update choices and a per-version release announcement.
- Offline verification includes unit, WebView2, end-to-end and protocol checks; public search uses fixtures and general computer/browser automation remains unimplemented. No live-model performance claim.

[Beta release notes](docs/V04103BETA-CANDIDATE.md). [Previous Beta release](https://github.com/kiad2459/RyoLume/releases/tag/v0.4.1.02beta) · [Previous public baseline](https://github.com/kiad2459/RyoLume/releases/tag/v0.4.1).

LumeGlide (formerly RyoLume) is a Windows-first personal agent built with Python, LangChain and WebView2. It brings model providers, local development tools, conversation history and user-controlled permissions into one application.

Built on the work of others, built for others to build upon.

## What works in 0.4.1

- Model-provider setup, model discovery and capability-aware reasoning controls.
- Workspace file analysis, editing and approved PowerShell commands.
- Persistent conversation history, archive/restore, response-style preferences and local memory retrieval.
- Live task activity and usage tracking using provider-reported data.
- Close to the Windows notification area without stopping an active task; restore or explicitly exit from the tray.
- MCP connection and approved tool use; opt-in standard SKILL.md text import and declarative, read-only RyoLume plugins. Bundled scripts and arbitrary native plugin code are not imported or executed.

## 0.4.1 · Software update notifications

Greetings, everyday questions and document-only tasks use one Chat Completions call without constructing a tool graph. Execution requests retain the LangChain tool registry and budgets. Compatible providers stream text into the current answer. Local Markdown, MathML and copy controls keep code intact. The desktop never executes model HTML or fetches answer images.

With any permission preset, check the endpoint, model and selected attachment ranges above the composer. Sending by button or Enter authorizes that selection once. Changing the recipient or selection invalidates the decision. Tool results, MCP and personal memory have their own scopes.

- The update icon next to Settings checks the official public GitHub Releases feed after startup and periodically while open. Stable and beta availability are displayed independently from one release-list request. The user chooses the download channel, with stable selected by default; nothing is auto-installed or downgraded.
- Explicit downloads of the official x64 MSI are verified against GitHub's published SHA-256 digest before being saved. No LLM, user credentials or chat data are used for update checks. The current installer is unsigned and never silently executed: exit the app and run the downloaded MSI yourself.
- Missing installers or digests and offline checks are shown accurately. See [update and upgrade guide](docs/V041-RELEASE.md).

## Windows packages and permission controls

Developer preview. The optional unsigned Windows x64 MSI and portable ZIP require WebView2. Check the adjacent SHA-256 file. Close older versions in the tray first. The Beta installer, profile and credential namespaces are separate from the existing version; there is no automatic migration. [0.4.1 downloads](https://github.com/kiad2459/RyoLume/releases/tag/v0.4.1) · [update and upgrade guide](docs/V041-RELEASE.md).

All task approvals appear in the composer. Use Trusted execution for everyday workspace checks. Full computer access is an opt-in for the current Windows account. It enables supported paths outside the workspace and a public Bing search tool. Review the destination and scope before approving. Read-only commands use a restricted grammar and native file operations. A task grant covers only the exact eligible command. See [approval boundaries and testing](docs/ALPHA-3.md).

## Getting started from source on Windows

1. Install Python 3.12 x64 and Microsoft Edge WebView2 Runtime.
2. Extract the source into a writable folder, then run Setup.cmd to install dependencies locally.
3. Run bootstrap.pyw with pythonw (or py -3.12 bootstrap.pyw for troubleshooting). The preview profile can be opened with --memory-profile.
4. Add your own model provider, test the connection, then add a test workspace. Sending a message authorizes chat to the chosen provider; workspace data, external file reads, memory and MCP have separate controls. Review operation approvals. Never use production secrets or important project files for initial tests.

## Safety and known limitations

Local command execution is not an operating-system sandbox. A process can act with the current Windows account's privileges. Opt-in full computer access is an experimental account-scope mode, not admin elevation or an OS sandbox. It is not a default; sensitive/reparse paths are blocked, workspace text edits and allowlisted read-only commands use explicit session consent; external file disclosure, outside edits and other commands remain reviewed, and unsupported paths are rejected. MCP servers are executable third-party software or remote services; connect only trusted servers and review their permissions. Private workspace contents can be sent to the configured model after applicable user approval. API charges are model/provider dependent. Local memory and conversation archives are not separately encrypted; use the UI to manage or remove records. No guaranteed token savings or model-quality superiority are claimed.

## Real application screenshots / 实际运行截图

[See the 0.4.1 isolated Windows UI test captures](docs/evidence/v041/screenshots/README.md). Model replies use a loopback fixture; tool commands run for real.

## Tests

[Verification and latency fixtures](docs/V04-ACCEPTANCE.md) · [Roadmap](ROADMAP.md) · [Development log](DEVELOPMENT_LOG.md). Paid model latency, quality and prices remain unmeasured.

Set PYTHONPATH to the local .deps directory or use a Python virtual environment with requirements.txt installed; run python -m unittest -v with the project test modules (test_*.py). See CONTRIBUTING.md and RELEASE-CHECKLIST.md.

## Open development

We aim to make the core understandable, extensible and reproducible for other contributors. See ARCHITECTURE.md, ACKNOWLEDGEMENTS.md and docs/REFERENCES.md.
RyoLume software is open source under the [MIT License](LICENSE). Copyright (c) 2026 纸谢. MIT permits commercial use, modification and distribution while requiring retention of the copyright and license notice. Branding is handled separately; see [BRAND.md](BRAND.md). Developer preview; see the release notes for limitations. Trademark screening is preliminary, not legal clearance.

## 中文简介

**0.4.2.06beta 是 Windows x64 实用能力候选版。** 新增无需模型的本地快捷任务、指定文本搜索、精确创建及安全恢复入口；桌面角色暂缓，不包含私人素材。以下为此前 0.4.2.02beta 的功能基础。 在工作区里输入「显示工作区「notes.txt」第 2 到 3 行」可以直接查阅。文档、脚本与批量整理结果支持核验后定位。视频在本机取三帧，确认接收方后再发送。设置中的个性化签名可关闭下划线流光。见[候选说明](docs/V04202BETA-CANDIDATE.md)与[变更记录](CHANGELOG.md)。

MSI 与便携版共用独立的 %LOCALAPPDATA%\RyoLumeBeta。旧打包版可能与正式版共用 RyoLume。首次使用时，请先退出旧版，再选择复制旧资料、独立开始或取消。保留原目录以便回退。新包未签名，不会替换正式版。

**LumeGlide（原 RyoLume）** 是一个面向 Windows 的个人智能助手（Personal AI Agent），以 Python、LangChain 和 WebView2 构建。它不绑定某一家模型供应商，而是让用户以自己选择的 API 或兼容本地端点驱动助手，在可控权限下完成对话、文件分析、代码修改和实际工具执行。它希望成为一个能够被理解、修改和扩展的个人 Agent 基础，而不只是一个聊天界面。

> 沿着前人的道路走来，也为后来者留下一条路。
> Built on the work of others, built for others to build upon.

### 为什么开发 LumeGlide？

- **自由选择模型**：按自己的需求配置供应商和模型，推理强度根据端点实际支持的能力显示，不强制绑定指定 API。
- **面向真实任务**：通过本地文件工具与 PowerShell 完成分析、修改及验证；任务轨迹可以展开查看，而非只显示最终回答。
- **更长期的个人协作**：历史对话可归档与恢复，个人偏好和本地记忆可由用户管理，按需检索而不是每次上传全部记忆。
- **控制 API 消耗**：记录模型返回的 Token、缓存命中率与上下文占用等信息，配合上下文整理、预算、重复操作防护和限流重试。尚未完成真实模型的同质量成本对照，不宣称已领先其他 Agent。
- **开放扩展**：支持 MCP、标准文本型 SKILL.md 导入和声明式 RyoLume 插件。第三方脚本或任意本机代码不会仅凭导入自动执行。

**0.4.2.00beta 大更新候选**：全局与分区壁纸、自定义启动图、本地背景配色推荐、连续透明度 / 磨砂 / 实色材质及局部 SVG 位移玻璃效果；自定义称呼与侧栏字标动效；Windows 本地语音转写与可选本地朗读；附件分类及视频静态帧。保留官方隔离 Codex 运行时实验，原生 Persistent 和 Ultra 不受该运行方式支持，界面不显示无效档位。完整视频音频、真实订阅、不同设备语音质量均未宣称已验收。[新版说明](docs/V04200BETA-CANDIDATE.md)。

### 稳定版与测试版

所有新功能和大型改动都先进入 Beta；完成基础回归后可发布 GitHub Pre-release。实际用户体验、真实模型与安装验证通过且维护者确认后，才升级为正式 Release。Beta 原则上领先正式版两到三个实质迭代。软件更新页并列显示正式版和测试版，用户主动选择，默认正式版，不静默安装或降级。

[Beta 预发布](https://github.com/kiad2459/RyoLume/releases/tag/v0.4.1.01beta) 与 [原有 v0.4.1 预览版](https://github.com/kiad2459/RyoLume/releases/tag/v0.4.1) 相互独立。

### 当前版本能做什么？

| 模块 | v0.4.1 当前能力 |
| --- | --- |
| 模型与对话 | 自定义供应商、模型列表、能力适配、个性化回复；历史会话独立保存、重命名、归档及恢复 |
| 本地执行 | 工作区文件查看与编辑、经过授权的 PowerShell 命令、手动终端模式 |
| 记忆与效率 | 本地长期记忆管理、按需检索、上下文整理、任务预算、用量状态和缓存进度环 |
| 扩展中心 | MCP 接入、SKILL.md 文本型技能、声明式工具及示例 |
| 桌面体验 | 矢量手写启动动画、深浅主题、窗口和托盘常驻、可视执行轨迹 |
| 权限管理 | 只读、逐项审批、工作区编辑、受信任执行、主动选择的实验性全机访问 |

### 文档与正常对话

问候、普通问答和单纯文档分析使用轻量聊天路径。支持的服务可以逐段显示回答。标题、加粗、列表、表格、引用、代码与公式在本机排版。代码块和完整回复都可复制。空白、截断或异常断流会显示实际状态。

所有档位都在输入框显示附件接收地址和模型。点击附件旁的“全文”可以选页码或行号。点击发送或按 Enter 仅授权本次选中的文本，不自动授权发送其他本机资料。文档提取上限及性能数据见[验收报告](docs/V04-ACCEPTANCE.md)。

### 输入框内确认权限

在发送区选择 **受信任执行**，工作区内的常规只读检查直接完成。需要确认时，输入框显示具体操作。选择 **仅本次批准**，或在符合条件时选择 **本任务内允许同一命令**。拒绝后，本任务不会继续尝试其他 PowerShell 命令。点击停止可结束任务。

选择 **全机访问** 后，首次实际使用工具时确认范围。支持用绝对路径访问当前账户允许的本机固定磁盘普通文件。可输入 `/search Python pathlib 文档` 请求联网查询。搜索工具只向 Bing 发送查询词。模型改写查询词时需要重新确认。外部文件发给远程供应商、外部修改和风险命令仍须单独授权。详见[使用说明与限制](docs/ALPHA-3.md)。

### 安装与初次使用

原有 0.4.1 开发者预览版：[GitHub Releases 下载](https://github.com/kiad2459/RyoLume/releases/tag/v0.4.1) 提供 Windows x64 未签名 MSI 和便携 ZIP。核对 SHA-256 后再使用。便携版需完整解压，再运行 Start RyoLume.cmd。两个包均内置 Python，需 WebView2。安装与回退见[0.4.1 版本说明](docs/V041-RELEASE.md)。

从源码启动请按以下步骤操作。

本次为开发者预览，优先面向 Windows 10 / Windows 11 x64。建议试用者首先使用一个临时工作区，避免用重要文件直接验证。

1. 安装 Python 3.12 x64 和 Microsoft Edge WebView2 Runtime。
2. 从 GitHub Releases 下载源码压缩包，解压至可写目录，运行 Setup.cmd 安装依赖。
3. 按英文说明启动 bootstrap.pyw，打开设置并添加自己信任的模型供应商及 API Key。
4. 选择工作区和模型，先用普通问候或小规模测试任务体验。模型调用费用由所选供应商收取，RyoLume 不包含付费 API 额度。

### 本地数据与权限说明

- API Key 通过本机 Windows 凭据管理器或仅本次进程内存保存；聊天、记忆保存在本机，可管理和删除。
- 发送普通消息给主动配置的 API 不反复弹出通用远程授权。涉及本地资料、记忆、扩展或工具结果时，仍按适用授权边界处理。
- 实验性全机访问并非 Windows 管理员提权或操作系统沙箱：当前账户允许的本机路径访问仍受保护路径规则约束；工作区内常规编辑采用会话授权，外部数据传输、工作区外修改和非白名单命令单独审批。可以随时撤销。
- 本地数据不等于绝对保密；使用远程模型时，用户授权的内容可能传输给所选供应商。请勿接入不可信的 MCP 服务或把生产密钥、机密资料作为首轮测试输入。

### 验证与后续路线

自动化、真实 WebView2、协议和十项场景结果见[验收报告](docs/V04-ACCEPTANCE.md)。未使用付费模型，真实模型质量与费用对照标为 NOT_RUN。

未来方向包括：提升同等任务质量下的 Token 效率、增强通用扩展兼容与插件开发接口、可控的内置浏览器和多智能体协作。每一项都以实际可复现的验收为目标，不把路线图中的计划当成已实现功能。

欢迎通过 GitHub Issues 反馈、提交可复现的问题或参与改进。完整的技术架构、扩展接口与贡献方式可查阅 [ARCHITECTURE.md](ARCHITECTURE.md)、[扩展文档](docs/EXTENSIONS.md) 和 [CONTRIBUTING.md](CONTRIBUTING.md)。

**项目作者：纸谢（Copyright (c) 2026 纸谢）。** 代码与关联文档按照 [MIT 许可证](LICENSE) 开放；第三方组件保留各自许可证，项目名称与图形标识的使用请参阅 [BRAND.md](BRAND.md)。

### Chat attachments / 对话附件
Use the paperclip or drag files into the composer. Text/code, text-based PDF and DOCX are extracted locally (5 MiB per file, 5 files, 12,000 characters per file and 30,000 characters total). The selected excerpt is disclosed to the chosen remote provider with task-specific consent. Attachment bytes are not stored in chat history; attachment-related replies remain local and are not silently replayed. Scanned PDFs, encrypted documents and images are not supported yet.
点击回形针或拖入文件；支持文本、代码、可提取文本的 PDF 与 DOCX。每个文件上限 5 MiB，每条最多 5 个，单文件节选 12,000 字符、总计 30,000 字符；本批正文节选按当前档位的单次授权发送。暂不支持图片、扫描件 OCR 和加密文档。

### 0.4.1 软件内更新

设置旁的更新标志会在发现 GitHub 公开新版本时点亮（包括预发行版）。打开更新窗口可查看版本和更新说明；安装包已上传且提供 SHA-256 时才可在软件内下载并校验。下载后请退出旧程序并手动安装，保留本地配置。网络或安装包不可用时明确提示，不影响聊天。不需要模型调用，也不需要 GitHub 登录。

[更新及安装说明](docs/V041-RELEASE.md)


## Agent governance

See [Agent Token & Tool Governance](docs/AGENT-GOVERNANCE.md) for observe-only defaults, native integration, metrics, rollback, and the reproducible local benchmark.
