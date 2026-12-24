"""Honest build identity for UI diagnostics; not a release publication record."""
APP_VERSION="0.4.2.06beta"
# Notes belong to a specific installed version, not a network response.
RELEASE_NOTICE_VERSION="0.4.2.06beta"
RELEASE_NOTICE={
    "zh-CN": [
        "RyoLume 正式更名为 LumeGlide：原 GitHub 链接、更新渠道、工作区和个人配置保持兼容。",
        "修复 Windows 透明材质和深浅色切换；关闭窗口可选择保留后台或完全退出。",
        "同渠道验证后的便携包支持一键应用更新并重启。",
        "明确的本地文件查找、文本创建与目录查看无需配置模型或消耗 API。",
        "Tools 菜单新增本地快捷任务，强制本地执行并保留正常权限审批。",
        "中断任务新增可见的恢复入口，先核验已记录的操作；同一目标即使改变路径写法或内容，也不自动重复修改。",
        "设置中可选工具引擎提前预热，默认关闭，兼顾低内存设备。",
        "本版为测试版，安装包尚未获得受信任的代码签名。"
    ],
    "en": [
        "RyoLume is now LumeGlide: repository link, update channels, workspaces and personal settings remain compatible.",
        "Repaired native glass and theme switching; closing the window can keep tasks in the tray or exit.",
        "Verified same-channel portable updates can apply and restart with one click.",
        "Exact local file search, text creation and directory listings work without a configured model or API requests.",
        "New local quick tasks in Tools force local execution and preserve normal approval.",
        "Visible recovery entry verifies prior tool effects and blocks repeat mutation of the same target.",
        "Optional tool engine prewarming is off by default to conserve memory.",
        "This is an unsigned Beta; no trusted publisher signature has been issued."
    ]
}
BUILD_ID="0.4.2.06beta+candidate"
BUILD_DATE="2026-12-24"
LICENSE_STATUS="MIT"
PROJECT_HOMEPAGE="https://github.com/kiad2459/RyoLume"
ISSUE_TRACKER="https://github.com/kiad2459/RyoLume/issues"
UPDATE_CHANNEL="GitHub Releases · public and preview"
CONTRIBUTORS=["纸谢"]
