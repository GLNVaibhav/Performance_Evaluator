# Phase 5A — Deployment preparation and runtime verification

Date: 2026-12-04. Branch: `rebuild/codex-native`. Scope: reproducible,
persistent, production-like **isolated local** packaging. Public deployment,
paid infrastructure, and live AI credentials are not authorized.

## Status summary

| Gate | Status | Evidence / limitation |
|---|---|---|
| Deployment preparation | **PASS — built, started and exercised in CI** | Version/digest pinned images, checksum-pinned k6, lock-constrained runtime dependencies, Compose limits, non-root users, read-only root filesystems, persistent volumes, health checks and operations docs were validated by the Docker workflow. |
| Native backend regression suite | **PASS** | 616 passed, 0 failed, 0 skipped, 4 warnings; exit 0 with CPython 3.12.10, pinned Python dependencies, k6 0.57.0, and the controlled loopback demo. See exact command below. |
| Native demo API regression suite | **PASS** | 23 passed, exit 0. |
| Native browser suite | **PASS** | 30 passed, 0 failed, exit 0. Actual-service browser scenarios used FastAPI, demo API, and real k6 0.57.0; mocked UI tests remain labeled as mocks. |
| TypeScript check and production build | **PASS** | `tsc -b --noEmit` and `npm run build` exit 0. Native build used Node 25.6.0/npm 11.8.0; Docker pins the already-tested Node 24.11.1/npm 11.6.2. |
| Dependency consistency and frontend advisory check | **PASS; image CVE scan UNVERIFIED** | Native `pip check` and Linux image `pip check` passed; `npm audit` reported zero vulnerabilities. Container image vulnerability scanning was not run. |
| Configuration syntax and operator-token template | **PASS** | Local YAML/token smoke passed; `docker compose config --quiet` passed in workflow 47358461023. The verifier value was hashed and the plaintext token was not written to the env file or evidence. |
| Docker configuration validation/build/start | **PASS on GitHub Actions; BLOCKED locally** | Run 47358461023 on 78758cf validated Compose, built all images, and started all health-checked containers. Local Docker, Compose and Podman are unavailable; WSL reports unusable Linux support. |
| Windows regression workflow | **PASS on GitHub Actions** | Run 47358461305 passed on the same code revision, 78758cf; frontend, demo API, backend and actual-k6 steps all succeeded. |
| GitHub Actions Docker capability | **PASS — environment suitability** | Existing `windows-2025` image documentation lists Docker/Compose; a separate `ubuntu-24.04` workflow is prepared to execute Linux containers. |
| Isolated runtime acceptance | **PASS** | Workflow run 47358461023 passed on commit 78758cf, including authentication, approval, actual k6 runs, regression and deterministic analysis, active campaign cancellation, admission, network/process controls, restart retrieval, backup and restoration. Sanitized evidence is committed at `docs/evidence/phase5a-container-run-47358461023.json`. Earlier failures were corrected without changing acceptance thresholds. |
| Phase 5A overall | **PASS for implementation revision 78758cf; branch-head confirmation required after this docs/evidence commit** | Windows regression run 47358461305 and container run 47358461023 both passed on the same code revision. Both workflows rerun on the final report/evidence commit before handover. |
| Public deployment | **NOT AUTHORIZED** | Remains blocked. |
| Live AI provider | **BLOCKED** | No provider credentials are configured or authorized. |

## Deployment architecture prepared

- React is built with pinned Node.js/npm and served as static files by an
  unprivileged, digest-pinned Nginx image.
- One FastAPI worker runs as UID 10001 with pinned Python dependencies,
  one checksummed k6 executable, SQLite, and the existing execution engine.
- The demo API runs separately as UID 10002. FastAPI and demo share a network
  namespace so k6 can keep using the existing enrolled target literal
  `127.0.0.1:8080`; target authorization code was not weakened.
- Only the frontend ingress publishes `127.0.0.1:5173`; FastAPI and demo
  ports are unpublished. FastAPI/demo share a private `internal` backplane
  with no general egress. Nginx proxies the fixed `/api/` route over that
  backplane. The ingress bridge is ordinary Docker bridge networking; the
  static Nginx service is not claimed to be egress-confined.
- Database, artifacts, backups, and restore staging use separate persistent
  named volumes. Application root filesystems are read-only; only state
  volumes and bounded tmpfs paths are writable.
- Compose sets service-specific CPU, memory, and PID ceilings, drops all
  capabilities, disables privilege escalation, uses an init process, and
  supplies health checks and graceful stop periods. No Docker socket is
  mounted.
- The frontend build uses the existing local API origin contract and CORS
  allowlist. The `.env.example` contains placeholders and conservative limits;
  `deploy/configure_operator.py` generates a verifier and prints the operator
  token once without writing its plaintext value.

## Static and local verification

The following implementation review has been performed:

