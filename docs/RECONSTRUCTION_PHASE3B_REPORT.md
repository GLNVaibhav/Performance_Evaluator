# Phase 3B — Evidence-backed performance intelligence

Starting commit `2a724760d4cb9fb38bf2efa5f12d52cb01a7a7c7` on
`rebuild/codex-native`. Local engineering baseline. The delivery message
provides the final commit SHA.

## Audit and implementation

Reviewed the archive at `bc30be7de544474e26ccbfbdd4fd1a4af4306b01`,
including the evidence and claim validators, provider and fallback action,
validation tests, analysis storage schema and UI. The archive demonstrated
stable evidence references, deterministic fallback, measured versus inferred
observations and append-only analysis. Its prose keyword and numeric matching
could not prove attribution or factual meaning. This implementation preserves
the useful evidence flow and replaces unrestricted prose with typed claims.
Archived boundary campaigns, simulation, Convex, bridge and provider-specific
storage are outside the current architecture.

The previous FastAPI analyzer accepted a loosely grounded narrative with a
nullable evidence reference. Its provider input included a URL and whole plan.
The existing route and provider wiring now use a bounded registry projection.
The legacy response envelope is still available as a projection of accepted
observations. The browser uses the structured intelligence snapshot.
Existing legacy provider tests migrated to the typed contract. The former API
fixture returned a false threshold-breach narrative for a PASS run. That case
now verifies rejection and a fallback that preserves PASS.

## Evidence, claims and privacy

`performance-evidence-v1` builds stable SHA-256 references from evidence version,
subject, source, canonical field path, unit, kind, endpoint and value. Registry
entries describe measured values, configured parameters, derived verdicts and
provenance. Context is an existing run ID or persisted comparison ID.
Comparison measurements retain their baseline/candidate run attribution. Deltas
reference the comparison and carry direction. Zero-baseline relative changes
and absent values are omitted. Source evidence comes from canonical results
and persisted comparison snapshots. Run references include the raw summary
filename and verified-format manifest hashes when present. They are references
to existing artifacts, and the analysis layer does not recalculate k6 metrics.

Provider projection limits output to 256 evidence entries. It excludes paths,
artifact hashes and provenance records, credentials, URLs, payloads, OpenAPI
text, arbitrary operator labels and untrusted endpoint names. Provider
endpoint aliases are opaque. The saved local evidence uses familiar canonical
demo labels and ordinal labels for other endpoints. Provider output cannot
choose operations to execute or request lookup tools.

`typed-evidence-v1` validates each strict observed claim against the same
provider projection. Reference, metric, value, unit, source, kind, endpoint,
direction and category must match. The numeric rule requires exact stored
numeric equality. Display rounding happens after validation. Each response
contains at most 24 claims. Unknown fields or one invalid claim reject the
entire provider proposal. Observations are formatted by the server, from
validated evidence. Inferences, unknowns and recommendations are server-owned
rules. The latency/throughput inference is explicitly uncertain. No model
prose is stored or shown. This validation constrains structured claims. It
does not prove unrestricted natural-language correctness.

Examples from the policy tests:

- Correct 30.4 percentage-point change with the matching comparison evidence
  is accepted.
- A 30.4% relative change on a zero baseline is rejected because that evidence
  does not exist. Substituting percent for percentage points also fails.
- An invented 300 ms value, wrong endpoint, wrong run or direction fails.
- A no-regression claim against an error-rate regression is rejected.
- Free-text assertions about locking, exact capacity or significance are
  outside the accepted schema. Unsupported execution recommendations are
  likewise outside the schema.

## API, execution separation and persistence

`POST /api/v1/runs/{id}/analyze` accepts optional `{"mode":"deterministic"}`
or `{"mode":"provider"}`. Bodyless callers retain provider preference.
The response includes the structured snapshot in `intelligence`. Missing
runs return 404. Runs without completed measured results are rejected.
`POST /api/v1/comparisons/{id}/analyze` accepts the same modes and returns
a structured snapshot. Incompatible or insufficient comparisons explain
available evidence and suppress regression deltas.
`GET /api/v1/analyses/{id}` retrieves a saved snapshot. Invalid mode returns
422. Unknown analysis returns 404.

The separate SQLite analysis table appends each generated snapshot with a
UUID, UTC timestamp, context, evidence and policy version, accepted findings,
fallback status and safe diagnostic codes. Original run and comparison rows
are read only. Analysis generation has no execution path.

