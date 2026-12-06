# Phase 4 security, correctness and reproducibility

Starting commit a9cf1cee45d42e6a430007776c631ca713f17c94. The worktree was clean and matched the remote. Main, dev, archive, QA and v1.0.0 references were verified before editing. Previous reports and controlled evidence describe earlier phases.

## Initial audit

| Surface | Source | Starting finding | Planned verification |
|---|---|---|---|
| Application access | backend/app/main.py and app/api/routes_*.py | HIGH. Runs, campaigns, targets, comparisons, analyses and intents have no application identity. CORS only constrains participating browsers. | Protected reads and writes reject missing, wrong or expired operator credentials. |
| Individual approval | routes_runs.py, run_service.py, frontend useMission.ts | HIGH. A run POST schedules execution directly. Browser approval supplies no server binding or replay protection. | Bind a persisted approval to the canonical plan and target. Reject mismatches and keep concurrent retries on the same run. |
| Network | routes_targets.py, target_url_safety.py, openapi_loader.py, script_renderer.py | HIGH. User-supplied ordinary targets use a permissive network policy, while campaign origins are constrained. DNS checks and connections are separate operations. | Reject non-enrolled literal loopback origins before I/O, constrain redirects and check controlled listeners. |
| Admission and recovery | execution_admission.py, campaign_service.py, run_service.py, repository.py | HIGH. A process-local execution lock serializes launches. Ordinary work can queue without a bound, and result and terminal state commit separately. | Bound pending work and verify atomic state transitions, stale-work recovery and single-worker operation. |
| Subprocess and files | k6_runner.py, engine.py, comparison_evidence.py | HIGH for public deployment. Ordinary k6 inherits the parent environment and timeout covers the direct process. Disk and artifact sizes lack global enforcement. | Isolate child environment and verify local timeout behavior. Require deployment-specific containment verification. |
| Database and evidence | storage/db.py, storage/models.py, regression.py, intelligence.py | MEDIUM. SQLite retains measurements and snapshots. Result metadata exposes workstation artifact paths. Database-plus-artifact restore has no complete verification. | Verify isolated restoration and restrict artifact reads to the authorized run. |
| Provider and frontend | llm_intent_interpreter.py, ai_analyzer.py, frontend app/src/api/client.ts | MEDIUM. Provider output is data and has no execution capability. No live credentials were authorized. Browser API requests lack application authentication. | Keep provider verification blocked. Check fallback, sanitization and operator login. |
| Supply chain | package-lock.json, requirements-local.lock.txt | MEDIUM. Lockfiles exist. No CI workflow was found at baseline. | Record dependency advisories using actual tool output, and verify reproducible installation and local tests. |

Public deployment remains blocked pending independent process containment and egress verification.

## Implemented controls

- FastAPI requires an expiring, operator-configured bearer token across runs, campaigns, target discovery, intent, comparison and analysis routes. The single operator owns all records. The frontend stores the user-provided token in tab-scoped session storage and removes it on sign-out or a 401. No provider credential was configured.
- Individual approval stores a five-minute HMAC binding over the canonical workload and an opaque credential fingerprint. SQLite atomically attaches each approval to at most one run. Replaying identical submissions returns the original run. Modified, missing and invalid approval identifiers are rejected. A compare-and-set claim protects queued cancellation from a stale worker. Existing campaign approval, candidate uniqueness and termination rules still apply.
- Ordinary API workloads require an enrolled literal loopback origin. An explicit OpenAPI URL must remain on that origin. Discovery disables proxies and redirects and streams under a byte budget. The k6 runner suppresses redirects for approved local jobs and strips inherited k6, proxy and provider settings. Campaigns retain their stricter loopback target and method constraints.
- The SQLite worker lock rejects a second application process for the same database. Admission bounds approved pending runs, active campaigns and the rate of individual approvals. The execution gate serializes ordinary runs and candidates. Approved interrupted work becomes an execution error. The result insert and completion transition share a transaction.
- The isolated runner polls process time and output size, kills and reaps the direct process on Windows, and configures a process group on POSIX. Only Windows behavior was exercised. The authenticated artifact walker accepts fixed filenames, rejects links and caps downloads. Canonical measurement and verdict logic stays authoritative in Python.

