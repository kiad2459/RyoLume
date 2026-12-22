# RyoLume v0.3.0-alpha.3 · 输入框审批

从 v0.3.0-alpha.2（6ee93f7）增量更新。没有改变旧的权限枚举、已保存会话或凭据格式。

## 日常使用

- 普通聊天不会预先申请本地执行权限。常见的独立问候不提供任何工具。远端模型仍会收到你发给它的消息。
- 在输入框底部选择权限档。需要决定时，输入框显示目标、操作和适用范围。可滚动查看详情，焦点默认在拒绝。卡片内按 Esc 可拒绝。停止按钮仍可用。
- 只读模式禁止命令和写入。逐项审批保留每次修改和执行确认。工作区编辑允许授权范围内的普通文本修改，命令仍需确认。
- 受信任执行和全机访问允许受限的本地只读检查。目录、文件名和局部文本优先使用 list_files、search_files、read_file。部分 Get-ChildItem、Get-Item、Get-Location、Get-Content、Test-Path 请求会转为本地文件操作，输出是 RyoLume 的文本表示。没有把传入字符串直接交给 PowerShell 免审批执行。
- 只接受完整参数语法和范围内的路径，拒绝把管道、重定向、串联、变量、脚本块、敏感路径、链接及未知参数当作免批读取。其他命令需要明确决定。RyoLume 不能隔离一个获准启动的 PowerShell 进程。先查看完整命令。
- 仅针对 Agent 的简单 Get-Date、Get-Culture、Get-UICulture、Get-TimeZone 或受限字面量 Write-Output，可选择本任务内允许完全相同的命令。授权绑定任务、工作区、目标端点、档位和命令。更换参数不会继承许可。原有循环保护仍会跳过无变化的重复调用。拒绝执行会阻止本任务继续启动 PowerShell。手动终端只对当前命令有效，不调用模型。
- 任务结束后清除临时命令授权。要立即终止当前任务，请点击停止。在设置的 Agent 与权限页可撤销会话授权。撤销会使进行中的授权失效，无法撤回已经发送的请求或回滚已经执行的操作。

## 全机访问和网络

全机访问默认关闭。首次使用工具时确认当前工作区及目标端点。当前进程内同一范围可以复用确认。切换工作区、端点或重新启动后按新的范围判断。退出应用请使用托盘中的退出选项。

允许通过明确的本地绝对路径列出目录、读取符合限制的 UTF-8 文件。工作区外的写入以及向远程模型提供外部文件内容需要独立确认。系统目录、秘密凭据、网络共享、重解析点、硬链接和超过工具上限的文件仍有访问限制。不会提升管理员权限或绕过 Windows 访问控制。

支持工具调用的模型可以使用 web_search。用 `/search Python pathlib 文档` 或 `联网查询：Python pathlib 文档` 明确给定公开搜索词。全机范围授权后，匹配用户明确输入的词可直接查询。其他搜索词需在输入框确认。搜索只向 https://www.bing.com/search 发送查询参数，不自动上传文件。请勿在搜索词中输入隐私数据。结果来自公共 RSS 接口，可能因地区或服务变化而不可用。结果只用于总结，不会继续调用工具或自动访问结果链接。本功能没有浏览器自动化能力。

## 验收

在 Windows 开发机运行，使用临时工作区、模拟模型和测试凭据。以下命令要求项目依赖已安装。独立 MCP 示例进程需要项目 .deps。

```powershell
$env:PYTHONPATH="$PWD\.ui-deps;$PWD\.deps;$PWD"
$env:PYTHONUTF8="1"
python -m unittest discover -v
python acceptance_v02.py --out "$env:TEMP\ryolume-e2e.json"
python benchmarks/offline_baseline.py --out "$env:TEMP\ryolume-protocol.json"
$env:PLUME_WEBVIEW_REPORT="$env:TEMP\ryolume-alpha3.json"
python desktop_shell.py --self-check
```

专项覆盖五档问候、参数和路径校验、严格审批、任务授权及失效、撤销、拒绝、取消、重复 ID、外部文件授权与搜索披露。真实 WebView2 检查在两次 PowerShell 调用中间写入临时文件，验证命令确实执行两次且复用一次任务授权。付费模型和独立第二台 Windows 机器验收为 NOT_RUN。

Built on the work of others, built for others to build upon.
