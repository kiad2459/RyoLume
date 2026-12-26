# LumeGlide change log (formerly RyoLume)

## 0.4.3.14beta — Bounded document output-cap recovery (candidate)

- Default output policy follows model-declared output/context capacity, not the legacy 4096 value. Fixed non-default user settings and the newly explicit fixed mode remain enforced. The shared ledger reserves explicit budgets without treating maximum allowed output as predicted cost. Soft batch time does not interrupt an in-flight response.
- Provider-confirmed output truncation triggers a smaller unverified source partition; final synthesis gets one compact retry. Explicit budget limits and authorization stay enforced.
- Resume old incomplete direct document checkpoints through partitioned analysis, instead of re-sending the full document. A persistently failing output cap disables identical continuation until the cap is raised; verified section evidence remains available.
- DeepSeek streamed Chat Completions and mocked subscription Responses regressions cover actual usage accounting, no partial text promotion, and gap-free coverage. Live provider output quality is not yet verified.

## 0.4.3.13beta — Adaptive budget and Word recovery (candidate)

- Separate explicit hard spend/request/token constraints from adaptive scheduling and physical context windows. Attempt-level usage reservations and settlement distinguish measured provider usage from an estimate.
- Process selected DOCX ranges in bounded chunks; verify ordered coverage before final synthesis; no new tool or file permissions.
- Keep selected-document progress locally protected by Windows DPAPI. Explicit review in the original scope is required to resume; no writes are replayed.
- Retain .12 launcher and companion compatibility. Release requires independent acceptance.

## 0.4.3.00beta — Lume desktop companion (experimental)

- Optional, default-off movable companion shares the main Agent's current state, model and permission flow. Double-click reopens the main conversation; local file drops stage attachments only, never send automatically.
- Local image import and six state-specific images; image-only packs contain no conversations, configuration, paths or credentials. Final character art is not bundled; the official LumeGlide mark is the interaction placeholder.
- Keeps the existing Windows upgrade family and data/profile paths. Let inspiration land lightly.

## 0.4.2.08beta — Local personalization and recording compatibility

- Includes previously unpublished .07 installer, UI and branding changes below; no .07 stable or beta release was published.
- Explicit single-display optical authorization with local DPAPI-bound identity, one-click restoration, opt-in startup restoration off by default, revoke/forget and safe fallback on display changes or denial.
- Explicit recording demo: stop capture and dispose frame pool, freeze the previous GPU texture, then restore the app's original display affinity; reapply exclusion and revalidate the retained display before capture resumes. Actual end-user recorder compatibility is not yet verified; isolated synthetic GPU proof only.
- Local signature library with default and official logo examples, named local custom signatures, preview, selection, deduplication, and safe metadata removal. Existing active signed appearance migrates automatically without changing palette, animation or selection. No private signature is distributed.

## 0.4.2.07beta · Installer appearance

- Brand evolution: Lume derives from Plume (feather/quill), and Glide evokes a smooth, lightweight transition from inspiration to action. Removing the personal name Ryo opens the identity to everyone. 让灵感轻盈落地。
- Windows MSI-created Desktop and Start menu shortcuts now use LumeGlide; the existing product upgrade identity, installation path, update feed and profile remain. Portable packages migrate only matching, verified legacy shortcuts after successful startup, without overwriting collisions or custom names.
- First-install wizard now embeds the exact application wordmark SVG and renders its continuous signature, connected rails, star press and flowing light in native vector graphics.
- Preparation, real installer progress and verified completion transition smoothly; Windows reduced-motion settings are respected.
- Installation consent, actual Windows Installer progress, cancellation/rollback, path and version verification remain authoritative. No personal custom branding included.
- Fix the reasoning-strength slider appearing through the Settings page; close it on navigation and retain selected reasoning.
- Correct custom appearance dropdown persistence, keep the native Acrylic backing stable during rapid opacity changes, reapply composition when focus or window size changes, and show the real blur mode.
- GPU optical mode permits adjustable blur without requiring refraction. Soften hard window/composer outlines with curvature-aligned highlights, and remove agent reply avatars without leaving a gutter. Hide the separate Codex composer button while retaining the selected model and model-menu settings entry.

## 0.4.2.06beta · Practical Agent candidate

- Explicit local text creation, named-file literal search, line lookup and directory listing without a model or API key; allowed local scope, permissions and verified readback remain.
- Tools → Local quick tasks; no forced remote fallback. Existing drafts and attachments are protected.
- Recovery entry in interrupted conversations, journal goal/scope checks and destination-fingerprint replay protection. A new user instruction is required before repeating prior mutations.
- Optional idle tool engine prewarming; defaults off and increases memory usage. The measured local fixture shifts preparation before the task; no claim of faster provider inference.
- No companion prototype or private character art is included in this practical build. Experimental, unsigned, separate Beta channel. Stable unchanged.

## 0.4.2.02beta · Local Windows x64 candidate

- Narrow workspace requests can return files, lines and SHA-256 locally. Scoped evidence, cancellation and budgets remain active on model tasks. Local comparisons are in the [candidate report](docs/V04202BETA-CANDIDATE.md).
- Reviewable video stills, batch cancellation and content-aware document caching. File cards retain the verified destination after moves. Source code can be previewed and located without launching it.
- Aligned the collapsed workspace picker at high DPI. Preserved the A+ wordmark and static shortcut icon. Custom signatures can animate a distinct lower stroke without changing handwriting. The self-contained optical helper has a pinned manifest. Live display capture is opt-in and unverified.
- Separated packaged Beta data from older shared profiles. Existing independent Beta profiles take precedence. Copying legacy preferences and conversations is opt-in. The prior Windows installer line and release tags remain unchanged.
- No public release, signing, remote speech, live subscription or paid model test is implied.

## 中文变更摘要

明确路径的本地查阅、附件缓存与取消、文档成果定位及异常恢复得到改进。工作区按钮在收起侧栏后与菜单对齐。通用签名动效只改变可识别下划线的颜色。旧资料由用户选择是否迁移。安装包的产品版本号为 0.4.12，应用内版本为 0.4.2.02beta。正式版保留。签名、真实选屏效果和付费模型质量未验收。

早期记录见 [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md)。项目沿用 MIT 许可证，署名纸谢。