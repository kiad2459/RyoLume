# Acknowledgements

RyoLume is an independent Python/LangChain implementation. Public projects below informed design boundaries and terminology only; no UI code, source files or visual assets were copied or vendored. Names are used for compatibility and attribution only; there is no affiliation or endorsement.

## Public references (checked 2026-12-22)

- [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) — **MIT License**. Read README and [docs/user/guide/providers.zh.md](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/providers.zh.md): write-only credentials, provider cards / grouping, model list refresh with fallback, capability and gating explanations, plugin-oriented boundaries. RyoLume uses its own Python code, UI and a Windows Credential Manager boundary (not DSH's credential file).
- [Qwen Code Configuration settings](https://github.com/QwenLM/qwen-code/blob/main/docs/users/configuration/settings.md) and [repository LICENSE](https://github.com/QwenLM/qwen-code/blob/main/LICENSE) — **Apache-2.0**. Consulted public configuration / approval / trusted-folder organization; no Qwen code or interface art is included.
- [Codex CLI](https://github.com/openai/codex) — **Apache-2.0**. Read [docs/config.md](https://github.com/openai/codex/blob/main/docs/config.md), [docs/execpolicy.md](https://github.com/openai/codex/blob/main/docs/execpolicy.md) and [LICENSE](https://github.com/openai/codex/blob/main/LICENSE): configuration layers, explicit approval / execution policy vocabulary and separation. RyoLume's approval and tool loop is independently implemented on LangChain.
- [DeepSeek API Docs — 上下文硬盘缓存](https://api-docs.deepseek.com/zh-cn/guides/kv_cache/) — official provider documentation (not a code license). Confirmed usage fields prompt_cache_hit_tokens / prompt_cache_miss_tokens, that exact prefix units matter and caching is best-effort, not a 100% guarantee. RyoLume measures those fields only when returned and never asserts cache forcing.
- [LangChain](https://github.com/langchain-ai/langchain) and [LangGraph](https://github.com/langchain-ai/langgraph) — external runtime dependencies, MIT License (installed distribution metadata); used through their public Python package APIs.
- [DeepSeek API](https://api-docs.deepseek.com/) and [Ollama API docs](https://docs.ollama.com/api/openai-chat-completions) — provider interface documentation; names and endpoints for interoperability.

Full source / license / what was consulted is in [docs/REFERENCES.md](docs/REFERENCES.md).

## Third-party dependencies

See installed package metadata (analyzed 2026-12-22) and requirements.txt:

| Package | Installed / pinned | License |
|---|---|---|
| langchain | 1.7.1 | MIT |
| langchain-core | 1.9.6 | MIT |
| langchain-openai | 1.8.11 | MIT |
| langchain-deepseek | 1.2.1 | MIT |
| langgraph | 1.3.5 | MIT |
| langsmith | 0.18.2 | MIT |
| pydantic | 2.14.4 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |
| openai (transitive) | 3.74.1 | Apache-2.0 |
| pywebview | 6.2.1 | BSD-3-Clause |
| bottle (pywebview dependency) | 0.13.5 | MIT |
| pythonnet (pywebview Windows dependency) | 3.2.1 | MIT |
| cffi | 2.1.1 | MIT-0 |

All other transitive dependencies keep their own licenses in .deps / .ui-deps distributions; do not redistribute dependency folders. This project does not bundle third-party source files. The exact license texts ship inside distribution metadata / upstream repositories.

## Brand assets

The A2 Passage feather, custom RyoLume lettering, UI line shapes and previews in assets/branding are vector paths and geometry drawn for this project (see assets/branding/README.md and assets/branding/refined-a/README.md). No third-party icon library, stock art, logo or font file is included. Segoe UI / Microsoft YaHei UI are system-provided fonts used in previews under their system licenses. No trademark search was performed.

## RyoLume license status

The project owner has **not yet selected a license** for RyoLume's own source code or brand assets. No LICENSE file is claimed or implied; do not publish or redistribute until the owner confirms licensing. The MIT / Apache-2.0 licenses above apply only to the respective referenced projects/dependencies. See ROADMAP.md V0.2 gate and docs/REFERENCES.md.
