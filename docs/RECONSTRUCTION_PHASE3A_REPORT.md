# Phase 3A — Deterministic performance regression intelligence

Started from `a14c1427428672d2aa4c8dd57b62275d712da6ef` on
`rebuild/codex-native`. This report covers the local engineering gate.
The delivery message records the final commit SHA.

## Archive audit

Reviewed archive `bc30be7de544474e26ccbfbdd4fd1a4af4306b01`, including
`src/convex/regression/core.ts`, its tests, the `regressionAnalyses`
schema, the database operations and queries, the Regression page, and the
interfaces between deterministic evidence and AI analysis.

Preserved the directional deltas, separate percentage points, zero-baseline
handling, per-endpoint inspection, versioned materiality and append-only
comparison snapshots. The archived 10% latency/throughput and one
percentage-point error rules inform the Python policy. The new engine
requires actual script, method, binary and summary provenance and reports
missing evidence explicitly. It uses p95 for the aggregate latency decision
instead of allowing any one noisy percentile or maximum to drive the verdict.
It adds a bounded improvement classification. Convex persistence, simulation,
HTTP probe comparisons, load-sensitivity verdicts across unequal workloads,
and AI interpretation were excluded.

## Architecture, API and persistence

The real k6 engine records a supplementary execution manifest after a
successful process, canonical summary parse and threshold evaluation. The
manifest records engine and measurement policy, canonical summary and
rendered-script SHA-256, executable SHA-256, selected operation methods,
target safety policy and whether request configuration can be verified.
The manifest contains no auth values. Failure to write it leaves the measured
execution result intact and makes comparison evidence insufficient.

`POST /api/v1/comparisons` accepts two distinct run IDs and optional operator
condition labels for demo mode, application version and build. It returns 201
with a typed snapshot containing ID, UTC creation time, run references, policy
version, compatibility, structured findings, canonical measurement values and
deltas, endpoint rows, status shares, limitations, classification and summary
hashes. 404 identifies missing runs and 409 identifies runs that did not
complete. Pydantic rejects malformed requests with 422. Missing measurements
or artifacts and incompatible plans produce structured 201 outcomes without
a performance verdict. COMPLETED + FAIL is eligible.

`GET /api/v1/comparisons/{comparison_id}` returns the stored snapshot or
404. The comparison table stores the immutable snapshot beside two run
references. Existing TestPlan and TestResult records stay authoritative.
Stored snapshots remain readable without reconstructing the current policy
or rerunning an experiment. The standalone URL is shareable between local
sessions. No database migration of prior measurements is required.
Initializing the schema against a copy of the Phase 2 database added the
comparison table and preserved all 20 original result rows.

React's Compare Runs page selects completed runs from the most recent 100
history records. It shows aggregate, endpoint and complete HTTP status
distribution tables, a shared-scale p95 chart, compatibility, limitations
and missing evidence. The
page formats backend values and verdicts. It does not classify or recalculate
deltas. A saved comparison can be revisited by refreshing its URL.

## Compatibility and materiality

The backend uses conservative exact comparisons for target identity, objective
and test type, endpoint sequence and traffic weights, planned VUs, fixed
duration or ramp and hold stages, thresholds and payload strategy. Matching
operation methods, rendered script, k6 executable hash, measurement policy
and target safety policy provide evidence of equivalent execution definitions
and request construction. Exact matches can reject alternate spellings of
equivalent configurations. Historical runs without the manifest, authenticated
runs, custom OpenAPI overrides and inherited K6 overrides cannot be proven
compatible by this policy. Both original artifacts must still exist and their
hashes must match when a comparison is created. Future retrieval uses the
snapshot. Labels for experimental conditions never waive these checks.

Policy `native-regression-v1` uses causal-neutral engineering materiality.
The aggregate evidence floor is 20 requests, positive p95 and throughput,
and valid error rates on both runs. Twenty requests is a low screening floor
for the controlled demo, not a guarantee of sample quality. The p95 materiality
requires both 10% and 5 ms, to avoid flagging tiny absolute shifts from very
fast baselines. Average throughput requires both 10% and 1 req/s. The
absolute guard rejects sub-request-per-second changes. Error rate uses one
percentage point, so zero-error baselines remain useful. Equality at a policy
boundary is material. Other aggregate metrics are descriptive. The same
rules mark endpoint rows when each side has at least 20 attributed requests.
Endpoint findings do not cast extra votes in the aggregate result.

