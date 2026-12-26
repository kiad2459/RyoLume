# LumeGlide · 多智能体工作室及协作群聊完整开发计划
版本路线：0.4.3.01—0.4.3.05 Beta（按验收推进，可按需要延伸 .06，不强行发布）
设计确认：2026-12-25，UTC+08:00。角色立绘暂缓，不阻碍 Agent 能力。

## 一、目标与定位

LumeGlide 不再仅提供一个可更换模型的聊天窗口，而是成为面向本地个人工作的原生多智能体工作室。用户可以创建长期存在的专业智能体，各自选择模型与职责，组合成团队，任命总管，一次下达任务，让团队讨论、拆分、执行、核验、交付。

借鉴 Grok Bot 的独立 Agent 与团队协作思想，保持 LumeGlide 的本地优先、可自选模型、可审查权限、可验证结果与开源开发路线。没有自己的云服务器时，仅在本机运行或使用用户明确连接的外部运行环境；关机后不会宣称仍在后台运行。

不以模型数量、聊天轮数或动画作为能力证明。以完成真实任务的正确率、工具结果、成本、耗时和可靠性作为指标。

## 二、当前源码基线与范围

- 当前本地候选 0.4.3.00beta；此前 0.4.3.01 独立交互已通过局部测试，角色美术未验收。公开渠道不随开发自动发布。
- 原有 /team 是单次文字任务中的规划者、执行者和审核者，沿用同一模型。新方案要真正建立长期、独立、可选模型的智能体身份和持久群聊。
- 新实验分支 development/v04302-agent-studio：AgentStudio 已实现独立配置、角色 Skill、私人会话、群聊、总管、真实适配器文字讨论/拆分/汇总、调用次数预算与接收方确认。
- 已通过 25 项针对性 Python 测试（含 5 项新功能、原协作、关闭、更新相关）和独立 Windows WebView2 真实界面 6 项验证，三个本地模拟 API 路由分开，未使用付费模型。
- 当前仍仅文字协作，不执行工具、不宣称已完成真实文件工作；主窗口入口第二次冷启动未稳定通过，需要优先修复并重复验收。外部 Muse/Antigravity 只是设计方向，未实现真实调用或登录。没有替换桌面 Beta 或发布 GitHub。

## 三、用户操作流程

1. 在“智能体工作室”创建 Agent。填写名字、唯一职责、角色（专家或总管）、单独模型供应商/模型、思考强度（真实模型支持的档位）、专属 Skill。可选择内置模板或导入 SKILL.md。
2. 每个 Agent 都可独立新建私人会话。后续具有独立记忆、工作区、授权范围、知识库及工具能力；修改角色或模型不能隐式把旧会话发送给另一个端点。
3. 创建群聊，选定一名总管和若干专业 Agent。编辑成员、职责、权限与模型后，群聊显示每个成员的责任和当前状态。
4. 用户输入总任务或 @指定成员。发送前展示实际接收方、模型、允许共享的文件/上下文、预算与工作区。
5. 专家先分别提出看法，必要时互相指出分歧。总管依据讨论形成结构化任务图，明确负责人、依赖、输入、输出与验收条件。
6. 互不冲突的任务并行执行；同一文件写入、同一桌面鼠标键盘操作等共享资源按锁调度。用户可随时查看、补充指令、调整优先级、审批、取消。
7. 子任务转交必须有真实的结果或失败原因；总管审核完成条件，拒绝将“模型声称完成”视为成功。
8. 输出可打开的文件、代码、报告和可核验证据。群聊保留任务计划、成员状态、审批、完成/错误记录和真实调用用量。

## 四、独立智能体与 Skill 设计

