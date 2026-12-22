# Extension preview

In Extensions, select Skills or RyoLume plugins. Use Select file or paste a SKILL.md / JSON manifest. Review the imported metadata and body. Import is disabled by default. Enable explicitly and select Use next task. Skills are attached only after a separate review of the exact text and destination. No scripts, linked references or arbitrary Python code are automatically loaded.

A declarative plugin manifest has name, version, description, tool (prefix plume_), and operation. Allowed operations: word_count, character_count, line_count, uppercase, lowercase, trim. The input is text; no filesystem or network access is supplied. Add example in the UI imports a word-count plugin. The existing ToolPlugin interface remains a developer extension point, not a sandbox for untrusted code.

MCP remains the standard way to connect general third-party tools. An external Anthropic doc-coauthoring SKILL.md was parsed in a disposable test profile only; it is not included in this source draft.
