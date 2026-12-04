# Reconstruction release verification

Date: 2026-12-04. Repository:
`https://github.com/GLNVaibhav/Performance_Evaluator`. Branch:
`rebuild/codex-native`.

## Candidate identity and repository audit

At this verification checkpoint, local and remote `rebuild/codex-native`
matched at `f28dc99b8c935a03f86fef22169e02a8323b03ce`. The working tree was
clean after that commit. Existing `v1.0.0` remains present; no protected branch
was changed, no history was rewritten, and no release/tag was created. This
file and the Phase 5B portfolio documents are prepared for the candidate; the
commit containing them must be recorded as the final candidate SHA after its
required checks complete.

Only documented project source, dependency locks, Compose packaging, CI
workflows, scripts, test suites, and sanitized experiment evidence are
included. `.env` is ignored; `.env.example` contains placeholders. Runtime
operator token values are not committed. The Compose runtime does not mount
the Docker socket. No Freebuff/Convex runtime, temporary tunnel, external
execution bridge, arbitrary remote target, or duplicate compiler/engine was
added.

## Phase acceptance matrix

| Phase | Status | Evidence |
|---|---|---|
| Phase 1 native reconstruction | PASS | `docs/RECONSTRUCTION_PHASE1_REPORT.md`; actual k6 artifacts |
| Phase 2 full-stack integration | PASS | `docs/RECONSTRUCTION_PHASE2_REPORT.md`; demo and browser evidence |
| Phase 3A regression intelligence | PASS | `docs/RECONSTRUCTION_PHASE3A_REPORT.md`; versioned comparisons |
| Phase 3B evidence-backed analysis | PASS for deterministic path; live provider BLOCKED | `docs/RECONSTRUCTION_PHASE3B_REPORT.md`; structured evidence and fallback |
| Phase 3C adaptive boundary search | PASS | `docs/RECONSTRUCTION_PHASE3C_REPORT.md`; persisted campaign evidence |
| Phase 4 security and local acceptance | PASS for local engineering boundary | `docs/RECONSTRUCTION_PHASE4_REPORT.md`, security/threat/provenance docs, Phase 5A runtime controls |
| Phase 5A isolated deployment preparation | PASS | Workflow 47360489431, container verification artifact and runtime evidence |
| Phase 5A isolated runtime acceptance | PASS | Workflow 47360489431 passed on `f28dc99`; workflow 47358461023 passed on source revision `78758cf` |
| Phase 5B release candidate documentation | PREPARED; final-head CI pending for this documentation checkpoint | This document and portfolio/demo materials |
| Public deployment | NOT AUTHORIZED | Explicitly outside scope |

## Exact verification evidence

Initial Phase 5A branch-head CI on `f28dc99b8c935a03f86fef22169e02a8323b03ce`:

- Container deployment gate run [47360489431](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47360489431): PASS, job `isolated-local-deployment` (145136359243), 2m28s. All steps passed, including Docker configuration, image build/start, runtime verifier, sanitized artifact upload, and disposable-volume cleanup. Uploaded artifact id `15854800886`, name `phase5a-container-verification`, size 2735 bytes, ZIP SHA-256 `2b6c86e27697711a94680c030cf53d5beb04e50eaa429783332147f27f613fa2`.
- Windows local regression gate run [47360489445](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47360489445): PASS, job `windows` (145136359500), 7m36s. `npm audit` found zero vulnerabilities; `tsc -b` and Vite build passed; demo API had 23 passes; backend had 616 passes, 4 warnings, zero failures/skips. The step also ran actual k6 against the canonical loopback demo.
- Native browser test suite: `npm test` on the local Windows environment, 30 passed. This focused suite is reported separately and is not added to backend/demo totals.

The release documentation candidate at `32a42de83b1bbe3b9c4dd0f83697d03604580635`
also passed both gates: container run [47362695650](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47362695650)
and Windows run [47362695643](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47362695643).
This status update triggers another run pair; the final handover records its exact
conclusion and branch-head SHA.

