# Phase 3C — Adaptive real-k6 boundary search

Starting commit `3b61615a2351929efa9c89e07e4d70cc80974bbb` on
`rebuild/codex-native`. The delivery message records the final pushed SHA.

## Archive and existing execution

Reviewed the archived `boundarySearchLogic.ts`, its unit tests,
`boundarySearchController.ts`, `boundarySearchDb.ts`, `boundarySearch.ts`, the
archived Boundary Search page and the controlled test harness. Retained bounded
expansion, deterministic integer midpoint, unknown bounds until observed,
per-probe evidence and separate execution errors. The native implementation
adds an immutable server-approved workload, uses explicit local admission and
requires the real k6 artifacts. The archived Convex runtime and alternative
execution modes remain outside the design.

The pre-existing Python `boundary_search` TestPlan represents one ramp and hold
experiment at one VU target. Its meaning and the ordinary fixed-load RunService
path remain available. A campaign is a separate orchestration entity. Its
candidates are ordinary baseline `fixed_load` TestPlans with only the VU count
changed from the frozen plan. The existing real engine renders, runs, parses and
evaluates each candidate. Run history, comparisons and analysis keep their
existing contracts, including rejection of unequal VUs in ordinary regression
comparisons.

## Configuration, approval and API

A campaign fixes one literal loopback origin, baseline fixed load, read-only
GET endpoints, endpoint weights, normal payload configuration, thresholds,
initial/minimum/maximum VUs, probe duration, tolerance, experiment count and a
total execution budget. The canonical demo permits products and categories.
An opt-in contention fixture also permits GET /products on 127.0.0.1:8082.
The backend uses the existing URL safety gate and succeeds on creation only
when the target resolves all approved methods. A candidate checks methods
again just before workload execution. Campaign OpenAPI fetches bypass proxies
and redirects. Campaign k6 disables redirect following and usage reporting,
uses an empty explicit k6 config, and drops inherited k6/auth/proxy overrides.
Its scenario has zero graceful stop and ramp-down.

Campaign limits are tighter than the global ones. The server accepts 1–20 VUs,
2–10 seconds per probe, 1–8 experiment attempts and up to 120 seconds total.
It revalidates global duration, peak configured VUs and process timeout on
approval use. No target credentials or custom OpenAPI overrides are accepted.

| API | Meaning |
|---|---|
| POST /api/v1/campaigns | Validate and freeze configuration. No work is launched |
| POST /api/v1/campaigns/{id}/approve | Explicitly approve the returned SHA-256 digest |
| POST /api/v1/campaigns/{id}/start | Atomically claim one worker if approval still matches |
| GET /api/v1/campaigns/{id} | Retrieve configuration, results, budgets, bracket and candidate sequence |
| GET /api/v1/campaigns | Retrieve up to 100 history entries |
| POST /api/v1/campaigns/{id}/cancel | Persist an idempotent cancellation request |

The digest covers the parsed configuration, search policy, GET methods,
redirect policy and auth policy. There is no edit route. A mismatch prevents
approval or execution. The server rejects direct starts without approval,
duplicate starts, terminal starts and invalid transitions. Approval records
a digest and UTC epoch timestamp, without authenticating caller identity.
The start response is 202. Unknown campaigns are 404, structured conflicts
are 409 and invalid configuration or rejected target is 422.

## Search policy and lifecycle

`local-doubling-midpoint-v1` starts with the approved initial VUs. With only
PASS observations it doubles the highest observed PASS up to the approved
ceiling. With only FAIL observations it halves the lowest observed FAIL,
rounding down and stopping at the approved floor. A consistent bracket uses
integer midpoint rounded half-up. The tolerance is an inclusive maximum
width. Tested candidates are never repeated. Selection depends solely on
persisted measured observations and approved limits.

Only completed runs with valid stored counts, finite metrics, a canonical
verdict and matching real-k6 summary and script hashes move the bracket.
A completed threshold FAIL is measured evidence. An execution error or
unusable artifact is preserved without a verdict. A PASS at or above the
lowest observed FAIL gives INCONCLUSIVE and no consistent bracket.
Absence of contradictions in this sample does not establish global monotonicity.
No confirmation retries or synthetic measurements are used.

