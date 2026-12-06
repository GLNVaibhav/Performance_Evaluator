# Phase 1: secure Codex-native reconstruction

Date: 2026-12-03 (Asia/Calcutta). Scope: local, single-user reconstruction;
not public deployment or production readiness. No Phase 2 features added.

## Repository preservation

Before mutations, the original `repo/` worktree was clean at
`0995e6a41fe2b55dc8333e366ab00b37087b5754` on `review-k6-engine`.
Ignored existing environments/caches were retained. Remote refs were checked
with `git ls-remote --heads --tags origin` before branch creation.

Preserved remote identities:

| Reference | SHA |
|---|---|
| dev | bc30be7de544474e26ccbfbdd4fd1a4af4306b01 |
| main | 75c0ee955438589a35c46eb83806b9ae8bbfa280 |
| v1.0.0 tag object | ea88fae4fa8f83282b477e7d310ad76f69f8af90 |
| v1.0.0 peeled commit | bc30be7de544474e26ccbfbdd4fd1a4af4306b01 |
| feature/integration-qa | 1a2e4f3d7b581c9d2ea7cdefe208665059d41dcb |
| archive/freebuff-v1.0.0 (created and pushed) | bc30be7de544474e26ccbfbdd4fd1a4af4306b01 |
| rebuild/codex-native initial base (created and pushed) | 2f300f90d674f3ab2b67fc3a6c42d1f071778d48 |
| rebuild/codex-native verified implementation commit | b9a57ff13fafa2ac5100a630152d2944b1840730 |

The report/evidence commit follows the implementation commit without changing
runtime code. Its exact branch-tip SHA is obtained with
`git rev-parse origin/rebuild/codex-native` and is supplied in the delivery
message (a commit cannot contain its own final hash).

`git fetch origin --tags` used no pruning or forced replacement. All seven
pre-existing local branches were retained. The new branch lives in the
separate sibling `rebuild-codex-native/` worktree. No reset, revert, force
push, or merge into dev/main occurred. Existing hosting was not modified.

Two complete-history bundles were created in the workspace's `work/`
directory; `git bundle verify` returned exit 0 for both:

| Bundle | Refs | SHA-256 |
|---|---:|---|
| reconstruction-local-20261203.bundle | 15 | 8e62390ae2b478e270dddf780a9432733810d1d2dd743389e74f896bde1c38c1 |
| reconstruction-full-20261203.bundle | 20 | ee80927aa23fb7fb638acaaf228167c743f8e05418dea9afd7c5df443450615b |

These back up Git objects/refs, not cloud databases, deployment settings,
secrets, ignored files or uncommitted remote workspace content.

## Original baseline and environment

The original source was inspected before implementation edits. An untouched
`git archive 2f300f9` extraction in `work/reconstruction-original/` was used
for the original Python suite, independently of the repaired worktree.

Verified tools: CPython 3.12.10; Node 24.11.1; npm 11.6.2;
k6 0.57.0 (commit 50afd82c18, Go 1.23.6, windows/amd64).
An initial uv-created Python 3.12.13 environment was blocked by Windows
Application Control. No policy was disabled. A valid Python Software
Foundation-signed official installer and standard `python -m venv` succeeded.

Declared backend pins: FastAPI 0.115.6, uvicorn 0.34.0, Pydantic 2.10.4,
SQLAlchemy 2.0.36, httpx 0.28.1, pytest 8.3.4. The demo dependencies were
resolved together with these pins, selecting pytest-asyncio 1.3.0.
`pip check` returned 0 with no broken requirements. The complete tested
resolution is captured in `requirements-local.lock.txt` as constraints.

Original frontend lock: React/React DOM 19.2.8, TypeScript 6.0.3,
Vite 8.2.2. Final Vite 8.4.1, react-router/react-router-dom 7.18.7,
source-map-js 1.3.0. Dependency updates stay within existing manifest ranges;
no new product dependency or framework was introduced.

Original baseline results (executed):

