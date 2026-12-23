# Windows CI and code signing status

RyoLume is preparing to apply for an open-source code-signing service. **No certificate has been issued, and the v0.4.1 public downloads are unsigned.** No signed release or service endorsement is claimed.

The Windows build workflow runs offline unit tests, scripted protocol and end-to-end scenarios and the actual WebView2 self-check before building MSI and portable ZIP packages. The pinned v0.4.1 portable ZIP supplies only the bundled Python runtime and third-party dependency files; the launcher and application source are taken from the checked-out commit. The runtime checksum is verified before extraction. Self-checks run with isolated profiles and loopback model fixtures. The workflow publishes temporary CI artifacts, not GitHub releases, and cannot access model keys or signing credentials. A failed test prevents the package artifact upload.

The first successful hosted-runner build is still pending. Each production release will require maintainer review and explicit signing approval after a provider accepts the project. Signatures, fresh hashes and public download files must be validated before publication.

Maintainer: GitHub account [kiad2459](https://github.com/kiad2459), author 纸谢. See the [privacy and permissions disclosure](../README.md#safety-and-known-limitations) and [security reporting policy](../SECURITY.md).