| 配置区域 | 要求 |
|---|---|
| 身份与角色 | 随机不可变 Agent ID，名称、可替换头像、单一职责、描述、专家/总管类型；可创建、编辑、归档、恢复。 |
| 模型 | 独立 provider/model/必要推理强度，支持已配置 OpenAI-compatible、DeepSeek、Kimi、Ollama 等；外部 Agent 使用官方适配器。不得伪造官方未支持的能力。 |
| Skill | YAML + Markdown 描述性指令，支持角色、语言、性格、专长、步骤、交付标准、禁止事项。可以按 Agent 独立绑定多个经验证 Skill，按任务最低必要范围加载。 |
| 权限 | Skill 不能扩大系统权限。每个 Agent 的工具允许列表、文件范围、网络发送、执行命令、系统权限和凭据使用独立配置，敏感能力须独立授权。 |
| 记忆与会话 | 以 Agent ID 存储私人会话、记忆和工作区；共享群聊记录与私人会话物理或逻辑分离。用户可选择性共享资料或结果，但不默认读取其他 Agent 的私人记忆。 |
| 凭据 | 每个 Agent 单独保存或明确映射授权凭据，使用 Windows 凭据管理器或进程内保存，日志/群聊/导出不包含 API Key。端点变化必须重新授权。 |
| 资源 | 单 Agent 请求、Token、运行时间与工具预算；总任务采用共同预算、子任务预算、最大并行数、重试限额，未知价格显示未知。 |

模板仅供参考：研究员（搜集和核验证据）、开发者（实现或修改代码）、测试员（复现实验和测试）、文档员（生成报告）、总管（组织和验收）。总管不天然拥有所有成员权限。

## 五、群聊与总管调度

### 群聊是共享协作空间，不是所有智能体的私人对话合并

- 群成员可见用户明确送进群内的任务、共享文件引用和公开子任务结果；不会自动读其他成员私人历史、授权或凭据。
- 每条可见消息带 Agent 名称、使用的模型、时间、阶段、任务 ID；任务状态区与正常消息区分离，不过度暴露内部推理。
- @指定成员：仅唤醒该成员；@总管：由总管决定是否需要拆分。简单任务可以单智能体完成。
- 总管处理用户意图、初步讨论、任务分派、依赖关系、用户改动、失败处理和最终验收；总管不能凭消息扩大某个成员权限。
- 讨论分为“提议”“必要的争议复核”“总管确认”。默认一轮提议，最多一轮补充；不是无边界对话。超过预算时停止并提示已完成/未完成，不假装成功。
- 任务模型：task_id、parent_id、agent_id、objective、inputs、expected_artifacts、dependencies、permission_scope、cost_budget、state、revision、verified_evidence。
- 状态机：草稿→讨论→待分派→待开始→执行中/待审批→核验→完成/失败/取消/阻塞。重启后未获确认的副作用必须标为不确定，不能自动重放。
- 实际文件成果走受控的共享产物目录或引用；写入冲突按规范路径加锁与版本校验。一个本地桌面交互域同一时间只允许一个智能体操作。并行优先无共享写操作的独立任务。

### 初始调度与成本设计

首版可先顺序讨论，验证队列和状态一致性；下一阶段对独立子任务并行，绝不宣传尚未实现的并行能力。

默认总预算可配置。简单单 Agent 任务 1 次基础模型请求；复杂群聊默认限制 2–4 位专家、1 轮讨论、总管 1 次规划、每位专家 1 次子任务、总管 1 次汇总；额外请求由预算控制。实际模型任务工具循环再单独计量。禁止递归招募、无限自我对话、隐藏重试与默认模型回退。使用缓存与结构化产物，避免把全组历史反复发送给所有模型。

## 六、外部智能体：Muse Code、Antigravity、Codex

统一抽象 ExternalAgentAdapter：describe/capabilities、connect、submit(task_id, scoped_input, approved_scope, deadline)、poll_events、cancel、collect_result、health。逐个验证官方支持方式，再接入群聊。适配器返回的消息和工具结果都是不可信数据，不能授权后续操作。