| Check | Command | Result / exit |
|---|---|---|
| Backend, untouched archive | `python -m pytest -q -ra --junitxml=../../reconstruction-baseline-backend.xml` from archived backend | 471 passed, 11 skipped, 0 failed; 187.29s; exit 0 |
| Demo, untouched archive | `python -m pytest -q -ra --junitxml=../../reconstruction-baseline-demo.xml` from archived demo-api | 23 passed, 0 failed/skipped; exit 0 |
| Frontend dependencies | `npm ci` from original frontend | exit 0 |
| Frontend typecheck | `npx tsc -b --noEmit` | exit 0 |
| Frontend production build | `npm run build` | exit 0 |
| Frontend tests | No test script/component suite exists in the original snapshot | NOT PRESENT; not claimed executed |
| Initial dependency audit | `npm audit --json` | 4 vulnerable packages (3 high, 1 moderate); exit 1 |

Baseline skip reasons: 5 auth-propagation, 2 payload-strategy, 1 rich-experiment,
and 2 status-code execution tests looked for `k6` instead of respecting the
configured binary; 1 nonzero-exit proof hardcoded a developer's Linux path.
All five affected test modules now respect `K6_BINARY`.

## Security and baseline repairs

Only the archived renderer, redirect tests, and two necessary existing
renderer-test adaptations were restored from `bc30be7`. The complete
backend/release was not copied or cherry-picked.

Restored behavior: every HTTP request, including cart/checkout setup, uses
a wrapper with `redirects: 0`; each followed hop is validated; maximum three
redirects; blocked destinations receive zero traffic in controlled tests.

Additional demonstrated repairs:

- Authenticated cross-origin redirects: the archive's wrapper forwarded
  credentials to another origin. A controlled regression failed with 10
  observed requests at the second server. The repaired wrapper refuses the
  hop when auth headers exist and scheme/host/port origin changes.
- IPv4-mapped IPv6 addresses: Python checks now normalize the embedded IPv4
  address before applying network policy. Rendered redirect validation
  conservatively rejects IPv6 destinations other than canonical `::1`,
  which remains subject to the private-target policy. This restriction is
  deliberate; no claim of a complete JavaScript IPv6 parser is made.
- Fixed-load semantics: the original renderer began every experiment at
  zero VUs. Fixed load now starts at target_vus and holds that same target
  for its duration. Boundary experiments still start at zero, then ramp
  and hold one target in one invocation. Regression assertions distinguish
  these two cases.
- Timeout diagnostics: Python TimeoutExpired can contain bytes despite
  text=True. Captured output is decoded before diagnostics are written;
  the timeout stays an execution failure.
- Unusable metrics: aggregate non-finite/negative values, invalid counts,
  out-of-range rates and non-object summaries are rejected. Missing
  endpoint rate/error evidence is omitted, not manufactured or clamped.
- Recorded failure counts are preferred to reconstructing a count from a
  rounded rate. Rate-only legacy summaries retain an explicitly documented
  derived-count compatibility path.
- Dependency audit findings: targeted `npm update react-router-dom
  react-router vite source-map-js` updates the lock within declared ranges.
  Final `npm audit` reports zero known vulnerabilities (exit 0).

Other archived backend changes were reviewed: bridge bearer authentication,
rate limiting, bridge metadata/DTOs, version/manifests and deployment health
checks were not imported as runtime requirements. Public-user authentication,
authorization, execution admission limits and persisted approval remain
future prerequisites; all launched services bound only to 127.0.0.1.

## Measurement contract

| Field | Evidence and interpretation |
|---|---|
| total_requests | k6 http_reqs.count; requests, not iterations |
| p50/p95/p99/average/max | k6 trend p(50)/p(95)/p(99)/avg/max, in milliseconds |
| p75/p90 | k6 values when available; absent remains null |
| rps | k6 http_reqs.rate, requests/second averaged over its measurement interval; not peak throughput |
| error_rate | k6 http_req_failed.value/rate in [0,1] |
| failed_requests | http_req_failed.passes counts true failure samples; legacy rate-only fallback is round(rate * count), Python ties-to-even, explicitly derived |
| duration_s | measured subprocess elapsed wall time, including startup/teardown; not a steady-state latency measurement or requested plan duration |
| per_endpoint | k6 tagged metrics; unavailable/incomplete evidence is omitted |
| threshold verdict | p95 <= configured limit AND error rate <= configured limit; equality passes |
| VUs | TestPlan specifies requested load; sampled raw gauge evidence is separate; API does not claim a measured peak |
| iterations | Not inferred from requests; checkout can issue multiple HTTP calls per iteration |

