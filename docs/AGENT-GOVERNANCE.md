# Agent Token & Tool Governance

This is the task-scoped governance layer for LumeGlide's native Python/LangChain Agent. No added package, network service, embedding, or vector DB is required. The native tool API and existing permission checks, effect journal, request deduplication and provider adapters are retained.

## Enable and roll back

The local configuration (existing `settings.json`, top-level `agentGuard`) is normalized on load; old configurations receive the safe defaults below. Existing API keys, sessions, workspaces, preferences and histories are not migrated or modified.

```json
{
  "agentGuard": {
    "enabled": true,
    "observeOnly": true,
    "exactReuse": true,
    "cacheEnabled": true,
    "cacheReadOnlyOnly": true,
    "cacheTTLSeconds": 300,
    "cacheErrors": false,
    "cacheErrorTTLSeconds": 30,
    "cacheWhitelist": [],
    "cacheBlacklist": [],
    "semanticDuplicateEnabled": true,
    "semanticDuplicateThreshold": 0.92,
    "continuousLoopGuard": true,
    "errorLoopGuard": true,
    "maxSameKeyHits": 2,
    "maxConsecutiveSameTool": 3,
    "maxSameErrorRepeats": 2,
    "contextCompaction": true,
    "recentToolPairs": 5,
    "outputCompression": true,
    "toolResultMaxTokens": 800,
    "schemaLoading": true,
    "schemaTopK": 5,
    "evidenceLedger": true,
    "promptCacheFriendlyLayout": true,
    "budgetEnabled": true,
    "maxSteps": 20,
    "maxToolCalls": 30,
    "maxInputTokensPerTask": 60000,
    "maxWallTimeMs": 120000,
    "metricsEnabled": true
  }
}
```

Change settings while no task is running. The desktop preferences bridge also accepts an `agentGuard` delta and validates it. Observe-only records candidate reuse/blocks but allows the existing flow, including the existing LoopGuard. The newly configured hard budgets and existing permissions and budgets remain effective; disable only the new governance with `enabled:false` to fully roll back, leaving previous safeguards intact. Never set cacheReadOnlyOnly false: writes cannot be cached. P2 model routing is intentionally not implemented.

## Runtime integration

- `agent_engine.agent_run` creates one `Governance` per native task. HTTP transport checks actual attempts, including retries, before sending and settles real provider usage when available. A request without provider usage holds a conservative local UTF-8 byte estimate. Preflight is conservative and not a precise tokenizer for arbitrary models.
- `ToolRegistry.execute` enforces the existing stop, permission, remote-transfer and scoped read-snapshot checks before any cache reuse. Only explicitly known read-only operations with a verified freshness boundary are eligible. Unknown/external tools, commands and writes do not enter the cache; mutation/unknown effects invalidate the task cache. Existing idempotency/journal logic is retained. Relative file reads and searches use content digests; directory listing/search use directory revision. An external change that cannot be verified leads to ordinary execution. Explicit refresh bypasses new caching and the existing repeated-read optimization when enabled.
- `agent_context_governance.py` contains deterministic lexical equivalence, extractive compression, result references, complete tool-pair compaction and stable schema selection. In enforcement mode the five selected business schemas stay stable until an omitted tool is explicitly requested, then its schema is loaded next turn; up to two small infrastructure schemas (`governance_load_tool`, `governance_read_evidence`) are separate. The names and argument field names of other available tools appear only in the dynamic catalogue. No tool obtains new permissions. Model dispatch is gated before running a handler, even for registered developer plugins. Inner plugin calls see their original raw result; compression/stubs are only returned at the model boundary.
- Evidence references and raw authorized observations remain in bounded task-local memory. Writes are never used as a result cache. On a read-backed ref, the original access/transfer authorization is checked before a bounded in-memory read. The original result is not re-executed. Unavailable, evicted, or unverified refs fail visibly. Older complete assistant-tool groups are compacted only when their results can be represented by existing evidence. The evidence ledger is inserted in the dynamic message area immediately before the current human message. The stable system prefix is not rewritten.
- Native Studio discussion calls and specialist tool loops use the same governance budget/metrics, in addition to their existing exact-approval tool scope, shared parallel output budget and no-replay rules. Their specialized read-once/write-once protocol intentionally retains the complete approved input. Multi-agent task context remains isolated; no cross-recipient cache. The external Codex/harness provider owns its internal tools and token accounting, so the host cannot intercept those private internals. Deterministic app-owned operations are not model tool calls.
- All optimization actions are toggleable. Semantic matching is conservative: match term multiset, retain numeric/path/URL/operator/negation constraints, and require 0.92 similarity. Literal local file search only treats equivalent casefolded query as equal. Continuous repetition is cut only with no new scope or evidence; unrelated new files/versions are not blocked.

## Metrics and logs

Native task records carry `agent_guard` alongside existing TaskMetrics. The new record includes task id, model and tool counts, actual executions, observed provider usage, estimated system/schema/history/tool-result/context sections, cache hits/misses, would-reuse/block counts, exact/semantic blocks, loop/error-loop events, compression, schema loads, prefix hash changes, success and stop reason. Governance event logs record reason and abbreviated argument digest; tool records contain tool name, argsHash, length, step, status, ref, and generic error code. No raw prompt, credential, argument or result content is persisted by governance. Existing user-visible tool output and task evidence are unchanged.

Exact values for new budget termination: `budget_steps`, `budget_tool_calls`, `budget_tokens`, `budget_wall_time`. A stopped loop is `loop` or `error_loop`; successfully completed tasks are `success`. Provider/permission failures unrelated to these categories have false success and no invented governance reason. Section token counts are estimates, and provider-cache behavior is reported by existing real usage fields only when supplied. An observed stable-prefix hash is not a claim that a provider granted cache hits.

## Reproduce acceptance

From the project root with the existing dependencies:

```powershell
python -m unittest test_agent_governance test_agent_context_governance
python benchmarks/agent_governance_ab.py --out docs/agent-governance-benchmark.json
```

The result JSON is produced by a deterministic loopback OpenAI-compatible fixture, using actual request/response serialization to estimate tokens; **not billed provider tokens**. The isolated A/B holds the old repeat limiter high in both arms so it measures the new component. The second A/B retains the product's old guard; in that fixture the old guard interrupts the repeatedly scripted task earlier, so token totals are not a comparable successful-task baseline. Do not claim the 40% target is proven across real providers or arbitrary tasks. Real provider savings and success-rate regression need a representative, explicitly authorized evaluation.

Limits: output compression prioritizes extractive facts and source references, never invents missing details. If a result cannot be safely recovered, preserve it instead of dropping it. Extremely dense results with more critical fields than can fit use a pointer for retrieval. Unknown plugins or external pages with a pre-existing last-tool restriction are not compressed/cache-reused indiscriminately. Observational payload estimates are upper bounds or approximations rather than billing units.
