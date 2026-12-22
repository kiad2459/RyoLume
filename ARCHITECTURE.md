# Architecture

- desktop_ui.html, desktop.js, desktop.css, memory.js, memory.css: trusted local WebView2 frontend, no external site rendered on privileged bridge.
- desktop_shell.py: window lifecycle, validated UI API, provider/session management, approvals and task event queue.
- agent_engine.py, model_provider.py, model_capabilities.py: LangChain execution and provider-specific controls; unsupported reasoning parameters are not sent.
- core.py, tool_plugins.py: local workspace access, tool registry, scoped reads and writes, command review.
- permission_policy.py, credential_store.py, rate_limit.py, audit_log.py: independent approvals, local credential support, finite retry.
- history_store.py, local_memory.py, context_pack.py, local_work.py, task_metrics.py, loop_guard.py: local state, selective retrieval, context consolidation, budgets, duplicate-work detection.
- mcp_client.py and mcp_hub.py: explicitly enabled MCP tool connections and approval.
- tests: offline and simulated provider protocol tests plus real desktop self-check on interactive Windows.

Model/tool permissions remain distinct from external data transfer. Native code and MCP processes are not an OS sandbox. Extend through documented interfaces; do not bypass authorization.

- extension_store.py and extensions.js: explicit imported SKILL.md guidance plus declarative read-only plugin operations, opt-in per task.
- desktop_ui.html: in-window SVG handwriting startup, released after initialization.

- tray_runtime.py: profile-scoped single-instance signal, local system tray, restore and explicit exit. No auto-start registration.

- account_access.py: opt-in, account-scope fixed-disk text tools with protected-path checks, read/command egress review and explicit write approval. This is not OS isolation.