The frontend now labels planned load, average throughput and execution elapsed
explicitly. No TypeScript metrics calculator or alternate engine was added.
Nonzero exit, missing/malformed results and timeout never become a performance
FAIL: they produce execution failure with no TestResult. A successful process
with a usable result may legitimately produce COMPLETED + FAIL.

## Actual local execution evidence

The first diagnostic run, `9c5fdad668ca4b73830b5aa800c28abb`, had 50 requests
and consistent raw/API/SQLite measurements, but its raw VU gauge revealed
the fixed-load ramp defect. It is NOT the acceptance proof for the repaired
fixed-load workload. Its files remain locally for traceability.

Final accepted run: **0ecf16b30ef947bea9f0189b8a13be69**, fixed_load,
5 VUs, 5 seconds, `GET /products` at `http://127.0.0.1:8080`, mode normal.
Submission was explicitly approved through the verification script's
`--approve` flag. Backend submission, polling and result retrieval used real
HTTP at port 8000. State: **COMPLETED**. Threshold classification: **PASS**.

| Measurement | Observed value |
|---|---:|
| total_requests | 125 |
| failed_requests | 0 |
| error_rate | 0 |
| p50_ms | 1.4936 |
| p95_ms | 8.502139999999983 |
| p99_ms | 32.6272 |
| average_ms | 2.7846856 |
| max_ms | 33.1627 |
| p75_ms / p90_ms | 2.0826 / 2.9322 |
| rps | 24.567487418596613 |
| subprocess elapsed seconds | 5.672000000020489 |
| raw sampled VU min / max | 5 / 5 |

The `/products` endpoint row matches the aggregate in this single-endpoint
run. The raw iterations counter also happens to be 125 here; it is not used
to derive the request count or assumed equal for other workloads.

`verify_local_run.py` compared raw k6 values to retrieved TestResult values
(relative/absolute tolerance 1e-12), checked the threshold rule, then opened
SQLite independently in read-only mode and checked each persisted metric,
classification and run state. All assertions passed, exit 0.
The backend was then stopped and restarted; retrieving the same run still
succeeded. A separate read-only check compared `/products` latency/count/
failure/rate fields to the tagged raw submetrics and its persisted
`per_endpoint_json`; all matched, exit 0.

Actual k6 process argv was observed using Windows process metadata (PID 15476):

```text
<workspace>/work/k6-0.57.0/k6-v0.57.0-windows-amd64/k6.exe run
  --summary-trend-stats min,med,avg,max,p(50),p(75),p(90),p(95),p(99)
  --summary-export <worktree>/backend/artifacts/0ecf16b30ef947bea9f0189b8a13be69/results.json
  <worktree>/backend/artifacts/0ecf16b30ef947bea9f0189b8a13be69/script.js
```

The command above abbreviates only the workspace prefix; the observed
binary, flags, run ID and filenames are exact. k6 exited successfully;
stdout/stderr remain with the isolated run artifacts.

Committed evidence: [submission](evidence/phase1-run/submission.json),
[status](evidence/phase1-run/status.json),
[retrieved result](evidence/phase1-run/result.json),
[original raw results.json](evidence/phase1-run/results.json), and
[executed script](evidence/phase1-run/script.js).
Result artifact paths in the captured API response describe this verification
machine; they are evidence, not startup dependencies.
Raw artifact SHA-256:
`8f7520ae97edea99bb987cedb00e6c153d7d3b5d61f40efaacde88954a4b352d`.

## Verification history

No failures or skips are hidden:

- Initial focused measurement/redirect/exit suite: 42 passed, exit 0.
- Cross-origin credential regression against restored archive code:
  1 failed, 8 deselected, exit 1; observed destination count 10 instead of 0.
- First repaired full backend suite: 505 passed, 0 failed/skipped,
  290.03 seconds, exit 0 (before final fixed-load and IPv6 refinements).
- IPv6/security/renderer follow-up: 46 passed, exit 0.
- Fixed-load edit verification encountered an incorrect uppercase enum
  member in the new expression: 87 failed, 421 passed, exit 1. Corrected
  to the existing `ObjectiveType.boundary_search`; renderer suite then
  passed 12 tests, exit 0. No assertions were removed or weakened.
