# Experimental ChatGPT plan integration (Beta preview)

Status: separate 0.4.1.01beta desktop preview. Actual account catalog authorization was observed in local testing; independently verified live inference is still pending. No modification to the released 0.4.1, the local 0.4.1.5.00release packaging branch, or signing-ci.

Official sources (2026-12-23):
- https://developers.openai.com/siwc/token-sharing-open-source
- https://developers.openai.com/siwc/token-sharing-open-source/sign-in
- https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions
- https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference
- https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server
- https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations
- https://developers.openai.com/siwc/ui-ux-guidelines

Design:
1. One explicit Continue with ChatGPT sign-in, system browser and loopback callback, dynamic registration, PKCE + state + nonce, RS256 identity validation. Separate each issued client/subject pair. Never read another application's credentials.
2. Use a protected local encrypted token store, serialized renewal and explicit logout/revocation. Bridge returns only account labels and model catalog, not tokens. Use account-specific model catalog and show current subscription near model picker, with Manage usage.
3. Initially integrate text Responses with the existing provider picker; keep the paid API and local models. The experimental desktop includes a Continue with ChatGPT button, distinct account registrations, catalog discovery and quick model switching, a plan usage link, and a text-only Responses path. Synthetic signed identities and mock Responses are used by automated tests. A local authorized catalog was observed; live completion is not independently verified.
4. Codex App Server is a separate execution backend. Verify installed official CLI first, then configure stdio JSON-RPC with the app's own authorized OAuth token, preserve bounded workspaces, approvals, streaming, cancellation, and thread resume; no access to existing Codex user token files. No hosted computer-use or Files API claim.
5. Real sign-in requires the account owner to authorize the official OAuth screen; test with an explicit small subscription usage allowance. No silent fallback to billable API; shared plan limits remain in force.

Implemented and offline verified: OAuth URL, callback state/client binding, signed ID token, plan scopes, refresh and revoke protocol, account-specific model catalog, completed text SSE, separate DPAPI protected profiles and actual loopback listener. Focused tests passed; live inference and Codex App Server remain pending. UI was subsequently integrated and verified with six focused tests, 188 total unit tests, 149 native WebView2 checks, 5 E2E, 3 protocol and 9 of 10 field scenarios. Two mock ChatGPT accounts plus existing provider models were selectable; no real account data or subscription allowance used.

Current preview maps exact documented Responses model effort values, rejects unsupported values locally, and places the model name before account information. Beta credentials/profile are isolated. Plan usage is subject to the owner's account eligibility and limits.
