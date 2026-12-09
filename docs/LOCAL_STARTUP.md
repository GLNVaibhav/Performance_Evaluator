# Codex-native local startup

This is a single-user, loopback-only engineering environment. Do not expose
the backend or demo through a public listener, tunnel, or port forwarding.
One local operator can sign in to the API and read its records. Individual runs
and boundary-search campaigns require server-side workload approval.

## Software and dependencies

Verified on Windows with CPython 3.12.10, Node 24.11.1, npm 11.6.2 and
k6 0.57.0. The old project did not declare a complete Python support matrix;
3.12 is the tested baseline. Use a trusted, signed Python installation.
Do not disable OS application-control policies to run an interpreter.

From the repository root, using PowerShell:

```powershell
python --version  # verify Python 3.12
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==26.3
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r demo-api/requirements.txt -c requirements-local.lock.txt
.\.venv\Scripts\python.exe -m pip check
node --version
npm.cmd ci --prefix performance-evaluator-frontend/app
```

Install the official k6 0.57.0 binary separately. Verify `k6 version`.
The Python constraints capture the tested Windows dependency resolution;
Linux/macOS were not tested. Keep the frontend package lock and use `npm ci`.

## Terminal 1: canonical demo API

From the repository root:

```powershell
cd demo-api
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

Health: `http://127.0.0.1:8080/health`; OpenAPI: `/openapi.json`.
The demo supports runtime `POST /demo/mode` with `normal`, `db_latency`,
`checkout_bottleneck`, or `error_injection`. This is the only demo target.

## Terminal 2: FastAPI backend

From the repository root:

```powershell
cd backend
$env:K6_BINARY = (Get-Command k6).Source
$env:MAX_VUS = '50'
$env:MAX_DURATION_S = '30'
$env:K6_EXECUTION_TIMEOUT_S = '60'
$env:TARGET_SSRF_POLICY = 'allow_private'  # required by the controlled loopback campaign
$env:PERF_LOCAL_TARGET_PORTS = '8080'
$operatorToken = ..\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:PERF_OPERATOR_TOKEN_SHA256 = $operatorToken | ..\.venv\Scripts\python.exe -c "import hashlib,sys; print(hashlib.sha256(sys.stdin.read().strip().encode()).hexdigest())"
$env:PERF_OPERATOR_TOKEN_EXPIRES_AT = [string][DateTimeOffset]::UtcNow.AddHours(8).ToUnixTimeSeconds()
Set-Clipboard -Value $operatorToken
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

If k6 is not on PATH, set `K6_BINARY` to the installed executable's absolute
path instead. Do not enable multiple workers: target context is process-local.
Health: `http://127.0.0.1:8000/api/v1/health`; API docs: `/docs`.

Defaults are `backend/app.db` for SQLite and `backend/artifacts/<run_id>/`
for files. Optional `DATABASE_URL` and `ARTIFACTS_DIR` must refer to persistent
local storage. Do not point an older checkout at a newer database without a backup.
Health indicates the API is running, not that k6 has passed an execution check.

## Terminal 3: original React frontend

From the repository root:

```powershell
cd performance-evaluator-frontend/app
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000'
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open http://127.0.0.1:5173 and paste the local operator token into the sign-in
form. Clear the clipboard after use. The clipboard is only a local handoff
between the trusted terminal and browser. API requests go directly to FastAPI.
For the CLI verification scripts, set PERF_OPERATOR_TOKEN in the client
terminal only. For the actual-service browser suite, set PERF_BROWSER_TEST_TOKEN
in the test client terminal to the token corresponding to the test backend.
Do not configure these plaintext values in the frontend build, the server
environment, shared files or logs.
No Convex URL, execution bridge, Freebuff service or tunnel is required.
The default backend CORS configuration supports the local Vite frontend.

## Natural-language interpretation and optional analysis

The existing interpreter provider selects the Python LLM interpreter. To use
natural-language input, configure `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`,
and optionally `LLM_TIMEOUT_S` / `LLM_KNOWN_ENDPOINTS` in the backend process.
The server does not automatically load `.env.example`. Never put secrets in
`VITE_*` variables, tracked files, scripts or generated workloads.

Without provider credentials, natural-language interpretation is unavailable.
In Mission Control, open **Manual structured intent (no AI)**, review/edit
the JSON and select **Compile structured intent**. The existing Python
compiler returns the plan; review it, set the local target, and select
**Approve & execute**. Discovery validates the selected target before run
submission. This is not natural-language interpretation or a silent fallback.
Optional AI analysis does not alter measured results.
Analysis uses a separate response timeout (`LLM_ANALYSIS_TIMEOUT_S`, default 45 seconds,
clamped to 0.1–90) and output budget (`LLM_ANALYSIS_MAX_TOKENS`, default 8192,
clamped to 256–16384). Provider failures leave deterministic findings available
and record a fixed diagnostic code without storing provider text.

After submission, the browser navigates to `#/history/<run_id>` and resumes
status polling after refresh. History retrieves the persisted backend result.
If a submission response is lost, check history before retrying: click guards
are per-page and the backend does not provide idempotency keys.