The existing OpenAI-compatible transport is the only analysis provider.
It explicitly handles missing credentials, applies HTTP timeouts and a
stream deadline, caps response bytes at 64 KiB, disables redirects, requests
identity response encoding and sanitizes failures. Offline mock tests exercise
success, code fences, schema failures, malformed JSON, timeout, oversized
responses and sanitized errors. Live AI and live natural-language
interpretation remain BLOCKED. No credentials were configured.

Deterministic mode works directly. Provider requests with unavailability or
rejected claims visibly fall back to deterministic mode. Measured facts,
qualified inferences, unknowns and recommendations render in separate
sections. Each finding has an expandable evidence disclosure. Both run and
comparison views can reopen a saved analysis by ID and check its context.

## Fresh actual-service verification

Six fresh k6 v0.57.0 runs used five VUs for five seconds. Products and checkout
pairs use their own matching workload. Four individual and four comparison
analyses were generated in Chromium. The browser also verified the missing-key
fallback, incompatible comparison and unknown analysis ID. The final pass
exercised actual FastAPI, SQLite, k6 and the canonical loopback demo.

| Scenario | Baseline run | Candidate run | Comparison ID | p95 Δ | Error-rate Δ | Classification |
|---|---|---|---|---:|---:|---|
| normal | `f668a8cd03694eab8dc7270b47df523c` | `193ff15b239e4ae596d7b2cf19b9b57d` | `55d463ea1c314547a24678dc9df689b5` | +0.69 ms | +0.0 pp | NO_MATERIAL_REGRESSION |
| db_latency | `f668a8cd03694eab8dc7270b47df523c` | `feaa8fea8daa401bb5a28d73484719ef` | `6a4964ae8d044e9db24d959f934be308` | +180.45 ms | +0.0 pp | MULTIPLE_REGRESSIONS |
| checkout_bottleneck | `70776b2bd76e4ad4bd6a99d87e6255da` | `db240612081f4df8abf5c19b5205a27d` | `4a1e93c57ef941cb9730d705a102d495` | +816.14 ms | +0.0 pp | MULTIPLE_REGRESSIONS |
| error_injection | `f668a8cd03694eab8dc7270b47df523c` | `842ad41605ce41d5b557c43b344eecbb` | `34af881512d3404bb627352a082ada3f` | +5.24 ms | +29.6 pp | MULTIPLE_REGRESSIONS |

The error-injection pair exceeded the p95 materiality floor and the error-rate
threshold. The archived Phase 3A verdict differs. Both are results of their
respective measurements. The two final regression suites used separate demo
instances on the same host, so shared-host contention remains a limitation.

Every analysis ID and subject is in `docs/evidence/phase3b/restart-verification.json`.
The artifact folder contains six raw summaries, manifests, rendered workloads
and sanitized run payloads, four comparison snapshots, plus ten analysis
snapshots and screenshots. The committed data shows analysis mode, evidence
version, validation status, observed and qualified findings and limitations.
Incompatible comparison and missing-configuration fallback are also included.
Historical Phase 3A evidence was kept intact.

After FastAPI restarted on the same isolated SQLite database, all six raw/API
results, four comparison snapshots and ten analysis snapshots matched their
saved evidence. The restart verifier independently read the persisted analysis
and comparison records. A follow-up Chromium check loaded one run and one
comparison analysis by their saved IDs, expanded supporting evidence and
verified each summary. The first verifier pointed at the wrong working-relative
directory and was corrected with explicit expected record counts.

### Test commands

From `backend/`, using the existing isolated Python 3.12 environment and
K6_BINARY pointing to the official k6 v0.57.0 executable. Node and k6 were on
PATH. Backend tests used DEMO_API_URL=http://127.0.0.1:8081.

- `python -m pytest -q -ra --junitxml=../../work/phase3b-backend.xml` (557 passed, zero failures and skips, exit 0, 303.52 s).
- `python -m pytest -q tests/test_ai_analyzer.py -k 'invalid_measurements_are_omitted or insufficient_comparison_never' --junitxml=../../work/phase3b-supplemental.xml`
  exited 0 with two additional passes. These test cases were added after the
  full suite collected. Its 31 deselected cases were covered by the full run.
- From `demo-api/`, `python -m pytest -q -ra --junitxml=../../work/phase3b-demo.xml`
  exited 0 with 23 passed, zero failures and zero skips.