| Review | Result |
|---|---|
| No Freebuff, Convex, tunnel, bridge, or second execution engine added | **PASS** |
| Existing literal-loopback target enrollment preserved | **PASS — source review** |
| Private execution backplane and loopback-only frontend ingress | **PASS ? Docker inspection** |
| Pinned Python/Node/npm/Nginx inputs and official k6 SHA-256 checks | **PASS ? all images built in CI** |
| Separate runtime dependency files use exact direct versions and repository transitive constraints | **PASS ? Linux image installs and `pip check` passed** |
| Persistent data and backup paths are mounted separately | **PASS ? runtime restart, backup and restore verified** |
| Non-root/read-only/cap-drop/no-new-privileges/CPU/memory/PID controls | **PASS ? effective values inspected in CI** |
| Health checks, startup and container shutdown | **PASS ? all services became healthy and CI stack stopped cleanly** |
| Authentication, compile, approval, real k6, regression, deterministic analysis, adaptive campaign, active cancellation, duplicate protection, admission, target rejection, process cleanup, network egress, restart recovery, backup and restore | **PASS ? runtime workflow 47358461023** |
| Secret template excludes plaintext credentials | **PASS — source review** |
| Global artifact-volume quota/retention | **UNVERIFIED / not implemented** |
| Actual container memory/CPU consumption, disk and artifact growth, k6 overhead, and supported local concurrency | **UNVERIFIED ? limits were inspected; utilization and growth were not measured** |

The Python lock snapshot originated on Windows/CPython 3.12. The Linux
container build resolved the runtime-only dependencies against that lock plus
`sniffio==1.3.1`; image builds and `pip check` passed. Base image digests and
official k6 checksums were verified. No container image CVE scan was run; the
digest pins are not a vulnerability or malware scan.

## Commands to run on this checkout

