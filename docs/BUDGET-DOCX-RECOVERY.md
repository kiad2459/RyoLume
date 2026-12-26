# Adaptive budget and selected-DOCX recovery

This candidate fixes a regression in which a UTF-8 byte count was treated as an input Token limit before dispatch. Do not use a provider's context window, RAM/VRAM, or the application's default batch thresholds as a task admission limit.

## Runtime behavior

- Model/provider context window limits individual requests. Local resource hints choose scheduling and chunk size. The default batch thresholds (12 requests / 50,000 total Tokens / 300 seconds, legacy guard 60,000 input Tokens / 20 steps / 120 seconds) are adaptive when not explicitly configured. Only verified progress allows another bounded batch. No-progress and repeated failures still stop.
- Explicit non-default limits are migrated conservatively as hard limits; explicit saves retain hard-limit provenance in `budget_policy`. User-approved persistent jobs remain bounded. Hard constraints, permissions and provider errors are not silently bypassed.
- The shared TaskBudget attempt ledger reserves before dispatch, identifies attempts independently of threads, settles provider-reported usage once and marks missing usage as an estimate/unknown (not a bill). No write operation is result-cached.
- Document-only routing is read-only and limited to user-selected ranges. DOCX parsing is streamed and records paragraphs, headings and table rows. A small document can be handled directly; large documents are segmented and map/reduce evidence is verified against the selected partition. UI coverage is not a guarantee of model factual accuracy; omitted headers, notes or unsupported embedded content are disclosed.
- The progress record is bound to the selected content revision, conversation, workspace, provider endpoint/model, reasoning and authorization scope. Windows uses CurrentUser DPAPI, separate per-record purpose, atomic replacement and expiry after 24 hours. A non-Windows implementation uses memory-only storage. Raw text and credentials are not added to metrics.
- On a hard stop, the recovery card shows coverage and usage. Review the destination and remaining work. Continue is explicit and an extra one-task hard budget requires specific confirmation; this is not a global setting change. Changed selection, revoked scope, expired or incomplete records, uncertain spend with a hard limit and potential side effects can defeat automatic resume. Legacy attachment pauses may need a fresh selection.
- End removes the matching task checkpoint; it does not delete the chat. The generic side-effect journal remains separate and no write is replayed automatically.

The ChatGPT subscription text route also runs the selected-DOCX scheduler. Its actual Responses wire payload is metered before dispatch. It has no verified max-output parameter: an explicit total-token or spend cap cannot safely reserve output and therefore stops before sending with a visible limitation. Account logout invalidates its protected checkpoints. Mocked Responses tests verify routing, not entitlement or live provider service.

## Test and interpretation

Run `python -m unittest -v test_budget_04313 test_docx_budget_04313 test_document_resume_04313` and `python benchmarks/docx_budget.py` in an isolated profile with dependencies available. The representative benchmark uses synthetic DOCX and localhost scripted responses only; estimates/character-based coverage are transparently labeled, not provider billing. Compare identical inputs and success criteria; an aborted baseline has no meaningful Token saving percentage. Real model semantic quality and paid provider usage require later opt-in field validation.

## Migration and rollback

The Windows installer version advances from 0.4.26 to 0.4.27 without changing the Beta upgrade family. Existing config/chat/profile paths remain. Back up the local Beta profile before downgrading; the older binary does not implement the new document checkpoint format and can misinterpret interrupted task state. End or complete active document work before switching. Do not delete existing user data or roll back to .12 as an ordinary update.


## Output-cap recovery (0.4.3.14 Beta)

Confirmed length stops are different from transport, safety and budget failures. A truncated direct response switches to partitioned analysis, a truncated map splits only the unverified span, and final synthesis retries once with concise output guidance. The scheduler counts bounded adaptations and stops identical requests after persistent output-cap failure. It never treats partial replies as verified coverage. Existing .13 incomplete direct checkpoints can be resumed with a new partition. When all source spans are verified but the final synthesis remains incomplete, local partition summaries are shown as non-final evidence. Explicit hard budgets, permission constraints and provider safety refusals remain enforced. No provider capability or actual billing is inferred from the mock fixtures. Run `python -m unittest -v test_docx_output_04314`; Windows MSI ProductVersion 0.4.28 retains the Beta family.

### Adaptive output policy

The legacy provider default `max_output_tokens=4096` is migrated to `max_output_policy=adaptive`; prior non-default settings are preserved as fixed. New provider settings allow explicit fixed mode, including fixed 4096. When a model advertises `max_output_tokens`, adaptive requests use the declared allowance bounded by the actual known model context and the shared explicit hard budget. The allowance is not billed or predicted use. An unknown-provider fallback starts conservatively and document output-cap recovery adapts the workflow instead of stopping the task at that request limit. No unsupported output field is sent to the subscription text interface. A default batch wall-time threshold does not cancel an in-flight model response; configured transport idle timeouts, cancellation, explicit wall-time budgets and no-progress safeguards remain. No live API request is used by the tests. See `test_adaptive_output_04314.py`.
