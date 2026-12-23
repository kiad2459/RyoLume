# Third-party dependency overview

The source candidate references installed dependencies through requirements.txt, rather than bundling their binaries. Installed direct-dependency metadata reviewed on 2026-12-22: LangChain 1.7.1, langchain-openai 1.8.11, langchain-deepseek 1.2.1, MCP 1.30.0 and PyYAML 6.0.5 report MIT; HTTPX 0.29.0 and pywebview 6.2.1 report BSD-3-Clause. The local transitive clr_loader 0.3.1 LICENSE also says MIT. This is a metadata check, not a comprehensive legal clearance. Preserve dependency notices when redistributing binaries; current source distribution does not vendor those dependencies. Obtain final dependency versions and review notices after a clean installation.

Attachment parsing uses pypdf 6.21.4 (BSD-3-Clause), with its license retained in binary distributions. DOCX extraction uses the Python standard library.

The Windows desktop includes the MIT-licensed browser bundles of markdown-it 15.2.0 and KaTeX 0.19.1. See [asset hashes, registry links and notices](../vendor/README.md). Included transitive notices cover mdurl, entities, uc.micro, linkify-it and punycode.js. No external scripts or font fetches are needed for the MathML renderer. This inventory is limited to the files in this build.

Local 0.4.1.01beta adds pinned Pillow, python-docx, lxml, openpyxl, et-xmlfile and defusedxml. The wheel hashes are locked in tools/windows/document-wheels.json; staging verifies the locked bytes, preserves distribution metadata and license files. Binary package inventory is generated at packaging time.