Lifecycle proceeds from AWAITING_APPROVAL through APPROVED and RUNNING.
Terminal states are COMPLETED, CANCELLED, INTERRUPTED, EXECUTION_ERROR and
INCONCLUSIVE. Termination reasons distinguish convergence, all-PASS ceiling,
all-FAIL floor, experiment or time budget, cancellation, execution failure
and inconsistency. Attempt records reference ordinary run IDs, with uniqueness
on campaign and VUs and on campaign and sequence. Linking a candidate and its
run commits together. Candidate verdict and error evidence are saved separately
from immutable run results. A worker must still own its token to commit state.

## Time bounds, admission and cancellation

Time begins at start claim. Candidate admission requires at least the approved
probe duration plus six seconds. The engine rechecks cancellation and residual
time after preparation and caps the process timeout to the least of the global
limit, duration plus four seconds and remaining time. OpenAPI checks use
two-second HTTP timeouts and the operating system may delay process creation,
termination or cleanup. The k6 scenario has a finite self-contained duration
and zero closing grace. The bound governs admission and subprocess timeout.
It is not a hard real-time wall-clock guarantee for OS or cleanup latency.

The campaign owns a shared process-local execution lock while it runs.
Ordinary runs serialize on the same lock. Another campaign cannot execute
simultaneously. If a campaign cannot obtain execution admission, it ends with
ADMISSION_BUSY. Deploy the local application with one server process.
Cancellation persists before acknowledgement and prevents additional candidate
reservations. An already admitted probe can finish within its bounds.
Cancellation does not replace a valid completed observation.

At startup RUNNING campaigns become INTERRUPTED and uncompleted linked runs
receive a restart error. The original lease fences local execution until its
deadline, including across a second restart. The application never resumes an
interrupted campaign. The finite k6 scenario bounds traffic if the parent dies.
Abrupt termination lacks an OS-managed job guarantee for individual child
process cleanup. Phase 4 should add process containment and an authenticated,
central admission mechanism if this service expands beyond the local scope.

## Browser and real execution

The browser displays the full frozen configuration before approval. Progress
polls the saved campaign URL and resumes after a refresh. The candidate table
shows configured VUs, measured p95, average throughput and error rate with
execution state and threshold verdict separately. The chart plots only
measured p95 points and the approved limit. The server supplies the bracket.
Rows link to ordinary run details.

The opt-in fixture has one processing slot with 90 ms of real asynchronous
service time. Concurrent requests wait on a semaphore. It receives plain GETs
and has no knowledge of campaign state, VUs or threshold decisions. Its failure
mode stalls the same handler so k6 cannot obtain usable measurements. The
canonical demo is used for ceilings, floors, budgets and cancellation.

Seven controlled campaigns used real k6 v0.57.0. Each candidate was a
canonical run. The active cancellation test let an eight-second probe finish
and verified that the campaign created no second candidate. Concurrent start
requests produced one 202 and one 409. An actual stalled probe terminated
without usable HTTP request evidence, returned EXECUTION_ERROR and did not
create a measured result or update the bracket.

| Scenario | Campaign ID | Candidate sequence (configured VUs) | Highest PASS | Lowest FAIL | Reason |
|---|---|---|---:|---:|---|
| cancellation | `a621101f77b8462d9e69de5bf97cf183` | 1 PASS | 1 | Unavailable | USER_CANCELLED |
| ceiling | `205989d1375c404a9f2e3f76a0f7ae64` | 1 PASS, 2 PASS, 4 PASS | 4 | Unavailable | ALL_PASS_CEILING |
| execution-failure | `d394b7d82f944b45b39a39b6a1f6d3e4` | 1 EXECUTION_ERROR | Unavailable | Unavailable | EXECUTION_FAILURE |
| experiment-budget | `5260e8e4ed854ebf9ce18c8b493cbd41` | 1 PASS | 1 | Unavailable | EXPERIMENT_BUDGET |
| floor | `5a6c3df822d648998e1b74cb9cb64663` | 4 FAIL, 2 FAIL, 1 FAIL | Unavailable | 1 | ALL_FAIL_FLOOR |
| refinement | `f104c6d9bb5b4222a8984af61a02e52a` | 1 PASS, 2 PASS, 4 FAIL, 3 PASS | 3 | 4 | CONVERGED |
| time-budget | `47d5379d82a04e8e8d77804e0570463e` | 1 PASS | 1 | Unavailable | TIME_BUDGET |