- Final demo suite: 23 passed, 0 failed/skipped, exit 0.
- Final frontend `npx tsc -b --noEmit` and `npm run build`: both exit 0.
- Final `npm audit`: zero vulnerabilities, exit 0.
- Final approved live smoke: exit 0, evidence above.

Final complete backend suite: **508 passed, 0 failed, 0 errors, 0 skipped**,
291.77 seconds, exit **0**. All final implementation changes were present.
The final JUnit suite explicitly confirms the real-k6 normal, checkout
bottleneck, error-injection and unavailable-target scenarios passed.

Exact final backend command, from `rebuild-codex-native/backend/`:

```powershell
$env:K6_BINARY = (Resolve-Path '../../work/k6-0.57.0/k6-v0.57.0-windows-amd64/k6.exe').Path
$env:PATH = "$(Split-Path $env:K6_BINARY);$((Resolve-Path '../../work/node24/node-v24.11.1-win-x64').Path);$env:PATH"
$env:DEMO_API_URL = 'http://127.0.0.1:8080'
& '../../work/reconstruction-venv/Scripts/python.exe' -m pytest -q -ra --junitxml=../../work/reconstruction-final3-backend.xml
```

The same isolated interpreter executed both demo suites. Output was captured
in `work/reconstruction-baseline-backend.log`, `reconstruction-baseline-demo.log`,
`reconstruction-final-backend.log`, `reconstruction-final2-backend.log`,
`reconstruction-final3-backend.log`, `reconstruction-final-demo.log`,
`reconstruction-focused.log`, `reconstruction-final-security.log`,
`reconstruction-auth-redirect-before.log`, and `reconstruction-smoke-final.log`.
JUnit files for baseline/final suites remain alongside them. These local
diagnostics include intermediate failures; they were not deleted.

Three deprecation warnings remain in the full suite (Starlette/AnyIO and
uvicorn/websockets), plus pytest-asyncio's fixture-loop-scope notice at startup.
They are visible and do not change exit status. No frontend unit-test suite
exists, so no frontend test count is invented.

## Final acceptance gate

| Criterion | Status | Evidence |
|---|---|---|
| Repository preservation | PASS | Verified pre/post-fetch complete bundles; archive pushed; old refs retained |
| Reconstruction branch correctness | PASS | Separate worktree based on exact 2f300f9; verified implementation b9a57ff |
| Backend startup | PASS | Uvicorn loopback:8000; health, runs and result REST calls successful |
| Demo API startup | PASS | Canonical demo loopback:8080; health/OpenAPI and real workload successful |
| Frontend build | PASS | TypeScript and production build exit 0; local Vite:5173 HTTP 200 |
| Real k6 availability | PASS | Official v0.57.0 binary executed |
| Real k6 execution | PASS | Observed subprocess, measured raw artifact and accepted run ID above |
| Raw-to-parsed metric consistency | PASS | Aggregate and endpoint raw/API/SQLite comparisons |
| Redirect security | PASS | Restored and strengthened controlled-server regressions; blocked destinations receive zero requests; scoped limitations below |
| Database persistence | PASS | Independent SQLite reads and result retrieval after backend restart |
| Automated regression tests | PASS | Final backend 508/508, demo 23/23, no skips/failures; frontend component tests absent |
| Reproducible startup | PASS | Isolated resolved dependencies; three local services launched; instructions and verification script supplied |
| Architectural independence | PASS | Direct React-to-FastAPI; only real k6 provider; no Convex/Freebuff/bridge/tunnel runtime imports or requirements |

After verification, all three service sessions started for this review were
stopped; database and artifacts were retained. This gate certifies the tested
local workflow only. Public deployment, live AI credentials, multi-user
authorization and frontend browser interaction coverage remain **UNVERIFIED**.

## Exact changed files and reasons

