# Windows preview packaging

Use a clean private output folder outside the source tree. Install the source dependencies and prepare the test logs described in the corresponding acceptance report. The reports folder needs units.txt, field.json, webview.json, protocol.json and e2e.json. Stage reviewed source files in Git. Build with Python 3.12 x64, WiX 5.0.2 and WixToolset.UI.wixext.

    python tools/windows/build_preview.py --base <new-output> --reports <reports> --wix <wix.exe> --runtime <Alpha2-portable-zip>

The local build uses the pinned RyoLume v0.3.0-alpha.2 x64 portable ZIP as a runtime source. It checks the archive hash and copies only Python, Python packages and the startup scaffolding. It generates PUBLIC-MANIFEST.json from tracked files and verifies the packaged relative paths. Every ZIP member is read back. The script extracts the MSI without installing the product, compares all payload bytes, then runs the packaged WebView2 check with an isolated temporary profile.

The CLI does not sign or publish. Review dependency metadata, bundled notices, user data exclusion and package hashes before distributing. Validate interactive installation, update and removal on independent test systems separately.