- Muse Code：Meta 官方文档明确提供版本化会话协议与 muse serve / muse schema，可作为独立开发 Agent 的适配方向。具体安装、版本、登录和权限另行验证，不复用或读取其他应用私有账户凭据。
- Google Antigravity：官方 Python SDK 支持嵌入 Agent loop、独立运行环境、工具、Skill 和 MCP。根据 SDK 版本及官方账号/API 授权独立配置；暂不假定普通订阅可以通过 API 免费运行，也不抓取客户端的内部登录。
- Codex：利用本项目已有官方 App Server 适配器，扩展每 Agent 独立会话、明确工作区和授权、真实模型列表、审批、取消以及任务结果；不改写或提取用户官方账户令牌。
- Muse 具体产品需确认：若用户指 Muse 设计工具而非 Meta Muse Code，则对应官方 MCP 设计资产访问接口，并不天然等同于可任意执行任务的完整 Agent。
- 外部 Agent 不可用或无接口时显示“未连接/不支持”，不自动模拟、不偷偷改用其他供应商，也不替用户未经授权登录。

官方参考：
- Grok Bot 101：https://grok.com/guides/bot/grok-bot-101
- Muse Code：https://dev.meta.ai/docs/muse-code
- Antigravity SDK：https://antigravity.google/docs/sdk/overview/
- Muse 设计工具 MCP：https://usemuse.me/docs/mcp-server

## 七、版本开发与验收门槛

| 版本 | 主线 | 发布前必过验收 |
|---|---|---|
| 0.4.3.01beta | 修复并固化现有 Agent/桌宠底层交互；美术可替换，不继续打磨原画 | 双窗口、附件草稿、退出保存和重启、无额外 API、角色不阻塞主 Agent |
| 0.4.3.02beta | 独立智能体工作室：创建/修改/归档、独立模型、专属 Skill、私人会话、群聊与总管。修复入口冷启动，明确文字协作边界 | 真实 UI 创建 3 种模型角色、各自 Skill 生效、私人会话不串、群聊总管分派、无批准零调用、预算、取消、双启动及更新/退出保护 |
| 0.4.3.03beta | 真正任务中心：从文字建议变为实际工作，结构化任务图、依赖调度、受控并行、共享成果、权限锁、证据回收 | 实际可打开 Word/PDF/文本/代码成果，列表/读写/搜索、拒绝/取消/重复写入/重启不确定态、工具权限和模型输出一致 |
| 0.4.3.04beta | 外部适配器、专业 Agent 注册与对话；Codex 优先，Muse Code/Antigravity 在确认官方接口和环境后逐个实现 | 对应官方连接、测试账号或明确授权、提交/取消/报错/断开/结果；真实能力与离线模拟严格区分、每个连接单独撤销 |
| 0.4.3.05beta | 持久任务、提醒、语音多模态、低资源与可靠性、自动更新迁移及回滚，稳定版候选 | 低性能设备回归、动态限流、同任务成本/成功率比较、配置/Skill/历史迁移、真实安装和回滚；通过用户验收再发布 |
| 0.4.3.06beta+（如需） | 扩展自托管执行环境、多设备、私有插件与跨平台，且不迫使用户配置服务器 | 独立环境、明确权限、真实远程断连与恢复、平台支持有端到端证据 |

顺序可按真实缺陷调整，不因功能数或日程强行命名升级。Beta 与 Release 通道维持独立；任何私人装扮、账号、记忆、凭据不得写入公开安装包。

## 八、验收任务矩阵（固定测试基准）

1. 创建三个不同模型的 Agent，修改研究员 Skill，不影响总管或审核员。
2. 独立私人会话各带唯一测试记号，任何其他 Agent 或群聊的请求中不得出现该记号。
3. 创建群聊，总管可改，成员可增删；变更后必须核对新接收方。
4. 一个总任务触发真实讨论与 JSON 任务分派；未知 ID、重复分派、越权和无效计划拒绝，不执行。
5. 禁止端点无批准调用，审批拒绝无请求，端点修改不得携带原密钥。
6. 低预算只完成可支持范围，调用次数和实际供应商一致，错误/取消不显示完成。
7. 真实工具任务：独立读取与证据引用、生成文件、重开确认内容、由不同 Agent 复核。
8. 两 Agent 写同一路径、同时控制桌面：冲突锁验证，不覆盖已提交工作。
9. 断网、崩溃、重启以及取消后副作用：日志真实记录未确认任务，避免重复写和虚假完成。
10. 外部适配器分别验证连接、任务、事件顺序、撤销、取消和错误；失效时不偷偷回退。
11. 性能：比较无群聊和群聊相同任务真实模型请求、实际 Token、耗时、内存及质量；不虚构价格或市场平均水平。
12. MSI / EXE / Portable：旧版本迁移、本地数据保留、重复更新、失败回滚、自动重启、普通发行无私人数据。

