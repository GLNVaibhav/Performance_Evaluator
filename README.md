# Performance Evaluator

An AI-assisted performance testing application that turns structured workload
intent into a validated plan, executes an approved real k6 test against an
authorized target, evaluates measured results, and preserves the raw
evidence used for comparisons and analysis.

The project addresses a common testing gap: performance measurements often
live in disconnected scripts and dashboards, while regression decisions and
explanations are hard to reproduce. This application keeps planning,
authorization, execution, measurement parsing, threshold verdicts, comparison,
and persisted history in one auditable FastAPI service.

## Current status

The release candidate uses one real k6 execution path. The external HTTPS
gateway enforces administrator-approved destination pins and run leases.
Baseline, stress, short soak and adaptive workflows passed controlled fixture
verification. Public-target acceptance remains pending and the public policy
stays baseline-only.

Implemented and verified capabilities include deterministic plan compilation,
server-enforced exact-configuration approval, real k6 execution, SQLite
history, threshold evaluation, regression comparison, evidence-backed
deterministic analysis, and bounded adaptive campaigns. The container runtime
uses pinned build inputs, non-root services, resource limits, an internal
execution network, persistent volumes, and a loopback-only frontend entry.

Live intent interpretation and evidence-backed analysis passed with the same
free OpenRouter Nemotron model. The standard isolated Compose profile supports
manual planning and labeled deterministic analysis while dedicated AI egress
remains pending. The public portfolio is a static showcase with controlled
evidence. Operator access is separate.

[Release candidate notes](docs/RELEASE_CANDIDATE.md) ·
[Private laptop operations](docs/PRIVATE_LAPTOP_DEPLOYMENT.md) ·
[Security model](docs/SECURITY_MODEL.md) ·
[Local startup](docs/LOCAL_STARTUP.md) ·
[Future ARM64 hosting](docs/ZERO_COST_DEPLOYMENT.md)

## Architecture

```text
React + TypeScript
        │ same-origin API
        ▼
FastAPI ── structured intent ── deterministic compiler ── validated TestPlan
        │                                                   │
        │                                      server approval and admission
        ▼                                                   ▼
SQLite history ◀── canonical parser ◀── real k6 subprocess ── authorized demo
        │
        ├── deterministic regression comparison
        ├── versioned evidence and validated analysis
        └── bounded adaptive campaign history
```

FastAPI is the authority for authentication, target authorization, approval,
admission, execution, result parsing, verdicts, and persistence. The LLM does
not choose authorization, thresholds, candidate VUs, regression classes, or
workload escalation. k6 output is the measurement source; generated charts do
not synthesize measurements.

## Technology

- React, TypeScript, Vite, and Nginx for the UI.
- Python 3.12, FastAPI, Pydantic, SQLAlchemy, and SQLite for the API and state.
- k6 v2.4.0 in the pinned Compose runtime for actual load generation.
- Docker Compose for isolated local packaging, with a dedicated demo target.
- pytest, Playwright, and GitHub Actions for verification.

## Quick start: isolated deployment

Requirements: Docker Engine with Linux containers and Compose v2.20 or newer;
Linux AMD64/ARM64 or Docker Desktop configured for Linux containers. Resource
ceilings total 2.25 CPU and 2.125 GiB RAM, plus Docker and host overhead. Free
disk requirements vary by history. Artifact admission applies storage and
free-space ceilings.

From the repository root, PowerShell:

```powershell
$operatorToken = python deploy/configure_operator.py --output .env
Set-Clipboard -Value $operatorToken
docker compose config --quiet
docker compose build --pull
docker compose up --detach --wait --wait-timeout 180
```

Open `http://127.0.0.1:5173`, sign in using the one-time token printed by the
configuration command, then clear the clipboard or shell variable. The token
is not written to `.env`; only its verifier and expiry are stored. See the
[deployment guide](docs/DEPLOYMENT_GUIDE.md) for Linux instructions, health
checks, configuration, and [operations runbook](docs/OPERATIONS_RUNBOOK.md)
for backup, recovery, and maintenance.

Native development setup is documented in [LOCAL_STARTUP.md](docs/LOCAL_STARTUP.md).

## Verification

On the verified branch head, GitHub Actions reported:

- Backend: 616 passed, 0 failed, 0 skipped; 4 warnings.
- Demo API: 23 passed.
- TypeScript check, production build, and `npm audit`: passed; 0 known npm
  vulnerabilities.
- Actual-k6 Windows integration: passed.
- Container deployment gate: passed, including actual container startup,
  approved k6 execution, regression and analysis, adaptive campaign,
  cancellation, resource admission, process cleanup, restart retrieval, and
  backup restoration.
- Native browser suite: 30 passed in the local verification environment.

Exact run IDs, commit, commands, limitations, and experiment evidence are in
the [release verification report](docs/RECONSTRUCTION_RELEASE_VERIFICATION.md)
and `docs/evidence/`.

## Controlled experimental evidence

The final container verification exercised the canonical local `/products`
fixture with 2 configured VUs for 10 seconds:

| Fixture condition | HTTP requests | Average requests/s | Measured p95 | Threshold outcome |
|---|---:|---:|---:|---|
| Healthy | 100 | 9.9997 | 1.368 ms | PASS |
| `db_latency` | 56 | 5.5995 | 168.813 ms | FAIL at 100 ms |

Both recorded zero failed HTTP requests. These values describe this controlled
fixture and run configuration only. Configured VUs are not measured concurrent
requests; average request throughput is not peak throughput; a threshold
failure is not an execution error; and these runs do not establish application
capacity.

## Security boundaries and limitations

- One trusted local operator; loopback-only host ingress.
- Only the canonical demo target is enrolled. Arbitrary external targets are
  rejected; target authorization was not relaxed for containers.
- Backend and demo share an internal network namespace to retain the enrolled
  `127.0.0.1:8080` destination. The backend/demo network has no external
  egress; frontend ingress is static Nginx with a fixed API proxy route.
- Exact plan approval, replay protection, cross-client idempotency, bounded
  admission, k6 timeouts, and process-group cleanup are server enforced.
- SQLite and artifacts persist across container replacement and are covered
  by backup/restore procedures.
- Actual resource consumption and artifact growth have not been measured;
  persistent storage has no global quota/automatic retention.
- No container image CVE scan was run. Public deployment, multi-tenant use,
  arbitrary targets, and live AI provider access are outside this release.

## Project reports

- [Phase 1–4 reconstruction reports](docs/)
- [Security model](docs/SECURITY_MODEL.md) and [threat model](docs/THREAT_MODEL.md)
- [Measurement provenance](docs/MEASUREMENT_PROVENANCE.md)
- [Portfolio case study](docs/PORTFOLIO_CASE_STUDY.md)
- [Technical report](docs/TECHNICAL_REPORT.md)
- [Reproducible demo](docs/DEMO_SCRIPT.md)
