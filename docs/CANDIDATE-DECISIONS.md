# V0.4.1.5.00release · 研发与回退记录

2026-12-23 · 仅本地候选 · 纸谢 · MIT

## 出发点

公开 [v0.4.1](https://github.com/kiad2459/RyoLume/releases/tag/v0.4.1) 与本地开发提交 b986b73 的 Git 树相同，均为 12825f9cec74bb5fc7bd8fd902cb9303fa1b121f。从标签实际提交 4b5ec1d 建立 development/v0.4.1.5.00release，完整标签备份经 git bundle verify 校验。原分支、安装包、签名工作、用户目录和凭据均独立。目标候选的版本名保留原拼写，后续暂名 0.4.1.1.01beat。本轮没有公开发布授权。

0.4.1 已有对话和文档轻量路径、Markdown/公式、流式显示、附件单批同意、任务内命令授权、SQLite 记忆、显式扩展与更新下载。需要补上复杂任务的结果验证和可恢复状态、Word/Excel/图片的选段与能力边界、记忆重复、权限复核和更新兼容。桌面协调逻辑较集中，新工作尽量落在能单独测试的模块。

## 最初复现

- 同一源树、固定 DOCX 和回环服务，交替重复 3 轮，各 1 冷 5 热。两侧冷首段中位数 197.97 与 192.06 ms，热首段 114.58 与 114.07 ms。两个相同版本也会有波动。最终比较重新配对，禁止用这组噪声推断优化收益。
- 新工作树首次启动缺少邻近 .deps。隔离 MCP 子进程不继承 PYTHONPATH，3 项失败。接回锁定的开发依赖后重跑全套 140 项通过。未放宽隔离。5 项 E2E、3 项回环协议、136 项真实 WebView2 均通过。十个任务已有 1、2、4、8、10 通过，另五项此前未实现。
- 原 MSI 与 ZIP 分别是 038b34ae219d1a9e7298ada26d6c809a7352e21d26ae62ab3600b416206e9c7c 和 ec82027fa63c1614cd2b32cae5a45e9583a0f492e1e409d2d22663670893824d。候选只能输出新文件。

## 源码和许可

复核 [DeepSeek Harness 9e7a095](https://github.com/deepseek-ai/deepseek-harness/tree/9e7a0955611d0ce6ad198b8b750cbb90ee1d120b/packages) 的 MIT 许可及 [原参考清单](HARNESS-REFERENCE.md)。core/tools/src/pipeline.ts 的 prepare 在取消及策略判定后再调度，审批完成仍须检查执行条件。附件数据不能影响权限。

另读取 [OpenAI Codex 254fb63](https://github.com/openai/codex/tree/254fb6369c0ee81c68cdcf0c996116e7156410a4/codex-rs/core/src) 的 Apache-2.0 许可及下列 Rust 文件，按该提交的 Git blob 校验源码。仅研究行为和限制，沿用 RyoLume 的 Python、LangChain 与 WebView2，不引入第三方实现代码。

| 文件及位置 | 实现依据 | RyoLume 决策 |
|---|---|---|
| tools/orchestrator.rs 113，tools/sandboxing.rs 80 | 非空审批键全部覆盖才复用，通过策略后才运行 | 只复用明确的同任务、同作用域决定，不把手动发送等价于全局文件授权 |
| tools/parallel.rs 337、441 | 并行读与独占执行分离，取消信号参与等待 | 有副作用的步骤串行，同一预算，一次只允许一个有执行权的角色 |
| agent/control.rs 629，agent/registry.rs，session/multi_agents.rs | 先预留角色与生命周期状态，再建立子任务 | 角色不能自行扩权或递归委派。轻量任务无额外模型调用 |
| compact.rs 778 | 重要消息与最近消息按优先级保留 | 本地摘录保留来源、限制、未完事项及最近原文，不引入额外摘要 API |

## 验收顺序

先修复发布版本解析和 MSI 事务，再处理供应商适配、附件、任务交付、记忆和扩展。最后复测配对性能、完整回归、真实窗口、构建、解包核对、安装与回退。每项以实测证据为准，未测的云端能力和其他系统单列。

### 01 · 更新兼容

8 项新增测试先在原版失败，修改后与相关旧测试合计 26 项通过。三段版本的预发行优先级保留。五段名的末两位数字作为周期，倒数第二段是周期内修订，最后比较阶段。按这个规则 .1.01beat 在 .5.00release 之后，beat 仅进入预览通道。下个名字仍可变，未给它生成安装版本。旧 0.4.1 客户端只识别三段版本，首次升级需手动运行 MSI。

按 [Windows Installer ProductVersion](https://learn.microsoft.com/en-us/windows/win32/msi/productversion) 分配独立递增的三段号 0.4.3，上一版内部号为 0.4.2。沿用产品系列，按 [WiX 的事务调度说明](https://docs.firegiant.com/wix/schema/wxs/majorupgrade/) 在 InstallInitialize 后移除旧版，安装故障可参与回滚。下载需匹配官方仓库、版本、唯一文件、长度及 GitHub 的 SHA-256，临时文件复读后才交付，打开位置前重新核对。不自动运行更新，不替用户删除冲突的安装包。旧数据目录沿用，平台适配层只开放 Windows 桌面和 Shell。

### 02 · 文档、模型与传输

- 读取附件支持取消。浏览器中断 FileReader，服务端检查同会话读取编号，丢弃取消后才完成的解析。解析器在页、分段或行之间检查取消，正在进行的单次第三方解码不能硬中断。单批 5 项，普通文本和图片每项 5 MiB，DOCX、XLSX、PDF 每项 16 MiB。PDF 最多 300 页，正文提取最多 200 万字符。模型容量未知时每批最多发送 30,000 字符，容量已知时仍有保守字节检查和 512,000 字符硬上限。超限必须选择范围，不截去结尾后继续。
- Excel 读取可见工作表、行和列，定位到原始行列。公式保留文本和文件已有的缓存值，日期可能呈现为原始序列值。保留所选图片像素和方向，去除元数据，静态 PNG、JPEG、WebP 需 1200 万像素以内。转换后的无损 PNG 每张最多 8 MiB，单批去重后 12 MiB。OCR、扫描件自动转图、动态图与宏工作簿未接入。
- 按供应商元数据或官方文档确认图片能力。复核 [DeepSeek 视觉输入](https://api-docs.deepseek.com/guides/vision)、[思考参数](https://api-docs.deepseek.com/guides/thinking_mode) 和 OpenAI 的 [4.1](https://developers.openai.com/api/docs/models/gpt-4.1)、[4o](https://developers.openai.com/api/docs/models/gpt-4o)、[5](https://developers.openai.com/api/docs/models/gpt-5)、[5 mini](https://developers.openai.com/api/docs/models/gpt-5-mini)。同名自定义端点不会继承官方能力。未声明视觉支持时在写历史与出网前拒绝，保留草稿。工具可见内容、附件与授权相互分离。
- 独立处理 stream 和 stream_options。关闭 DeepSeek 思考只发其关闭参数。缓存数据相互矛盾时不报告命中率。单元测试覆盖发往模拟端点的真实 JSON，未付费调用云端模型。首次界面回归发现取消按钮漏译，已补英文。

## 版本命名更正

20:02 用户指定 0.4.1.01beta；从此前验证提交 f42658f 建立独立候选分支，内部 MSI ProductVersion 0.4.3（旧命名候选未安装/发布）。短版本按两位数字、alpha/beta/rc/release 递增；beta 不出现在仅稳定版频道。旧包保留但不作为新版本交付。下一版本未确定。
