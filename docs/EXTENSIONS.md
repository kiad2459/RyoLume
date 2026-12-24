# Extension preview

In Extensions, select Skills or RyoLume plugins. Use Select file or paste a SKILL.md / JSON manifest. Review the imported metadata and body. Import is disabled by default. Enable explicitly and select Use next task. Skills are attached only after a separate review of the exact text and destination. No scripts, linked references or arbitrary Python code are automatically loaded.

A declarative plugin manifest has name, version, description, tool (prefix plume_), and operation. Allowed operations: word_count, character_count, line_count, uppercase, lowercase, trim, JSON formatting, text SHA-256, and base conversion. JSON rejects duplicate keys and invalid constants; base input uses source:value->target (for example 16:FF->10). These operations accept supplied text, never local file paths. The input is text; no filesystem or network access is supplied. Add example in the UI imports a word-count plugin. The existing ToolPlugin interface remains a developer extension point, not a sandbox for untrusted code.

MCP remains the standard way to connect general third-party tools. An external Anthropic doc-coauthoring SKILL.md was parsed in a disposable test profile only; it is not included in this source draft.

Original examples (MIT): [JSON formatter](../examples/plugins/json-format.json), [text SHA-256](../examples/plugins/text-sha256.json), [base converter](../examples/plugins/base-convert.json), and [evidence-review SKILL.md](../examples/skills/evidence-review/SKILL.md). Import and enable only what you intend to use. Plugins remain disabled on import; the skill is reviewed before each transfer.