| Scenario | Candidate run ID | VUs | Execution | Verdict | p95 ms | Average req/s | Error % |
|---|---|---:|---|---|---:|---:|---:|
| cancellation | `ebd29ffa5239415199187515508c94dc` | 1 | COMPLETED | PASS | 1.87 | 5.00 | 0.00 |
| ceiling | `fa6df634600a4df7bc01c9644220e518` | 1 | COMPLETED | PASS | 1.22 | 5.00 | 0.00 |
| ceiling | `6327fd579e574dfb943dfcc9bb16d9c1` | 2 | COMPLETED | PASS | 2.51 | 10.00 | 0.00 |
| ceiling | `7b3d1d59fd434ddeac83dea12398f64c` | 4 | COMPLETED | PASS | 2.49 | 20.00 | 0.00 |
| execution-failure | `461990e466ed4db49362ea1052dd69c4` | 1 | EXECUTION_ERROR | Unavailable | Unavailable | Unavailable | Unavailable |
| experiment-budget | `3fb8fc42f27d4134915be2016c269ab9` | 1 | COMPLETED | PASS | 1.69 | 5.00 | 0.00 |
| floor | `5846f9e98b834fa1b6602fcfd613e8c1` | 4 | COMPLETED | FAIL | 3.02 | 20.00 | 0.00 |
| floor | `f1785224bfbb41589ac31eba819940c8` | 2 | COMPLETED | FAIL | 2.84 | 10.00 | 0.00 |
| floor | `bd5da632b17442e68817685fa89e5932` | 1 | COMPLETED | FAIL | 2.05 | 5.00 | 0.00 |
| refinement | `4fc5f279bacc4aebb82f58206eaf8cb9` | 1 | COMPLETED | PASS | 102.50 | 3.33 | 0.00 |
| refinement | `8908424a9b1849aca31690f31232c7e0` | 2 | COMPLETED | PASS | 105.92 | 6.66 | 0.00 |
| refinement | `184dd4272f0a469bbd8911aee32bbbac` | 4 | COMPLETED | FAIL | 223.18 | 10.64 | 0.00 |
| refinement | `32a7b8172a6a4207a4cf9d7e6d708d80` | 3 | COMPLETED | PASS | 139.68 | 10.00 | 0.00 |
| time-budget | `1cbb3b3c86204580a12bf609e973b480` | 1 | COMPLETED | PASS | 1.96 | 5.00 | 0.00 |

The refinement scenario exercised actual midpoint selection. The fixture
models a busy shared worker and its sampled outcomes varied across attempts.
The earlier diagnostic run observed a 2–3 VU bracket. The committed rerun
independently observed the bracket shown above. Neither is a capacity claim.

After restarting FastAPI, all seven saved campaign responses matched SQLite,
including approved digests, state, reasons, run IDs, probe values and verdicts.
Each candidate result was checked against the captured canonical result and
its persisted metrics. Measured summary and script bytes match their hashes.
The failure directory retains its unusable artifact when produced and the
failed status. The browser verified creation, validation, explicit approval,
progress, active refresh, history, run links, chart and cancellation. The
restart interruption unit test seeds an unfinished campaign, verifies the
interrupted state and confirms that it cannot resume. The live restart proof
tested retrieval of the actual completed campaign history. Chromium reopened
the restored bracket and followed a linked run to its canonical result.
Schema initialization against a copied Phase 3B database preserved all 17
result rows, six comparison rows and 13 analysis rows.

### Verification commands

Executed using isolated Python 3.12.10, Node 24.11.1 and real k6 v0.57.0.
K6_BINARY and PATH pointed to the installed binaries. The canonical browser
demo used port 8080, the backend suite used DEMO_API_URL=http://127.0.0.1:8081,
and the opt-in contention fixture used port 8082. FastAPI used port 8000,
Vite 5173, a dedicated phase3c.db and artifacts/phase3c. MAX_VUS=50,
MAX_DURATION_S=30 and K6_EXECUTION_TIMEOUT_S=60. No live provider key.

| Directory | Command | Result |
|---|---|---|
| backend | `python -m pytest -q tests/test_campaigns.py` | 37 passed, exit 0, included in the final full suite |
| backend | `python -m pytest -q -ra --junitxml=../../work/phase3c-backend-final.xml` | 596 passed, 0 failures/skips, exit 0 (305.58 s) |
| demo-api | `python -m pytest -q -ra --junitxml=../../work/phase3c-demo.xml` | 23 passed, 0 failures/skips, exit 0 |
| frontend app | `npx.cmd tsc -b --noEmit` and `npm.cmd run build` | exit 0 for both |
| frontend app | `npm.cmd test` | 30 passed, 0 failures/skips, exit 0. 18 actual-service, 12 isolated mocks |
| frontend app | `npx.cmd playwright test tests/campaign.spec.ts` | 7 passed, 0 failures/skips, exit 0, final deadline guard and active cancellation |
| backend | `python ../../work/phase3c-verify-restart.py` with PYTHONUTF8=1 | seven terminal campaigns verified after restart, exit 0 |