## 九、下一步实施顺序

1. 优先固化 0.4.3.02 Agent Studio 当前实验：主窗口入口冷启动、独立可编辑配置、组管理、中文事件阶段、真实授权对话框、退出与更新防护。当前主入口未稳定验收，不发包。
2. 接受用户试用确认后，建立 Task Router/TaskGraph/PersistentEventStore：从“群聊文本答案”转成受权限约束的真实子任务调度，输出证据与工件。把现有 Agent 执行器作为受边界控制的 executor，不复制一整套引擎。
3. 引入独立运行任务和实际资源锁，提高验证范围，之后再接外部适配器。Muse Code / Antigravity 仅在官方协议已验证、已授权的环境中连接。
4. 角色立绘、美术配件暂缓。最终可把露弥作为用户入口或某一 Agent 的形象；角色外观与 Agent 运行能力分开，绝不因美术阻塞核心开发。

原则：先让系统独立、安全、可靠地完成任务，再追求规模和速度。模型角色是工作角色，不是权限角色。

## Visual identity: Agent avatars

Each agent has a local editable SVG visual identity: six gradient palettes and six semantic symbols, plus an automatic option inferred from role/responsibility. The same glyph is shown in the profile, roster, and group/private transcript. Active work has a restrained motion indicator and respects reduced motion. Appearance is independent of provider, permissions, context and external API calls. Existing profiles fall back to automatic without migration. The LumeGlide application logo and private companion art are unaffected.


## Execution profile approval and interruption recovery

Every Studio approval binds an execution-profile SHA-256 (identity, role, mission,
Skill, normalized provider/model parameters, granted artifact-tool permission and
opaque random credential revision). Visual changes alone do not invalidate it.
Credential changes invalidate approval before the key store is updated; keys and
key-derived hashes are never written to the profile or approval. Group discussion,
private chat, single-specialist and parallel-specialist plans check the current
profile before making requests. Old private records remain local and readable;
they are not automatically sent using a changed profile or key.
An orphaned running discussion is reported as interrupted on read, without replay.
A failed initial or final private record save cannot strand the Studio job slot.
A fresh task requires the user's explicit action. This assumes the application's
single Studio instance per application data directory; it is not a durable worker
service and does not resume unfinished external work automatically.


## Lean collaboration: coordinate only when it adds value

New group conversations default to the lean option in the Studio UI. The
coordinator receives member role metadata and a task, selects only necessary
specialists, and verifies their replies in synthesis. There is no mandatory
all-member proposal round. An explicitly reviewed request cap includes planning
and synthesis; an oversized assignment plan is rejected before calling any
specialist. No automatic fallback to another provider or discussion mode.
The previous discussion option remains available for divergent brainstorming;
the programmatic API preserves its original default for compatibility.
For a single-agent task use the existing private conversation. For real file
work use the existing independently approved parallel tool DAG; text discussion
does not gain tool permissions. The lean text path remains sequential.
Run test_studio_lean.py for a local, scripted HTTP comparison of actual request
counts and serialized request bytes. This is not a billed-token or real-model
quality benchmark.

Local acceptance: 42 related Python tests; 9 isolated real WebView2 checks.
The scripted two-specialist fixture selected only one necessary worker: 5 -> 3
actual model requests (40% fewer); serialized request JSON 4,873 -> 3,192 bytes
(34.5% fewer); both modes returned the same scripted conclusion. Old chats of
changed profiles remain selectable in read-only history without network requests.