The current host has Python 3.12.10, Node 25.6.0, npm 11.8.0 and k6 0.57.0.
The Phase 4 verification used Node 24.11.1/npm 11.6.2. Use the repository's
pinned versions in CI/container; record native results separately.

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q -ra --basetemp ..\.phase5a-pytest-tmp
cd ../demo-api
..\.venv\Scripts\python.exe -m pytest -q -ra --basetemp ..\.phase5a-demo-pytest-tmp
cd ../performance-evaluator-frontend/app
npx.cmd tsc -b --noEmit
npm.cmd run build
npm.cmd audit
```

Results recorded on this checkout:

| Command | Exit | Result |
|---|---:|---|
| `..\.venv\Scripts\python.exe -m pytest -q -ra --basetemp ..\.phase5a-pytest-tmp` from `backend/`, with `K6_BINARY` set to verified k6 0.57.0 and the local demo URL | 0 | 616 passed, no failures/skips, 4 dependency deprecation warnings, 274.06 s |
| `..\.venv\Scripts\python.exe -m pytest -q -ra --basetemp ..\.phase5a-demo-pytest-tmp` from `demo-api/` | 0 | 23 passed, 1.20 s |
| `npx.cmd tsc -b --noEmit` from frontend `app/` | 0 | TypeScript project check passed |
| `npm.cmd run build` from frontend `app/` | 0 | Vite production build passed (Vite 8.4.1) |
| `npm.cmd audit` from frontend `app/` | 0 | 0 vulnerabilities |
| `..\.venv\Scripts\python.exe -m pip check` | 0 | No broken requirements found |
| `npm.cmd test` from frontend `app/`, with local backend, demo, fixture, and Chromium v1255 | 0 | 30 passed in 2.6 minutes |
| Python syntax/Compose YAML structure/operator configuration smoke | 0 | Passed; token was not persisted in the generated config |

Sanitized native experiment evidence is committed under
`docs/evidence/phase5a-native/`. The healthy and degraded folders contain the
raw k6 JSON summary, exact generated k6 script, and a compact verification
record with canonical metric values and SHA-256 provenance. These are native
loopback experiments against the authorized demo, not container-runtime
verification. The healthy run used 5 configured VUs for 5 seconds and measured
125 HTTP requests, 24.997 average requests/second, 3.742 ms p95, and PASS.
The `db_latency` run used the same configured VUs and duration and measured
70 HTTP requests, 13.999 average requests/second, 176.423 ms p95, and FAIL
against a 50 ms threshold. Both recorded zero failed requests. This is a
controlled-fixture observation, not an application capacity claim.
The saved `comparison.json` records comparison `df68df221baf42e894e8d63b7e1fa74e`
as `MULTIPLE_REGRESSIONS` under `native-regression-v1`; it retains the
single-run and condition-attribution limitations in the comparison snapshot.

An initial backend attempt using pytest's default shared Windows temp root
reported 46 permission errors at fixture setup; all traces pointed to the
host's `%LOCALAPPDATA%\Temp\pytest-of-vighnesh` ACL. The rerun used a new,
task-specific repository temp root and completed with 616 passes. The first
browser attempt reported 25 missing-browser launch failures; Playwright
Chromium v1255 was installed and the fresh run then passed all 30. These
environment setup attempts are not counted as passing test runs.

## Automated runtime verification

`.github/workflows/container-regressions.yml` runs on a standard
`ubuntu-24.04` hosted runner and `workflow_dispatch`. It validates Compose,
builds pinned images, starts health-checked services, then runs
`deploy/verify_runtime.py`. The script exercises the local public API and
creates `deploy/runtime-verification.json` only after its checks succeed.
The CI job uploads that sanitized result and removes its disposable CI volumes.
CI workflow run 47358461023 passed on commit
`78758cf51f73b14add0073fa378723794d968837`; its sanitized JSON evidence is in
`docs/evidence/phase5a-container-run-47358461023.json` and the uploaded artifact
has SHA-256 `73ba14c3c3863525850b2e619ea3916a77011715fd359f9fd0dbb5a67e161404`.
The verifier confirms all required checks, including active campaign
cancellation, backend egress denial, Compose resource inspection,
interrupted-run recovery without automatic resume, result retrieval after
backend restart, and SQLite/artifact restoration. Earlier runs found and
fixed the internal-bridge host ingress limitation, an insufficient 3-second
sample, and a Python module-path issue; criteria were not weakened.

The successful healthy k6 run used 2 configured VUs for 10 seconds and
recorded 100 HTTP requests, 9.999 average requests/second, 1.798 ms p95, zero
failed requests, and PASS. The `db_latency` run used the same configured
workload and recorded 56 HTTP requests, 5.600 average requests/second,
153.033 ms p95, zero failed requests, and FAIL against the 100 ms threshold.
The raw summary SHA-256 values are `0a7f08f9262f79e8f4e97044ea61bc50cfeaa24872b9d33646fb316b443b6c28`
and `8155c07c05b40b72f88fc65f33002c01e88addc0c877988e5b8eeb4d8cab0dbe`; the
comparison check accepted only `LATENCY_REGRESSION` or `MULTIPLE_REGRESSIONS`.
These controlled fixture measurements are not application capacity claims.

The runtime inspected limits of 1.5 CPU/1536 MiB/128 PIDs for FastAPI,
0.5 CPU/512 MiB/96 PIDs for the demo, and 0.25 CPU/128 MiB/64 PIDs for
frontend Nginx. Every container was non-root, read-only at root, dropped all
capabilities, and set `no-new-privileges`. Four concurrent admissions
completed and a fifth was rejected with HTTP 429. Backup restore passed
SQLite integrity and verified eight raw-artifact sets among nine stored runs.
Actual utilization, disk growth and artifact growth remain unmeasured.

Manual equivalent:

```sh
operator_token="$(python deploy/configure_operator.py --output .env)"
chmod 600 .env
docker compose config --quiet
docker compose build --pull
docker compose up --detach --wait --wait-timeout 180
export PERF_OPERATOR_TOKEN="$operator_token"
python deploy/verify_runtime.py
unset PERF_OPERATOR_TOKEN operator_token
```

PowerShell equivalent after creating `.env` and retaining the token in
`$operatorToken`:

```powershell
docker compose config --quiet
docker compose build --pull
docker compose up --detach --wait --wait-timeout 180
$env:PERF_OPERATOR_TOKEN = $operatorToken
python deploy/verify_runtime.py
Remove-Item Env:PERF_OPERATOR_TOKEN
```

Expected evidence is a successful job and the uploaded
`phase5a-container-verification` JSON containing actual run IDs, raw-summary
hashes, comparison/analysis/campaign IDs, resource inspection, restart
retrieval, SQLite integrity, and restored k6 artifact checks. The operator
token must not appear in the output. The test target is only the controlled
local demo.

## Remaining verification and limitations

1. Re-run both CI workflows after this report/evidence commit and require a
   passing Windows regression job and a passing container deployment gate on
   the same final commit before marking Phase 5A formally closed.
2. Runtime resource ceilings are verified, but measured CPU/memory utilization,
   startup footprint, disk/artifact growth, k6 overhead and supported local
   concurrency remain unmeasured. The guide identifies these as limits of the
   current evidence and recommends conservative local workloads.
3. No image CVE scan was run. Keep the deployment restricted to the documented
   local engineering boundary until a vulnerability scan has been reviewed.
4. The persistent artifact volume has no global quota or automatic retention;
   operators must monitor disk and preserve evidence before manual retention.

Both required workflows passed on code revision `78758cf`. This report/evidence
commit is documentation-only and triggers both workflows again. Record formal
Phase 5A closure only after the Windows and container jobs pass on that branch
head. Phase 5B final release verification remains pending. Public deployment
remains unauthorized.
