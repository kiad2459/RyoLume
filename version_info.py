"""Honest build identity for UI diagnostics; not a release publication record."""
APP_VERSION="0.4.2.08beta"
# Notes belong to a specific installed version, not a network response.
RELEASE_NOTICE_VERSION="0.4.2.08beta"
RELEASE_NOTICE={
    "zh-CN": [
        "个性签名库：默认和官方示例永久保留；可导入、命名与预览多个本地签名，旧自定义签名自动纳入并保留选中状态、颜色和动画。",
        "桌面光学效果支持记住明确授权的同一显示器、一次性选择及一键恢复；启动自动恢复默认关闭。",
        "录屏演示模式先停止桌面采样并冻结 GPU 背景，再恢复软件可捕获性；退出时先恢复防递归保护。实际录屏兼容性仍待本人验证。",
        "统一/分层玻璃和透明度拖动修复，独立模糊、柔化边界、隐藏对话头像与独立 Codex 按钮。",
        "品牌升级：Lume 源自 Plume（羽毛、羽笔），Glide 寓意从灵感到行动的轻盈顺畅。去掉个人名 Ryo，是为了让每个人都能参与、定制和拥有这款开源助手。让灵感轻盈落地。",
        "桌面与开始菜单中由安装程序或便携版管理的快捷方式迁移至 LumeGlide；旧安装标识、更新渠道、用户目录与配置保留。自定义名称、重名项和任务栏固定项不强制修改。",
        "安装向导采用 LumeGlide 正式签名；连笔、双轨流光与星形压印相连。",
        "安装准备、实际进度、完成页面使用平滑过渡，并尊重系统减少动画设置。",
        "安装事务仍由 Windows Installer 执行；取消、回滚、版本和路径核验保持不变。",
        "此版本为测试版，安装程序尚未获得可信发布者签名。"
    ],
    "en": [
        "Local signature library: keep default and official examples, import, name, preview, switch and preserve an existing custom signature on upgrade.",
        "Remember one explicitly authorised monitor; restore with one click, optional startup restore defaults off.",
        "Recording demo stops capture, freezes the GPU backdrop, and restores app capture visibility. Live optics resume only after exclusion and monitor checks; actual recorder compatibility remains to be tested.",
        "Brand evolution: Lume comes from Plume (feather or quill); Glide evokes a smooth, lightweight transition from inspiration to action. Removing the personal name Ryo opens the identity to everyone. Let inspiration land lightly.",
        "Managed Desktop and Start menu shortcuts migrate to LumeGlide. The historical install identity, update channels, data paths and preferences remain; custom names, collisions and taskbar pins are not forcibly changed.",
        "Setup uses the application's official handwritten signature, connected rails and star press.",
        "Preparation, actual installation and completion now transition smoothly, respecting Windows reduced motion.",
        "Windows Installer still performs the transaction; cancellation, rollback, and installed version/path checks remain unchanged.",
        "Fixed the orphaned effort slider, glass scope persistence and native backing during rapid opacity changes. GPU blur is independent of refraction.",
        "The separate Codex composer button is hidden; model-menu settings and execution are preserved.",
        "This is an unsigned Beta; no trusted publisher signature has been issued."
    ]
}
BUILD_ID="0.4.2.08beta+candidate"
BUILD_DATE="2026-12-24"
LICENSE_STATUS="MIT"
PROJECT_HOMEPAGE="https://github.com/kiad2459/RyoLume"
ISSUE_TRACKER="https://github.com/kiad2459/RyoLume/issues"
UPDATE_CHANNEL="GitHub Releases · public and preview"
CONTRIBUTORS=["纸谢"]