- From the frontend app, `npx.cmd tsc -b --noEmit` and `npm.cmd run build`
  exited 0. `npm.cmd test` exited 0 with 23 passes, zero failures and zero skips.
  Eleven tests used actual services. Twelve tested isolated behavior with mocks.
  The actual comparison test reuses the same six measurements across analyses.
  PHASE3A_EVIDENCE pointed to the sibling workspace evidence folder.
- From `backend/`, `python ../../work/phase3b-verify-restart.py` with UTF-8
  enabled passed the read-only restart check. Service startup used documented
  loopback ports, isolated phase3b.db and artifacts, MAX_VUS=50,
  MAX_DURATION_S=30 and K6_EXECUTION_TIMEOUT_S=60. Provider credentials were
  absent. Backend/demo/browser logs are in the local work directory.

The first browser suite passed 22 tests and failed one evidence disclosure
assertion. Requesting fallback reused an open disclosure. The test now checks
the current disclosure state before opening it. Existing performance
assertions were retained. The final suite ran against the corrected checks.
Fresh Phase 2 artifacts from the browser rerun were kept outside Git before
restoring their original committed evidence.


## Files changed

- `backend/app/schemas/intelligence.py` and `backend/app/services/intelligence.py`
  define evidence, typed claims, validation and deterministic rules.
- `backend/app/schemas/test_result.py` updates the comment on separate analysis storage.
- `backend/app/services/ai_analyzer.py` and `ai_analyzer_provider.py`
  update the existing provider boundary.
- `backend/app/api/routes_runs.py`, `routes_comparisons.py`, `routes_analyses.py`,
  `backend/app/main.py` and `backend/app/storage/models.py` implement generation,
  snapshot persistence and retrieval.
- `backend/tests/test_ai_analyzer.py` and `test_final_session_api.py` verify
  provider behavior, policy, API and immutable sources.
- `performance-evaluator-frontend/app/src/components/results/IntelligencePanel.tsx`,
  `ResultsPanel.tsx` and `src/pages/ComparisonPage.tsx` render the shared view.
- `performance-evaluator-frontend/app/tests/comparison.spec.ts` extends the
  real-service scenarios to cover analysis and evidence rendering.
- This report and `docs/evidence/phase3b/` contain sanitized verification
  evidence. Git attributes preserve raw execution evidence bytes.

## Remaining limits and Phase 3C

The provider selects supported observations from the registry. It has no
freeform inference or execution interface. Current telemetry cannot prove
infrastructure causes, statistical significance or production capacity.
Execution approval remains frontend-only. Server authorization, admission
and cross-client idempotency remain Phase 4 requirements. Keep execution
on loopback. Phase 3C should record each actual experiment separately,
enforce approved campaign limits and expose structured campaign evidence
with unknown boundaries where observations are missing.

## Acceptance matrix

| Criterion | Status |
|---|---|
| Phase 2 functionality preserved | PASS |
| Phase 3A functionality preserved | PASS |
| Archived AI implementation reviewed | PASS |
| Canonical evidence registry | PASS |
| Stable evidence identifiers | PASS |
| Individual run analysis | PASS |
| Regression comparison analysis | PASS |
| Structured analysis contract | PASS |
| Numeric claim validation | PASS |
| Unit validation | PASS |
| Endpoint attribution validation | PASS |
| Unsupported claim rejection | PASS |
| Threshold contradiction rejection | PASS |
| Regression contradiction rejection | PASS |
| Unsupported root-cause handling | PASS |
| Unsupported capacity claim rejection | PASS |
| Secret exclusion | PASS |
| Provider error sanitization | PASS |
| Deterministic analysis mode | PASS |
| Explicit fallback provenance | PASS |
| Analysis persistence | PASS |
| Backend restart retrieval | PASS |
| Original result immutability | PASS |
| Regression snapshot immutability | PASS |
| React intelligence interface | PASS |
| Browser evidence inspection | PASS |
| Actual real-k6 evidence analysis | PASS |
| Backend regression suite | PASS |
| Demo regression suite | PASS |
| Browser regression suite | PASS |
| Frontend production build | PASS |
| Freebuff and Convex independence | PASS |
| Live AI-provider verification | BLOCKED (permitted) |


Both demo instances were restored to normal mode. The owned browser frontend,
backend and demo processes were stopped after verification.
