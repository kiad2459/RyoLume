# Release gates and verification history

- [x] Baseline: 95 offline automated tests and 100 WebView2 smoke checks.
- [x] RyoLume branding, scoped-access regression and warning-label layout: 96 automated tests, 103 real WebView2 checks.
- [x] Fresh-source setup in a new temporary directory on development Windows machine (baseline).
- [x] Source-only candidate, README, architecture, contribution/security guidelines, community conduct, release note draft.
- [x] Initial direct dependency license metadata review; no vendored dependencies in the source candidate.
- [x] Owner selected RyoLume name and new SVG identity; owner requested stopping further trademark screening. This is not legal clearance.
- [x] Owner selected MIT and public copyright notice 纸谢.
- [x] Owner approved public kiad2459/RyoLume; empty public repository created.
- [ ] Final review of manifest, privacy, assets, authorship and dependency notices.
- [ ] Reproduce setup on a clean independent Windows installation (not yet verified).
- [ ] Test actual model provider with a small approved cost budget; mocks do not establish live model performance.
- [ ] Review experimental account-scope limitations, command egress and revocation before publication.
- [x] Owner approved initial public Alpha, tag v0.3.0-alpha.1. External live cost metrics and independent Windows machine remain unverified.

## v0.4.1 developer preview

- [x] 140 offline automated tests, 136 desktop and real installed WebView2 checks, five E2E and three protocol checks.
- [x] Same-machine MSI preview upgrade, manifest integrity, uninstall and cleanup.
- [x] Public source manifest and MIT notices checked; no private configuration, keys, chat history or local runtime included.
- [ ] Independent Windows machine and live paid model tests remain outside this preview.

The official repository is public: https://github.com/kiad2459/RyoLume. Release-specific source and packages are tied to the version tag; follow-up documentation on main may clarify the release verification.

## v0.4.1.01beta local candidate

- [x] 182 unit, 147 source WebView2, 5 offline E2E, 3 protocol checks; 9 field tasks passed / one NOT_IMPLEMENTED.
- [x] Explicit collaboration, memory isolation, file receipt and extension tests.
- [x] Comparison against v0.4.1 with a local fixture, not a paid model.
- [ ] Independent Windows installation, live model quality, formal signing, macOS and Linux real desktop tests, general computer/browser control.
- [ ] Public release not authorized for this candidate. Package verification is separately recorded with the local build.
