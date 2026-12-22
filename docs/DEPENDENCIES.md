# Third-party dependency overview

The source candidate references installed dependencies through requirements.txt, rather than bundling their binaries. Installed direct-dependency metadata reviewed on 2026-12-22: LangChain 1.7.1, langchain-openai 1.8.11, langchain-deepseek 1.2.1, MCP 1.30.0 and PyYAML 6.0.5 report MIT; HTTPX 0.29.0 and pywebview 6.2.1 report BSD-3-Clause. The local transitive clr_loader 0.3.1 LICENSE also says MIT. This is a metadata check, not a comprehensive legal clearance. Preserve dependency notices when redistributing binaries; current source distribution does not vendor those dependencies. Obtain final dependency versions and review notices after a clean installation.

Attachment parsing uses pypdf 6.21.4 (BSD-3-Clause), with its license retained in binary distributions. DOCX extraction uses the Python standard library.