[Security model](SECURITY_MODEL.md) · [Threat model](THREAT_MODEL.md) · [Measurement provenance](MEASUREMENT_PROVENANCE.md) · [Local startup](LOCAL_STARTUP.md)

## Fresh real-k6 evidence

The upgraded FastAPI backend and browser completed the following runs at five configured VUs for five seconds. The browser suite checked displayed metrics against the API and raw k6 summaries.

| Demo mode | Run ID | Requests | p95 ms | Error rate | Verdict |
|---|---|---:|---:|---:|---|
| Normal | `9b54a5c6d60a4fe19c31a1401fd706d0` | 125 | 2.50 | 0% | PASS |
| Database latency | `bb19145b041b40a7a7e30a356f518a91` | 70 | 176.77 | 0% | FAIL |
| Checkout bottleneck | `14a26fdfc6b84242bec3ddd282e00ba9` | 50 | 832.72 | 0% | FAIL |
| Error injection | `280e128b582d45b298476bccfc5d0b87` | 125 | 3.05 | 30.4% | FAIL |

All four executions reached COMPLETED. The unavailable-target case created no run. A separate authenticated two-client attempt returned one run ID and scheduled one executor call. The real-k6 smoke repeated the pass/fail workflow, retrieved both results after reopening the backend and produced comparison `3fd94be5945d45739e557648ae1bbb0d` with MULTIPLE_REGRESSIONS and a deterministic evidence-backed analysis.

The upgraded browser gate recorded seven campaigns. Campaign `d2c60ffd39034edbb91fa8d1e67a7b91` converged on an observed 2–3 VU bracket. Campaign `b19841b7ba9f47f1805948b25bd5503c` cancelled before scheduling another probe. Campaign `4f58eb0daa73462f97c80d4ef07429fe` ended with an execution error and no bracket update.

An offline snapshot and isolated restore preserved 24 runs, 23 results, five comparisons, ten analyses, seven campaigns and ten consumed approvals. SQLite integrity passed. A backend opened on the restored paths served the four verified results, every comparison and analysis snapshot, and every campaign. Each restored script and summary matched its recorded hash and original byte stream. [Sanitized evidence](evidence/phase4)

## Supply chain and secret audit

