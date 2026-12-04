# Phase 5A — Deployment preparation and runtime verification

Date: 2026-12-04. Branch: `rebuild/codex-native`. Scope: reproducible,
persistent, production-like **isolated local** packaging. Public deployment,
paid infrastructure, and live AI credentials are not authorized.

## Status summary

| Gate | Status | Evidence / limitation |
|---|---|---|
| Deployment preparation | **PASS — prepared and CI build/start verified** | Version/digest pinned images, checksum-pinned k6, lock-constrained runtime dependencies, Compose limits, non-root users, read-only root filesystems, persistent volumes, health checks and operations docs added. Initial CI Compose validation, image build and startup passed; a host ingress issue was then found before application runtime checks. |
| Native backend regression suite | **PASS** | 616 passed, 0 failed, 0 skipped, 4 warnings; exit 0 with CPython 3.12.10, pinned Python dependencies, k6 0.57.0, and the controlled loopback demo. See exact command below. |
| Native demo API regression suite | **PASS** | 23 passed, exit 0. |
| Native browser suite | **PASS** | 30 passed, 0 failed, exit 0. Actual-service browser scenarios used FastAPI, demo API, and real k6 0.57.0; mocked UI tests remain labeled as mocks. |
| TypeScript check and production build | **PASS** | `tsc -b --noEmit` and `npm run build` exit 0. Native build used Node 25.6.0/npm 11.8.0; Docker pins the already-tested Node 24.11.1/npm 11.6.2. |
| Dependency consistency and frontend advisory check | **PASS** | Python `pip check` reported no broken requirements; `npm audit` reported zero vulnerabilities. A new Linux image audit remains pending. |
| Configuration syntax and operator-token template | **PASS — static/local check** | Compose YAML structure and new Python scripts parsed; token-generation smoke confirmed the verifier is stored without plaintext. Docker Compose schema validation remains blocked locally. |
| Docker configuration validation/build/start | **PASS on GitHub Actions; BLOCKED locally** | Run 47353894570 on 8d38aef validated Compose, built all images, and started all health-checked containers. Local Docker, Compose and Podman are unavailable; WSL reports unusable Linux support. |
| GitHub Actions Docker capability | **PASS — environment suitability** | Existing `windows-2025` image documentation lists Docker/Compose; a separate `ubuntu-24.04` workflow is prepared to execute Linux containers. |
| Isolated runtime acceptance | **FAIL on attempts 47353894570, 47354279159, 47355853223, and 47356723708; remediation pending** | CI found the original host-ingress problem, then confirmed that the first short sample lacked 20 requests per side. The revised 10-second sample passed comparison/analysis and reached the process-tree check, where running a script by path omitted `/app` from Python's module path. The harness now invokes its verification utilities as modules; all runtime checks must pass on a later commit. |
| Phase 5A overall | **INCOMPLETE** | Mandatory runtime checks have not passed. |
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
| Private execution backplane and loopback-only frontend ingress declared | **PASS — source review; revised runtime pending** |
| Pinned Python/Node/npm/Nginx inputs and official k6 SHA-256 checks | **PASS — source review; builds unverified** |
| Separate runtime dependency files use exact direct versions and repository transitive constraints | **PASS — source review; resolver unverified on Linux** |
| Persistent data and backup paths are mounted separately | **PASS — Compose source review; volumes unverified** |
| Non-root/read-only/cap-drop/no-new-privileges/CPU/memory/PID controls declared | **PASS — Compose source review; effective controls unverified** |
| Health checks and bounded graceful shutdown declared | **PASS — source review; lifecycle unverified** |
| Runtime harness covers auth, compile, approval, real k6, regression, deterministic analysis, campaign, cancellation, duplicate protection, admission, target rejection, process-group cleanup, network egress, restart recovery, backup and restore | **PASS — harness source review; execution pending** |
| Secret template excludes plaintext credentials | **PASS — source review** |
| Global artifact-volume quota/retention | **UNVERIFIED / not implemented** |
| Actual container memory, CPU, disk, artifact growth and k6 overhead | **UNVERIFIED — no runtime available locally** |

The Python lock snapshot originated on Windows/CPython 3.12. The Linux
container build resolves the runtime-only dependency set against that lock
plus `sniffio==1.3.1`; a successful Linux image build and `pip check` are still
required. Base image digests and official k6 checksums were resolved from
their registries/release listing during preparation; this is not a malware
scan or a substitute for a future image vulnerability scan.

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
CI verified Docker availability, Compose parsing, all three image builds,
service health, authentication, approval, real-k6 execution, provenance,
regression comparison and deterministic analysis. The first attempts exposed
the internal-bridge host ingress limitation and then a too-short sample. The
10-second sample passed those checks. The latest attempt failed at launching
the process-tree helper because script-path execution omitted the container
application directory from Python's import path. Helpers now run as modules;
runtime acceptance remains pending until a subsequent full run passes.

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

## Remaining acceptance work

1. Execute the container workflow on the final branch commit. Resolve real
   failures without weakening acceptance criteria.
2. Review sanitized runtime evidence, especially restart recovery, actual
   egress denial, effective Compose resource limits, and SQLite/artifact
   restore hashes.
3. Measure observed CPU, memory, disk growth, artifact growth, k6 overhead,
   startup requirements, and supported local concurrency from the runtime
   evidence. Do not infer usage from hard limits.
4. Audit image vulnerabilities and revisit pinned bases if findings exist.
5. Only then update this report's runtime matrix and close Phase 5A.

Until those steps pass, Phase 5A remains incomplete and Phase 5B final release
verification remains pending. Public deployment remains unauthorized.