| File(s) | Reason |
|---|---|
| README.md | Point to verified local startup and remove stale adaptive-search/readiness claims |
| backend/app/services/k6_engine/script_renderer.py | Restore validated redirects; protect auth origin; reject unsupported IPv6 redirects; correct fixed-load starting population |
| backend/app/services/target_url_safety.py | Normalize IPv4-mapped IPv6 before policy checks |
| backend/app/services/k6_engine/k6_runner.py | Preserve timeout byte diagnostics without raising a decoding/type error |
| backend/app/services/k6_engine/metrics_parser.py | Reject unusable numeric evidence; prefer raw failure counts; omit incomplete endpoint evidence |
| backend/tests/k6_engine/test_redirect_security.py | Restore archive regression suite; add cross-origin auth and mapped-IPv6 destination hit-count tests |
| backend/tests/k6_engine/test_reconstruction_measurements.py | Malformed metrics, count provenance, missing endpoint evidence and real timeout regressions |
| backend/tests/k6_engine/test_script_renderer.py | Verify redirect wrapper and distinguish fixed population from boundary ramp |
| backend/tests/k6_engine/test_script_renderer_auth_headers.py | Adapt existing assertion to the restored wrapper |
| backend/tests/test_target_url_safety.py | Mapped-IP policy regressions |
| backend/tests/k6_engine/test_auth_propagation_execution.py | Respect K6_BINARY rather than a machine-specific selector |
| backend/tests/k6_engine/test_engine_exit_semantics.py | Replace hardcoded Linux binary path with K6_BINARY |
| backend/tests/k6_engine/test_payload_strategy_execution.py | Respect K6_BINARY |
| backend/tests/k6_engine/test_rich_experiment_execution.py | Respect K6_BINARY |
| backend/tests/k6_engine/test_status_code_execution.py | Respect K6_BINARY |
| backend/scripts/verify_local_run.py | Reproducible explicitly approved local API/raw-artifact/SQLite verification |
| performance-evaluator-frontend/app/package-lock.json | Targeted compatible dependency security updates |
| performance-evaluator-frontend/app/src/components/results/ResultsPanel.tsx | Accurate planned-load, average-throughput and elapsed-time labels |
| requirements-local.lock.txt | Tested Python dependency resolution constraints |
| docs/LOCAL_STARTUP.md | Minimal loopback-only install/start/verify/shutdown instructions |
| docs/RECONSTRUCTION_PHASE1_REPORT.md | Preservation, decisions, failures, evidence and acceptance record |
| docs/evidence/phase1-run/submission.json | Actual submitted plan and controlled target |
| docs/evidence/phase1-run/status.json | Actual terminal API status |
| docs/evidence/phase1-run/result.json | Actual retrieved and persisted result |
| docs/evidence/phase1-run/results.json | Byte-for-byte raw k6 summary |
| docs/evidence/phase1-run/script.js | Actual generated and executed workload |

## Reproducible startup

See [LOCAL_STARTUP.md](LOCAL_STARTUP.md) for the complete installation,
environment names, three terminal commands, ports, health checks, isolated
test commands, approval-gated local verification script and shutdown steps.
No Docker, cloud service, tunnel or additional database is required.

## Remaining limitations / next phase

- Local engineering baseline only. The original frontend approval interaction
  does not prevent a direct API client from submitting a run.
- No multi-user authentication, tenant isolation, distributed execution,
  durable job queue or restart recovery for in-memory target context.
- DNS validation and actual connections are not atomic; DNS rebinding and
  comprehensive public-target SSRF defenses are not solved here. Cross-host
  hostname redirects and unsupported IPv6 redirect forms fail closed.
- AI provider availability and live natural-language interpretation were not
  verified with paid credentials. Structured compilation and execution work
  without AI; the existing LLM provider remains separately configured.
- Python dependency deprecation warnings remain visible; no warnings/tests
  were suppressed. Frontend behavioral automation was absent in the base.
- Workload traffic selection can be weighted/random even though compilation
  and rendering are deterministic. Exact historical timings/counts are not
  expected to repeat.
- Python packages were constrained for reproducibility, not certified free
  of all security advisories. The npm audit is time-specific, not a security
  guarantee. Keep all services local.

Recommended Phase 2 (not started): browser workflow verification, explicit
execution authorization/approval requirements, and restart/persistence
reliability. Evaluate selective migration of evidence validation, regression
intelligence and adaptive orchestration only after those gates are agreed.