Definite incompatibility takes priority over missing compatibility evidence.
Once compatible, missing primary evidence suppresses the verdict. Multiple
regression families take precedence over one regression family and over
improvements. With no regressions, a material gain yields IMPROVEMENT.
Otherwise the result is NO_MATERIAL_REGRESSION. A throughput decline and
latency increase may describe the same closed-loop bottleneck.

Arithmetic uses decimal subtraction, candidate minus baseline, with relative
change divided by a nonzero baseline. Missing, invalid, nonfinite and
out-of-range values remain unavailable. Rate differences include fractional,
relative-percent and percentage-point values. A complete status distribution
must account for the run's total requests. Only then does an absent code
represent zero observed responses of that code. Status shares are descriptive.
The comparisons cannot establish statistical significance or root cause.

## Fresh experiments and test gate

Six fresh k6 v0.57.0 executions produced four compatible comparisons. Every
plan used five VUs for five seconds on the canonical loopback target. The
three products comparisons reuse one measured normal baseline. Checkout has
its own normal baseline with the same checkout and cart setup workload.
All six executions completed. Performance threshold verdicts are retained in
each run's API result. The table reports the separate regression verdict.

| Pair | Baseline run | Candidate run | p95 change (ms) | Throughput change (req/s) | Error change (pp) | Verdict |
|---|---|---|---:|---:|---:|---|
| normal | `c138f7044a68479d9e020e03d02e362d` | `7e641e73e4f442c2b83a4cfbd7161424` | -0.101 | +0.037 | +0.0 | NO_MATERIAL_REGRESSION |
| db_latency | `c138f7044a68479d9e020e03d02e362d` | `609f4331b57348d8849f5ffa906feb25` | +160.638 | -10.762 | +0.0 | MULTIPLE_REGRESSIONS |
| checkout_bottleneck | `64109a0ad29749e291490a4d9ee35e45` | `354dd87b7cb9436eb0b77ac2355b87a6` | +810.100 | -39.131 | +0.0 | MULTIPLE_REGRESSIONS |
| error_injection | `c138f7044a68479d9e020e03d02e362d` | `b48f733ea48848e2a036a790aea7ff2d` | -1.069 | +0.121 | +30.4 | ERROR_RATE_REGRESSION |

The evidence folder contains submitted plans, demo conditions, parsed API
measurements, generated workloads, byte-preserved raw results.json, workload
manifests, exact comparison JSON and browser screenshots. Chromium submitted
the real comparison requests, rendered their classifications and loaded the
saved comparison links. An extra comparison between products and checkout
showed INCOMPATIBLE without deltas. The isolated UI test verified rendering
an insufficient-evidence snapshot. No test fixtures are included as actual
experiment evidence.

After deliberately restarting FastAPI with the same isolated SQLite file,
an independent Python check compared all six raw results, API responses and
stored result fields. All four snapshot GET responses matched their captured
JSON and independently read SQLite rows. A separate Chromium traversal
verified the received verdict, p95 chart and run IDs on all four saved
comparison URLs. An independent artifact check also matched each selected
endpoint's raw k6 tag and recomputed all recorded deltas from the paired values.
The restart check initially read UTF-8 evidence as Windows cp1252 and the
browser selector initially matched both history options and displayed IDs.
Both checks were corrected at the harness level and passed.

### Verification commands and counts

The commands ran in the Phase 1 isolated Python 3.12 environment and Node 24
installation. Services were Uvicorn on loopback 8080 (demo) and 8000 (backend),
and Vite on 5173. The backend used MAX_VUS=50, MAX_DURATION_S=30,
K6_EXECUTION_TIMEOUT_S=60, loopback target policy, a dedicated phase3a.db and
artifacts/phase3a. The real k6 executable was v0.57.0.

