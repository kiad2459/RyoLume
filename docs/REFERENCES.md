# References and license record

核对日期：2026-12-22。下列来源是设计原则 / 公开接口的参考，而不是被复制进 RyoLume 的代码或素材。未见来源的代码、图标、字体文件均未引入。RyoLume 自身许可证尚未由所有者选择。

| 来源文件 / 页面 | 链接 | 许可证 | 实际参考 / 借鉴内容 | 未采用 |
|---|---|---|---|---|
| DeepSeek Harness README | https://github.com/deepseek-ai/deepseek-harness/blob/master/README.md | MIT（仓库 LICENSE，经 GitHub API 确认） | 插件化定位、术语与开源声明 | README 文案 / 品牌 / 代码 |
| DeepSeek Harness providers.zh.md | https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/providers.zh.md | 同上 MIT | 写保护凭据描述、模型列表发现 / 回退、供应商卡片分组、能力说明 | YAML 凭据文件实现、其 UI 布局代码 / 文案 |
| DeepSeek Harness LICENSE | https://github.com/deepseek-ai/deepseek-harness/blob/master/LICENSE | MIT | 许可证核对（Copyright 2026 DeepSeek） | 未将对方代码复制进仓库 |
| Qwen Code settings.md | https://github.com/QwenLM/qwen-code/blob/main/docs/users/configuration/settings.md | Apache-2.0（仓库 LICENSE） | 全局 / 工作区设置分层、审批模式与可信目录的公开讨论方向 | TypeScript 代码、具体配置文案 / UI |
| Qwen Code LICENSE | https://github.com/QwenLM/qwen-code/blob/main/LICENSE | Apache-2.0 | 许可证核对 | 未复制代码；无 NOTICE 文件引用 |
| Codex CLI docs/config.md | https://github.com/openai/codex/blob/main/docs/config.md | Apache-2.0（仓库 LICENSE） | 配置层次、生命周期与显式策略方向 | Rust 源码、配置键 / 默认值 |
| Codex CLI docs/execpolicy.md | https://github.com/openai/codex/blob/main/docs/execpolicy.md | Apache-2.0 | 执行策略 / 审批词汇；RyoLume 独立实现为 PermissionPolicy / SessionConsent | Codex policy 规则文件或实现 |
| Codex CLI LICENSE | https://github.com/openai/codex/blob/main/LICENSE | Apache-2.0 | 许可证核对 | 未复制代码 |
| DeepSeek 官方上下文硬盘缓存 | https://api-docs.deepseek.com/zh-cn/guides/kv_cache/ | 官方文档（非代码许可证） | usage 字段 prompt_cache_hit_tokens、prompt_cache_miss_tokens；完整匹配前缀单元；缓存尽力而为、不保证 100% 命中 | 没有实现文件系统缓存，不承诺强制命中 |
| LangChain / LangGraph | https://github.com/langchain-ai/langchain · https://github.com/langchain-ai/langgraph | MIT（安装元数据：langchain 1.7.1 / langgraph 1.3.5） | 作为外部依赖使用 create_agent / graph / BaseChatModel / callbacks API | 未 vendoring 源码 |
| DeepSeek API / Ollama API | https://api-docs.deepseek.com/ · https://docs.ollama.com/api/openai-chat-completions | 官方文档（非代码许可证） | OpenAI 兼容端点 / 原生适配器兼容性 | 未把官方文档代码复制为项目实现 |

## 自主实现边界

以下均在本仓库从零实现（Python 标准库 + LangChain 公共接口）：desktop_shell.py 的本地 Bridge 与事件队列；WebView2 UI 的结构 / CSS / JS；credential_store 的 Windows Credential Manager ctypes 封装；config_store、history_store、audit_log、task_metrics、loop_guard、rate_limit 的逻辑；PermissionPolicy / SessionConsent；A2 Passage 与 Iris Violet 品牌资产（因此前任务已存在于 assets/branding；原始来源说明见各 README）。

没有从上述公开项目复制源代码、界面截图、图标、CSS、提示词或数据集；也未将其品牌纳入 RyoLume 标识。API 兼容性所需名称（DeepSeek、Kimi、OpenAI、Ollama、LangChain 等）仅用于说明与互操作，不表示隶属或背书。

## 第三方依赖和许可证（安装元数据核对）

- langchain 1.7.1, langchain-core 1.9.6, langchain-openai 1.8.11, langchain-deepseek 1.2.1, langgraph 1.3.5, langsmith 0.18.2, pydantic 2.14.4: MIT
- httpx 0.29.0: BSD-3-Clause
- pywebview 6.2.1: BSD-3-Clause；bottle 0.13.5: MIT；pythonnet 3.2.1: MIT；cffi 2.1.1: MIT-0
- openai 3.74.1 (LangChain 传递依赖): Apache-2.0；tenacity 9.2.1: Apache-2.0
- 其余传递依赖保留自己的发行版元数据与许可证。没有将 .deps 或 .ui-deps 纳入 Git / 发布包。

## 许可状态与发布注意事项

- 项目自身源码与品牌资产尚未选定许可；不创建伪造的 LICENSE。需要项目所有者决定后再公开仓库；在此之前不对外发布。
- 若要再分发，应保留上游 LICENSE / 版权声明（由依赖包分发元数据保留），并检查是否使用了 Apache-2.0 参考项目的任何受版权保护表达。本项目未复制其代码；单纯思想 / 公开文档参考不构成代码复制。
- README 顶部字标来自 assets/branding/ryolume/wordmark.svg；A2 羽毛与字母轮廓的原始素材记录见 assets/branding/README.md。