Audits ran on December 4, 2026. The starting Python environment returned findings for Starlette and pytest. An audit of the fresh environment also flagged the bundled pip bootstrap version. FastAPI 0.165.1 supports Starlette 1.6.0, which resolves the reported Starlette findings. pytest 9.0.3 resolves the reported pytest finding. pip 26.3 resolves the bootstrap findings. The audited target environment passed pip check and returned zero known advisories. npm audit returned zero advisories. This result is bounded by the package versions and advisory database consulted. [Starlette advisories](https://github.com/Kludex/starlette/security/advisories)

The Windows k6 v0.57.0 archive matched Grafana's published SHA-256, `18bfe5a9c443088f912b5cfded713fb85e2865477a768adbdab0c3cdcd39790d`. The executable SHA-256 was `1d538ab446cc607214759e9a4507f47e72f6763cd759c1cb22013b26340810f6`.

Pattern scans of tracked content and Git history found no matching common credential signatures. The scan does not prove absence of all secrets. Previously shared credentials outside Git remain subject to separate rotation. No credentials were reused or rotated in this phase.

## Verification commands

These checks used Windows, CPython 3.12.10, Node 24.11.1, npm 11.6.2 and k6 0.57.0. The isolated upgraded Python environment used FastAPI 0.165.1, Starlette 1.6.0, pytest 9.0.3 and pip 26.3.

| Check | Command | Result |
|---|---|---|
| Upgraded backend | `python -m pytest -q -ra --junitxml=../../work/phase4-upgraded-backend.xml` in backend with K6_BINARY and loopback DEMO_API_URL | 613 passed, exit 0, no failures or skips |
| Final focused security cases | `python -m pytest -q -ra tests/test_enrolled_openapi.py tests/test_operator_access.py tests/test_isolated_process.py tests/test_local_snapshot.py` in backend | 20 passed, exit 0, no failures or skips |
| Upgraded demo | `python -m pytest -q -ra` in demo-api | 23 passed, exit 0, no failures or skips |
| Upgraded actual-service and mocked browser | `node node_modules/@playwright/test/cli.js test` in the frontend with isolated services and an ephemeral operator token | 30 passed, exit 0, no failures or skips. 18 actual-service cases and 12 isolated UI mocks |
| TypeScript and production build | `npx.cmd tsc -b --noEmit` and `npm.cmd run build` | Both exit 0 |
| Python dependencies | `python -m pip check` and `python -m pip_audit --path ../work/phase4-venv/Lib/site-packages --format json` | Both exit 0, no known advisories after remediation |
| Frontend dependencies | `npm.cmd audit --json` | Exit 0, zero advisories |
| CI | Pinned Windows job parses as YAML and uses the verified archive checksum | PASS: GitHub Actions run `47325923194` (workflow `Local regression gate`) tested commit `d83784e6c53c253c97a2cf1faa0a43430b2fb7eb`; conclusion `success`; Windows job and all listed steps completed successfully; no failed or skipped steps |

Focused tests overlap the backend suite except the two streaming cases and one snapshot case added after full-suite collection. The final focused run exercised the streaming change that checks each received chunk immediately. The first pre-upgrade full suite exposed two older route tests still submitting directly to POST /runs. Both were converted to request approval while preserving the original assertions. The follow-up pre-upgrade full suite passed 612 tests. An isolated frontend test also caught an approval-response routing mismatch, which was fixed before the successful browser suite.

## Remaining limits and Phase 5A prerequisites

The local design trusts the workstation account and enrolled local services. The Windows runner has no Job Object or parent-death guarantee. Linux process-group behavior and public egress enforcement remain unverified. A production-like package needs isolated process trees, CPU, memory and disk quotas, verified network enforcement, and shutdown/restart tests. A single operator can access all local records. There is no tenant separation. Running individual workloads are bounded by timeout, and queued individual work can be cancelled. Campaign cancellation stops future candidates and preserves an already-admitted result. Provide public ingress authorization and operational containment verification before any exposure.

The production-like packaging decision applies to isolated local verification only. Live AI and natural-language interpretation remain BLOCKED. Public deployment remains BLOCKED.

## Acceptance matrix

| Criterion | Result |
|---|---|
| Phase 2 functionality preserved | PASS |
| Phase 3A functionality preserved | PASS |
| Phase 3B functionality preserved | PASS |
| Phase 3C functionality preserved | PASS |
| Complete architecture audit | PASS |
| Threat model documented | PASS |
| Authentication enforcement | PASS |
| API authorization enforcement | PASS for the single-operator model |
| Individual-run server-side approval | PASS |
| Campaign approval preserved | PASS |
| Approval bound to exact configuration | PASS |
| Cross-client idempotency | PASS for replay of the same approval and workload |
| Target authorization | PASS for enrolled literal loopback services |
| Local network safety controls | PASS for the documented loopback configuration |
| Execution admission enforcement | PASS |
| Resource-budget enforcement | PASS for the application-level local bounds |
| Subprocess timeout and cleanup | PASS for the tested direct process on Windows |
| Artifact access safety | PASS for the local operator boundary |
| Measurement provenance | PASS |
| Original measurement immutability | PASS |
| Regression correctness | PASS |
| Evidence-analysis correctness | PASS for deterministic and validated fixture paths |
| Adaptive campaign correctness | PASS |
| Persistence and restart recovery | PASS for ordinary and campaign local workflows |
| Backup and restoration | PASS |
| Secret audit | PASS for the scoped current and historical checks |
| Dependency audit | PASS |
| Reproducible startup | PASS on Windows |
| Backend regression suite | PASS |
| Demo regression suite | PASS |
| Browser regression suite | PASS |
| Frontend production build | PASS |
| Fresh approved real-k6 execution | PASS |
| Freebuff and Convex independence | PASS |
| Live AI-provider verification | BLOCKED, permitted |
| Production-grade OS containment | BLOCKED pending deployment-specific verification |
| Public deployment readiness | BLOCKED |

## Final handover verification

On 2026-12-04, the authoritative branch was fetched from GitHub at
`d83784e6c53c253c97a2cf1faa0a43430b2fb7eb`. The local checkout was clean and
matched `origin/rebuild/codex-native`. GitHub Actions run `47325923194` for
that commit completed successfully. Its only job (`windows`) and all setup,
dependency, frontend, demo, pinned-k6, and backend/real-k6 steps passed; no
step was failed or skipped. Remote `main`, `dev`, `archive/freebuff-v1.0.0`,
the existing feature/QA branches, and tag `v1.0.0` were inspected and left
untouched.

Phase 4 is closed for local engineering operation. The separate production-like
packaging gate remains blocked in this environment: Docker and Podman are not
installed, and WSL reports that its Linux support is not usable on this
machine. The repository has no container packaging to run instead. Therefore
Phase 5A has not started, no deployment acceptance evidence is claimed, and
public deployment remains blocked. Resume Phase 5A on a host with a supported
container runtime (or an equivalently isolated runtime) available and verify
the runtime itself before packaging or claiming acceptance.

## Exact changed files

- .gitattributes
- .github/workflows/local-regressions.yml
- .gitignore
- backend/app/api/operator.py
- backend/app/api/routes_campaigns.py
- backend/app/api/routes_runs.py
- backend/app/api/routes_targets.py
- backend/app/main.py
- backend/app/schemas/run.py
- backend/app/services/execution_admission.py
- backend/app/services/k6_engine/engine.py
- backend/app/services/k6_engine/k6_runner.py
- backend/app/services/k6_engine/openapi_loader.py
- backend/app/services/run_approval.py
- backend/app/services/run_service.py
- backend/app/services/target_enrollment.py
- backend/app/services/target_validation.py
- backend/app/storage/models.py
- backend/app/storage/repository.py
- backend/app/storage/worker_lock.py
- backend/requirements.txt
- backend/scripts/local_snapshot.py
- backend/scripts/run_demo.py
- backend/scripts/verify_local_run.py
- backend/tests/approved_runs.py
- backend/tests/conftest.py
- backend/tests/test_ecommerce_target_workload.py
- backend/tests/test_enrolled_openapi.py
- backend/tests/test_golden_path.py
- backend/tests/test_intent_routes.py
- backend/tests/test_isolated_process.py
- backend/tests/test_local_snapshot.py
- backend/tests/test_operator_access.py
- backend/tests/test_run_validation.py
- backend/tests/test_target_auth_execution.py
- backend/tests/test_target_url_safety.py
- backend/tests/test_target_validation.py
- backend/tests/test_workflow_intent_to_result.py
- backend/tests/test_workload_limits.py
- demo-api/requirements.txt
- docs/LOCAL_STARTUP.md
- docs/MEASUREMENT_PROVENANCE.md
- docs/RECONSTRUCTION_PHASE4_REPORT.md
- docs/SECURITY_MODEL.md
- docs/THREAT_MODEL.md
- performance-evaluator-frontend/app/src/App.tsx
- performance-evaluator-frontend/app/src/api/client.ts
- performance-evaluator-frontend/app/src/api/runs.ts
- performance-evaluator-frontend/app/tests/campaign.spec.ts
- performance-evaluator-frontend/app/tests/comparison.spec.ts
- performance-evaluator-frontend/app/tests/operator-fixture.ts
- performance-evaluator-frontend/app/tests/real.spec.ts
- performance-evaluator-frontend/app/tests/ui.spec.ts
- requirements-local.lock.txt

The staged evidence tree contains four individual summaries with scripts and API projections, four raw refinement probes, seven campaign records, the restore summary, and dependency audit snapshots.
