# 0.4.1.03beta — 交互候选

以已公开 .02beta 为独立基线。正式版与 Beta 保留独立安装身份、账号凭据和历史，用户可选择同一项目工作区。

- 右键编辑菜单使用 RyoLume 主题、SVG 图标和快捷键，剪切、复制、粘贴和全选保留原有明确用户动作边界。WebView2 默认上下文菜单已在实际宿主检查中确认关闭；窗口自动化验证自绘菜单与动作。实际鼠标操作待可见测试窗口验证。
- 推理强度为宽光带、连续流动效果，视觉速度与亮度随受支持的离散模型档位变化；尊重减少动态效果设置。仅表现已选档位，不伪造实际推理进度。
- 订阅文字预览明确显示 Persistent 按钮不可用的原因；实际 Codex 工具执行运行时未接通，不启用虚假的持续模式。
- 206 单元测试、177 项实际 WebView2 窗口检查、5 E2E、3 协议场景及固定场景 9/10；全为本机隔离验证，不宣称真实模型推理表现。
- 下一阶段以官方 Codex app-server 协议的模型目录、thread/goal/set/get/clear 与官方 Sign in with ChatGPT 接入路径为依据；当真实运行时/账号及模型支持均验证后再启用。
  - https://learn.chatgpt.com/docs/app-server
  - https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server
  - https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations
- Beta 仍未获公开信任的代码签名。稳定版不变。