The downloaded sanitized container verifier is committed at
`docs/evidence/phase5a-container-run-47360489431/runtime-verification.json`.
It contains the actual run IDs, canonical metrics, result classifications,
resource/network inspection, restart recovery, and restore checks. Its
healthy result was 100 requests, average 9.9997438 requests/s, p95
1.36830325 ms, 0 failed, PASS. Its `db_latency` result was 56 requests,
average 5.5995119 requests/s, p95 168.8127115 ms, 0 failed, FAIL at 100 ms.
Configured workload was 2 VUs for 10 seconds. Raw summary SHA-256 values were
`e2bc34f8a3c86d8a42f603de007c3cd7d1935fcf2407cccb76e8d2119a81f67c` and
`275bbc297c80568621a2bb8b758dac9c5a7499107e5c9ec13c3f1c8c687cb112`.
Restoration passed SQLite integrity (`ok`), with 10 run records and 9
verified real-k6 artifact sets. Four admissions completed and a fifth was
rejected with HTTP 429. The active campaign cancellation check passed.

Actual healthy/degraded values vary between runs. These controlled fixture
results are not production measurements, peak throughput, measured user
concurrency, or capacity claims. Regression materiality is not statistical
significance. The degraded run is a threshold failure, not an execution
failure.

## Commands and outcomes

CI executes the checked-in workflow definitions. The key commands are:

```powershell
# Backend: run from backend/ with pinned environment, k6 on PATH, and demo URL configured
python -m pytest -q -ra

# Demo API: run from demo-api/
python -m pytest -q -ra

# Frontend: run from performance-evaluator-frontend/app/
npm ci
npx tsc -b --noEmit
npm audit
npm run build

# Deployment: run from repository root on a Docker host
docker compose config --quiet
docker compose build --pull
docker compose up --detach --wait --wait-timeout 180
python deploy/verify_runtime.py
docker compose stop
```

The native 30-test browser run used `npm test` with local API/demo services
and Playwright Chromium installed. The native complete backend and demo
counts are not added a second time. Container runtime checks are recorded in
the verifier JSON, not counted as pytest cases.

## Security and remaining limitations

Verified: single-operator authentication; exact server approval and replay
protection; duplicate submission protection across clients; enrolled-target
restriction; bounded admission; subprocess timeout/group cleanup; private
backend/demo network and denied external egress; non-root/read-only containers
with dropped capabilities and resource ceilings; raw artifact provenance;
SQLite and artifact persistence; interruption without automatic resume; and
backup/restore.

Unverified: actual CPU/memory consumption, disk/artifact growth, k6 overhead,
maximum sustainable local concurrency, and container image CVE scanning.
Automatic artifact retention and a global volume quota are not implemented.
Live AI-provider verification remains blocked because credentials were not
configured. Public deployment is not authorized.

## Documentation and demonstration

- Startup: `docs/LOCAL_STARTUP.md`, `docs/DEPLOYMENT_GUIDE.md`
- Operations: `docs/OPERATIONS_RUNBOOK.md`
- Security and provenance: `docs/SECURITY_MODEL.md`, `docs/THREAT_MODEL.md`,
  `docs/MEASUREMENT_PROVENANCE.md`
- Portfolio and interview: `docs/PORTFOLIO_CASE_STUDY.md`,
  `docs/RESUME_BULLETS.md`, `docs/INTERVIEW_EXPLANATION.md`
- Reproducible demonstration: `docs/DEMO_SCRIPT.md`
- Phase reports: `docs/RECONSTRUCTION_PHASE1_REPORT.md` through
  `docs/RECONSTRUCTION_PHASE5A_REPORT.md`

## Release recommendation and readiness

Recommend `v2.0.0-rc.1` as a *candidate version only*, because this branch
represents a native architecture reconstruction and isolated deployment
boundary. Existing `v1.0.0` remains untouched. No tag or GitHub release was
created, no protected merge was performed, and no public deployment occurred.

Local engineering readiness: PASS. Isolated production-like local deployment
readiness: PASS for the tested single-operator controlled fixture boundary,
subject to the explicitly unmeasured resource/storage limits and absent image
scan. Public deployment readiness: BLOCKED / NOT AUTHORIZED. Final release
verification must be rerun on the commit that includes this Phase 5B package.
