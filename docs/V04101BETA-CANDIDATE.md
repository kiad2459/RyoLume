# RyoLume v0.4.1.01beta — Beta preview / 测试版

Baseline v0.4.1 (4b5ec1d) preserved. This is the Beta line. Existing public v0.4.1 and its installation are preserved. Beta source and installer are kept distinct; promotion requires a separate review.

## Functional delivery / 功能

- 真实 Word/Excel/CSV/TXT/Markdown 生成、哈希和回读，聊天内文件卡片、可滚动 Excel 结果表格及原始文本；批量移动先确认清单，不覆盖已有文件。
- 选定工作表、行或页后发送，支持图片输入的模型才接收已处理图像；附件可取消。
- Memory: saves of exact duplicates are idempotent within their original scope; repeated text is sent once, and transfer still requires an applicable explicit decision. Existing records are retained.
- Team: prefix a text task with /team. The planner and reviewer receive no tools. Only the executor inherits existing permission gates; shared budget caps all requests, and low budget uses the ordinary path. Review is based on reported results, not independent verification. No attachment team mode in this preview.
- New original [plugins and Skill](EXTENSIONS.md); imported items are disabled and require explicit enablement.
- Startup bounds fit the actual monitor; source DPI geometry and native UI verified on the development PC. Hosted CI and signing are separate and remain unverified for this change.
- Update code validates the official release, digest and strictly increasing MSI version; no silent installation.

## Additional Beta features

- Official ChatGPT account sign-in and catalog, text-only Responses preview, model-first picker and documented per-model reasoning effort. Live inference is pending independent validation, and Codex App Server is not connected.
- Stable and Beta update availability are shown together, with separate requested downloads and checksum checks; no silent install or downgrade. Beta install identity and local credentials are separate.
- Startup and sidebar Beta badges, localized version notice, optional suppression until the next version.
- Development policy: major changes first land in Beta. Aim to keep Beta two or three substantive iterations ahead; promote only after testing and user review.

## Final offline beta acceptance

196 automated tests, 162 real native WebView2 checks, 5 E2E checks and 3 protocol checks passed. Nine of ten field scenarios passed; the general desktop/browser control scenario remains NOT_IMPLEMENTED. No paid or real subscription inference was used in the automated tests.

## Earlier candidate evidence

182 unit tests, 147 actual source WebView2 checks, 5 isolated E2E, 3 protocol checks: all passed. Field scenarios: 9 PASS, 1 NOT_IMPLEMENTED (general browser / desktop control). Public search was verified via a controlled RSS fixture, not a live service; actual local command execution and file I/O were exercised. The team UI verified exactly three role requests, only the executor with tools. [Screenshots](evidence/v04101beta/screenshots/README.md).

| Fixed DOCX loopback test (median) | 0.4.1 | Local candidate |
| --- | ---: | ---: |
| Cold first visible text | 215.72 ms | 228.47 ms |
| Warm first visible text | 116.98 ms | 114.98 ms |
| Cold attachment parsing | 1.94 ms | 13.88 ms |
| Warm attachment parsing | 0.22 ms | 0.24 ms |
| Model requests per task | 1 | 1 |

Same test document, same model ID and reasoning effort, fixed local response; 3 cold and 15 warm samples per version. Cold parsing increased with the newer parser; warm behavior is comparable. No real provider latency, billing, cache or model-quality claim.

## Known limits / 限制

- Windows x64 candidate only, WebView2 required. Same development computer; no claim of independent machine / Windows 10 validation. No general desktop computer-use, no formal signed binary, no macOS/Linux release.
- The full computer scope mode is not an OS sandbox, does not elevate UAC, and does not silently approve sensitive data transmission.
- ChatGPT subscription text preview is experimental; account authorization/catalog observed, independent real inference and Codex execution engine remain unverified.
- No pre-existing public release or default branch was changed. Beta releases must remain marked Pre-release; promotion is separate.

Version correction: exact 0.4.1.01beta source rerun: 182 unit, 147 WebView2, 5 E2E, 3 protocol, 9/10 field tasks. The performance comparison above is from the identical functional candidate immediately before the version-only rename.