## Explicitly approved local execution check

With all services running, from `backend/`:

```powershell
..\.venv\Scripts\python.exe scripts/verify_local_run.py --approve --database app.db --evidence-dir artifacts/reconstruction-proof
```

This submits exactly 5 VUs for 5 seconds against the local demo's read-only
`GET /products`, polls the real REST API, and compares its result with
`results.json` and an independent read-only SQLite query. Run it separately
from the backend suite because both can change the demo mode.

## Verification commands

In a fresh terminal from the repository root (so the server's lower demo
limits and any custom DATABASE_URL are not inherited):

```powershell
$env:K6_BINARY = (Get-Command k6).Source
$env:DEMO_API_URL = 'http://127.0.0.1:8080'
cd backend
..\.venv\Scripts\python.exe -m pytest -q -ra
cd ../demo-api
..\.venv\Scripts\python.exe -m pytest -q -ra
cd ../performance-evaluator-frontend/app
npx.cmd tsc -b --noEmit
npm.cmd run build
npm.cmd audit
```

Backend tests create their own database/artifact directory when DATABASE_URL
and ARTIFACTS_DIR are unset. They exercise controlled local HTTP servers and
the canonical demo. Do not substitute a public URL for DEMO_API_URL.
No frontend component/unit test suite was present in the restoration snapshot.
Phase 2 adds Playwright browser integration and isolated UI coverage:

```powershell
cd performance-evaluator-frontend/app
npx.cmd playwright install chromium
npm.cmd test
# Only actual-service scenarios:
npm.cmd run test:browser
```

Start all three services first on the documented ports. Tests use only the
hardcoded loopback demo target. Run with MAX_VUS=50, MAX_DURATION_S=30 and
without LLM credentials for the explicit missing-provider test. The suite
changes the demo modes and restores normal after each test. Do not run the
backend suite concurrently with these tests: both control the same demo.
Use a dedicated local SQLite file (`DATABASE_URL=sqlite:///phase2.db`) and
artifact directory (`ARTIFACTS_DIR=artifacts/phase2`) to isolate test history.
The actual-service tests write fresh screenshots/raw summaries to
`docs/evidence/phase2`; review resulting evidence changes before committing.
`tests/ui.spec.ts` mocks API responses and is not real-execution evidence.

## Local boundary search and test fixture

Open **Boundary Search** with the normal three services running. The server
accepts fixed-load, unauthenticated GET workloads against the canonical local
demo. Review and approve the frozen configuration before selecting **Start
approved campaign**. Keep one backend worker. A campaign reserves the local
execution slot. Cancellation stops admission of subsequent probes, and an
active bounded probe can finish.

The complete browser suite also exercises a controlled contention fixture.
Start it on loopback from `backend/`, using the same isolated Python as the
backend:

```powershell
..\.venv\Scripts\python.exe -m uvicorn scripts.campaign_fixture:app --host 127.0.0.1 --port 8082
```

Set `ENABLE_LOCAL_CAMPAIGN_FIXTURE=1` in the backend terminal before startup
only when using this fixture. The fixture is separate from the canonical demo.
Its control endpoint is for local tests. Leave it disabled in ordinary use.
Keep `npm.cmd test` pointed at the documented loopback services.
Browser tests write campaign evidence to the local runner output directory or
the path specified by `PHASE3C_EVIDENCE`. Restarted campaigns are interrupted
and never resume execution automatically.

## Shutdown and persistence

Press Ctrl+C in each service terminal (frontend, backend, demo). Wait for an
active run to finish first. SQLite and run artifacts remain on disk. Back up
both together before migration. The demo's in-memory cart/mode state resets
on restart. No public deployment is configured or retired by this procedure.