| Directory | Command | Result |
|---|---|---|
| backend | `python -m pytest -q tests/test_regression_comparison.py` | 25 passed, exit 0, included in full backend count |
| backend | `python -m pytest -q -ra --junitxml=../../work/phase3a-backend.xml` | 535 passed, 0 failures, 0 skips, exit 0 (268.70 s) |
| demo-api | `python -m pytest -q -ra --junitxml=../../work/phase3a-demo.xml` | 23 passed, 0 failures, 0 skips, exit 0 |
| frontend app | `npx.cmd tsc -b --noEmit` | exit 0 |
| frontend app | `npm.cmd run build` | exit 0 |
| frontend app | `npm.cmd test` | 23 passed, 0 failures, 0 skips, exit 0, including 11 actual-service and 12 isolated mock tests |
| repository root | `$env:PYTHONUTF8='1'; & ../work/reconstruction-venv/Scripts/python.exe ../work/phase3a-verify-restart.py` | exit 0, verified six measurements and four comparisons after restart |

The backend execution suite used DEMO_API_URL=http://127.0.0.1:8080 and
K6_BINARY pointing to the same local official k6 installation, with k6 and
Node prepended to PATH for runtime tests. The browser suite used
PHASE3A_EVIDENCE pointing at an external workspace evidence folder. The
existing suite's refreshed Phase 2 evidence was preserved outside Git and
the originally committed Phase 2 files restored. The first targeted browser
run was stopped after a stale history selector waited for a newly created
run. The final test reloads to fetch current history before each selection.
No existing assertion was weakened. All test output remains in the sibling
workspace work directory. No final tests were skipped.


## Files changed

- `backend/app/api/routes_comparisons.py` and `backend/app/main.py` add the
  comparison API and load existing run and result records.
- `backend/app/schemas/comparison.py` defines comparison and finding contracts.
- `backend/app/services/regression.py` implements compatibility, deltas and policy.
- `backend/app/services/k6_engine/comparison_evidence.py` and
  `backend/app/services/k6_engine/engine.py` capture actual execution provenance.
- `backend/app/storage/models.py` adds the comparison snapshot table.
- `backend/tests/test_regression_comparison.py` covers compatibility, materiality,
  math, unavailable evidence, state handling, persistence and immutable results.
- `performance-evaluator-frontend/app/src/pages/ComparisonPage.tsx`,
  `src/App.tsx` and `src/components/layout/AppShell.tsx` add the compare view and navigation.
- `performance-evaluator-frontend/app/tests/comparison.spec.ts` verifies actual-service
  comparisons and isolated UI evidence handling.
- This report, the curated evidence directory, and the raw-evidence Git
  attributes record reproducible results without committing local databases.

## Limits and Phase 3B handoff

Live AI and natural-language interpretation remain BLOCKED. Approval is
frontend-only. Server authorization, execution admission and cross-client
idempotency remain absent. This is a loopback-only engineering application.
Phase 4 still owns authorization and admission hardening. Phase 3C must
enforce approved campaign workload limits.

Host contention, application deployment identity and configuration external
to the captured process evidence are outside the compatibility contract.
Condition labels are operator-supplied. A result describes the measured pair
and does not prove causality. The selection interface is bounded to the latest
100 runs. Phase 3B should consume the persisted comparison ID and snapshot,
cite exact evidence fields, keep the deterministic classification immutable
and distinguish observations from hypotheses.

## Acceptance matrix

| Criterion | Result |
|---|---|
| Phase 2 functionality preserved | PASS |
| Archived regression logic reviewed | PASS |
| Python comparison engine | PASS |
| Workload compatibility validation | PASS |
| Correct metric calculations | PASS |
| Deterministic classification | PASS |
| Versioned materiality policy | PASS |
| Missing-evidence handling | PASS |
| Zero-baseline handling | PASS |
| Endpoint-level comparison | PASS |
| FastAPI integration | PASS |
| React comparison interface | PASS |
| Original result immutability | PASS |
| Comparison persistence | PASS |
| Restart retrieval | PASS |
| Actual normal-to-normal comparison | PASS |
| Actual database-latency comparison | PASS |
| Actual checkout-bottleneck comparison | PASS |
| Actual error-injection comparison | PASS |
| Backend regression suite | PASS |
| Demo regression suite | PASS |
| Browser regression suite | PASS |
| Frontend production build | PASS |
| Freebuff/Convex independence | PASS |
| Live AI-provider verification | BLOCKED (permitted) |


## Shutdown

The demo returned to normal mode. The owned FastAPI, demo and Vite sessions
were stopped. Local SQLite and execution artifacts were retained outside Git.
