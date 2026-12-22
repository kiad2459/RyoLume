<p align="center"><img src="assets/branding/ryolume/wordmark.svg" alt="RyoLume" width="220"></p>

<p align="center"><strong>Your Personal Agent. An open foundation to build upon.</strong></p>

> v0.3.0-alpha.1 · Windows developer preview · MIT License.

RyoLume is a Windows-first personal agent built with Python, LangChain and WebView2. It brings model providers, local development tools, conversation history and user-controlled permissions into one application.

Built on the work of others, built for others to build upon.

## What works in the current candidate

- Model-provider setup, model discovery and capability-aware reasoning controls.
- Workspace file analysis, editing and approved PowerShell commands.
- Persistent conversation history, archive/restore, response-style preferences and local memory retrieval.
- Live task activity and usage tracking using provider-reported data.
- Close to the Windows notification area without stopping an active task; restore or explicitly exit from the tray.
- MCP connection and approved tool use; opt-in standard SKILL.md text import and declarative, read-only RyoLume plugins. Bundled scripts and arbitrary native plugin code are not imported or executed.

## Getting started on Windows

1. Install Python 3.12 x64 and Microsoft Edge WebView2 Runtime.
2. Extract the source into a writable folder, then run Setup.cmd to install dependencies locally.
3. Run bootstrap.pyw with pythonw (or py -3.12 bootstrap.pyw for troubleshooting). The preview profile can be opened with --memory-profile.
4. Add your own model provider, test the connection, then add a test workspace. Sending a message authorizes chat to the chosen provider; workspace data, external file reads, memory and MCP have separate controls. Review operation approvals. Never use production secrets or important project files for initial tests.

## Safety and known limitations

Local command execution is not an operating-system sandbox. A process can act with the current Windows account's privileges. Opt-in full computer access is an experimental account-scope mode, not admin elevation or an OS sandbox. It is not a default; sensitive/reparse paths are blocked, workspace text edits and allowlisted read-only commands use explicit session consent; external file disclosure, outside edits and other commands remain reviewed, and unsupported paths are rejected. MCP servers are executable third-party software or remote services; connect only trusted servers and review their permissions. Private workspace contents can be sent to the configured model after applicable user approval. API charges are model/provider dependent. Local memory and conversation archives are not separately encrypted; use the UI to manage or remove records. No guaranteed token savings or model-quality superiority are claimed.

## Tests

Local verification: 96 automated tests, 103 actual WebView2 window checks and five previously verified offline end-to-end tasks on the development Windows computer. The earlier clean-source setup passed on this same Windows computer; a second independent installation and controlled live-provider benchmarks have not been completed. Mock model/tool tests are not live model performance evaluations. A second independent Windows machine setup and controlled live model cost benchmarks remain unverified.

Set PYTHONPATH to the local .deps directory or use a Python virtual environment with requirements.txt installed; run python -m unittest -v with the project test modules (test_*.py). See CONTRIBUTING.md and RELEASE-CHECKLIST.md.

## Open development

We aim to make the core understandable, extensible and reproducible for other contributors. See ARCHITECTURE.md, ACKNOWLEDGEMENTS.md and docs/REFERENCES.md.
RyoLume software is open source under the [MIT License](LICENSE). Copyright (c) 2026 纸谢. MIT permits commercial use, modification and distribution while requiring retention of the copyright and license notice. Branding is handled separately; see [BRAND.md](BRAND.md). First public Alpha; see the release notes for limitations. Trademark screening is preliminary, not legal clearance.

## 中文简介

RyoLume 是面向 Windows 的个人智能助手及可扩展 Agent 基础。我们致力于开放协议、轻量的本地记忆、可观测执行以及同等质量下更有效的 API 使用。沿着前人的道路走来，也为后来者留下一条路。
