"""Honest build identity for UI diagnostics; not a release publication record."""
APP_VERSION="0.4.2.05beta"
# Notes belong to a specific installed version, not a network response.
RELEASE_NOTICE_VERSION="0.4.2.05beta"
RELEASE_NOTICE={
    "zh-CN": [
        "继承 .03 任务恢复和 .04 本地桌面、公开网页与文档读取功能。",
        "更新遇到断网后自动重试，支持保存未完成的下载并在重启后续传；完整安装包仍须通过 SHA-256。",
        "Beta 可查看并下载较旧但最新的正式版，正式版与 Beta 独立安装，不自动降级或覆盖资料。",
        "对话内加入真实执行阶段、矢量活动动画与耗时；思考档位从按钮上方无挤压展开，工作区名称不再挤动标题栏。",
        "测试版仍不代表通用桌面控制、登录网页操作或受信任的软件签名。"
    ],
    "en": [
        "Includes task recovery from .03 and bounded local desktop, public web and document actions from .04.",
        "Interrupted downloads retry and resume, including across restart; full SHA-256 verification remains required.",
        "Beta displays the latest stable version even when older; separate installation protects both profiles, without automatic downgrade.",
        "In-chat execution stage, vector animation and elapsed time; effort slider expands above its fixed anchor and workspace labels no longer move the title bar.",
        "Beta limitations: no generic desktop control, authenticated browsing or trusted Windows signature."
    ]
}
BUILD_ID="0.4.2.05beta+candidate"
BUILD_DATE="2026-12-24"
LICENSE_STATUS="MIT"
PROJECT_HOMEPAGE="https://github.com/kiad2459/RyoLume"
ISSUE_TRACKER="https://github.com/kiad2459/RyoLume/issues"
UPDATE_CHANNEL="GitHub Releases · public and preview"
CONTRIBUTORS=["纸谢"]