The 593-test preliminary backend run and the first complete browser run also exited 0. The final UI run refreshed stale history labels on terminal state changes. The focused campaign browser run reruns the seven tests in the
30-test suite. Results above are not summed. The initial cancellation test
cancelled during preparation and was strengthened to prove bounded active
completion. A last pre-launch deadline check was added and the complete
backend suite and all campaign browser tests were rerun against that guard.
Browser artifact writes to the Phase 2 evidence directory were preserved
outside Git then the original committed files were restored. Demo and fixture
modes returned to their defaults. No mandatory test was skipped.


## Files

- `backend/app/schemas/campaign.py`, `services/campaign_policy.py`,
  `services/campaign_service.py`, `services/execution_admission.py` and
  `api/routes_campaigns.py` define approved campaign coordination.
- `backend/app/storage/models.py`, `repository.py`, `app/main.py` and
  `services/run_service.py` persist campaign state, atomically link candidates
  and enforce single-process admission.
- `backend/app/services/target_validation.py` and k6 engine
  `engine.py`, `openapi_loader.py`, `script_renderer.py` and `k6_runner.py`
  apply the narrow deadline and controlled request settings.
- `backend/scripts/campaign_fixture.py` implements the opt-in contention fixture.
- `backend/tests/test_campaigns.py` and
  `performance-evaluator-frontend/app/tests/campaign.spec.ts` cover unit,
  lifecycle, real browser and execution checks.
- `performance-evaluator-frontend/app/src/pages/CampaignPage.tsx`,
  `src/App.tsx` and `src/components/layout/AppShell.tsx` provide the browser UI.
- This report, local startup notes, Git evidence attributes and
  `docs/evidence/phase3c/` document approved execution and observed results.

## Limits and Phase 4

The application remains loopback-only. Individual-run approval is browser-only.
General server authorization, cross-client idempotency and externally exposed
execution controls remain incomplete. Campaign routes have no LLM dependency.
Live AI and natural-language interpretation remain blocked. Phase 4 should
prioritize authorized target enrollment, request identity, durable admission,
subprocess containment, authenticated approval, stronger artifact provenance
and recovery. The measured bracket describes the tested conditions and does
not establish exact or production capacity.

## Acceptance matrix

| Criterion | Result |
|---|---|
| Phase 2 functionality preserved | PASS |
| Phase 3A functionality preserved | PASS |
| Phase 3B functionality preserved | PASS |
| Archived search logic reviewed | PASS |
| Python campaign orchestrator | PASS |
| Validated campaign configuration | PASS |
| Frozen configuration binding | PASS |
| Server-side campaign approval | PASS |
| Unapproved execution rejection | PASS |
| Deterministic candidate selection | PASS |
| Upward and downward search | PASS |
| Bracket refinement | PASS |
| Non-monotonic evidence handling | PASS |
| Execution-error exclusion | PASS |
| Workload ceiling enforcement | PASS |
| Experiment-budget enforcement | PASS |
| Time-budget enforcement | PASS |
| Duplicate-start prevention | PASS |
| Cancellation safety | PASS |
| Restart interruption handling | PASS |
| Campaign persistence | PASS |
| Candidate run traceability | PASS |
| FastAPI integration | PASS |
| React campaign interface | PASS |
| Browser progress and history | PASS |
| Actual real-k6 campaign execution | PASS |
| All-PASS ceiling handling | PASS |
| All-FAIL floor handling | PASS |
| Budget-exhaustion handling | PASS |
| Original result immutability | PASS |
| No unsupported capacity claims | PASS |
| Backend regression suite | PASS |
| Demo regression suite | PASS |
| Browser regression suite | PASS |
| Frontend production build | PASS |
| Freebuff and Convex independence | PASS |
| Live AI-provider verification | BLOCKED (permitted) |


Both owned demo instances returned to normal mode. The fixture returned to
contention mode. All owned services were stopped after the final gate.
