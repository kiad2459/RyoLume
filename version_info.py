"""Honest build identity for UI diagnostics; not a release publication record."""
APP_VERSION="0.4.2"
# Notes belong to a specific installed version, not a network response.
RELEASE_NOTICE_VERSION="0.4.2"
RELEASE_NOTICE={
    "zh-CN": [
        "继承 .03 的本地任务恢复与文件交付核验。",
        "明确的桌面应用查询和单窗口切换走 Windows 原生能力，不调用模型。",
        "输入明确的公开 HTTPS 网页链接，可本地读取静态正文；不使用登录状态、不执行网页脚本。",
        "直接读取工作区 PDF、Word、Excel 文档的指定范围，减少重复模型调用。",
        "本版不包含通用桌面点击、登录网页操作；真实桌面折射仍属实验功能。"
    ],
    "en": [
        "Inherits the .03 verified task-recovery and delivery safeguards.",
        "Explicit application listing and unambiguous window focus use native Windows with zero model calls.",
        "Read directly supplied public HTTPS static text; no browser login or JavaScript execution.",
        "Explicit workspace PDF, Word and Excel ranges are read locally, without model requests.",
        "Limitations: no general desktop clicking, authenticated browsing or live-provider quality claim; live optical refraction remains experimental."
    ]
}
BUILD_ID="0.4.2+candidate"
BUILD_DATE="2026-12-24"
LICENSE_STATUS="MIT"
PROJECT_HOMEPAGE="https://github.com/kiad2459/RyoLume"
ISSUE_TRACKER="https://github.com/kiad2459/RyoLume/issues"
UPDATE_CHANNEL="GitHub Releases · public and preview"
CONTRIBUTORS=["纸谢"]
