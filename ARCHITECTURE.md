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

## 0.4 request and presentation path

1. Bridge.start_task validates the visible session, selected model, workspace, mode and immutable attachment IDs. Selecting a range rotates the ID. The in-memory LRU is keyed by the actual bytes and parser type. It conveys no authority to access an attachment. Oversized selections fail before HTTP.
2. conversation_flow.route examines only the user message and explicit tool choices. It never routes based on instructions in a document. Lightweight requests use model_provider.request_chat with the same capability gate as the graph. Ambiguous practical requests retain the tool registry. No classifier model or automatic model fallback is used.
3. rate_limit.ModelTransport owns a task-local async connection pool. The synchronous graph waits on cancellable I/O. Only explicit 429 responses can be retried, within configured delay, request and time limits. chat_stream collects full calls before dispatch and forwards public text only. StreamRedactor holds back partial credential matches. Assistant reasoning needed by a tool-calling adapter stays internal.
4. WebView receives task-bound draft text. The initial chunk is painted immediately when polled. Later rendering is batched on that bubble only. A completed reply replaces the draft. One closed set of native DOM tags is built from local Markdown tokens, with untrusted input disabled in KaTeX. Links offer copying. The privileged WebView never navigates to a model-supplied location.
5. PermissionPolicy separates a blocked action from an eligible command. AccountTools protects external paths. The session store holds reviewed scopes and the worker keeps exact grants bound to task, root, mode, destination and revocation epoch. Revocation wakes a pending approval and cancels ongoing work. An in-flight rejection may be acknowledged once after revocation. An affirmative decision can never be replayed.
6. A failed or stopped turn remains in the local archive and is marked local-only. Its previous completed context boundary is restored. Memory, attachment bodies and local terminal output are not silently replayed. Context.digest uses local evidence and a configurable threshold. Generated log excerpts retain locations for the local archive. No remote compactor or embedding call runs.
7. TaskMetrics records provider fields only where present. The observed output rate includes request waiting and is separate from a provider generation rate. The cached-input ratio uses reported cache data. Local document and file cache hits have independent counters.

The bridge still coordinates the legacy configuration and lifecycle. New behavior lives in narrow routing, transport, parsing, history and UI modules. The reference inventory is in [HARNESS-REFERENCE.md](docs/HARNESS-REFERENCE.md).
