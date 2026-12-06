# Isolated local deployment

This deployment packages the existing React + FastAPI + real-k6 architecture
for one trusted local operator. It is for isolated local/engineering use only.
It does not enable arbitrary internet targets, public ingress, tenants, or live
AI-provider access.

## Architecture and boundaries

```text
Browser on 127.0.0.1:5173
  -> unprivileged Nginx static React build
  -> same-origin /api reverse proxy to FastAPI on private backplane
  -> approved real k6 subprocess
  -> canonical demo API on 127.0.0.1:8080
```

Only the React/Nginx ingress publishes a host port, bound to IPv4 loopback at
`127.0.0.1:5173`. It proxies only `/api/` to FastAPI over the private
backplane. The demo and backend have no host-published ports. FastAPI and demo
share a network namespace, preserving the server's existing literal-loopback
enrollment rule: k6 still addresses the demo as `http://127.0.0.1:8080` and
the target allowlist remains port 8080. The backend/demo namespace joins only
the Compose bridge marked `internal`; an external TCP connection from that
namespace must fail. The static Nginx ingress is also attached to a separate
bridge so Docker can publish its loopback port, and can reach the fixed
backend proxy route on the backplane. Nginx has no user-controlled proxy
destination. The ingress bridge itself has ordinary bridge egress; this
deployment does not claim that the static frontend container is network
confined. This is an isolated Docker setup, not a host firewall or a claim
about deployments that alter its Compose networks.

SQLite, run artifacts, backups, and an alternate restore location use separate
Docker named volumes. Application containers run with read-only root filesystems,
all Linux capabilities dropped, `no-new-privileges`, a non-root UID, bounded
tmpfs scratch space, an init process, and Compose CPU, memory, and PID limits.
The backend has one Uvicorn worker because its SQLite worker lock and local
admission design are single-worker. Ordinary approved k6 runs use a restricted
environment and process-group timeout cleanup in Linux. Container stop also
limits the complete workload cgroup. No Docker socket is mounted.

## Pinned build inputs

| Component | Pin |
|---|---|
| Python | 3.12 slim Bookworm image, pinned manifest digest |
| Node.js | 24.11.1 Bookworm slim image, pinned manifest digest |
| npm | 11.6.2 |
| k6 | 2.4.0 official Linux AMD64/ARM64 archive, SHA-256 verified during build |
| Nginx | 1.30.8 unprivileged Alpine image, pinned manifest digest and targeted OS patches |
| Python runtime packages | Exact direct versions plus `requirements-local.lock.txt` constraints |
| Frontend packages | `package-lock.json` and `npm ci` |

Base image digests were resolved from Docker Hub manifests on 2026-12-04. The
k6 archive hashes are Grafana's published release checksums. Dockerfile stages
verify the selected archive before installing the executable. Builds require
internet access to fetch the pinned base images, PyPI packages, npm packages,
and k6 archive; running services do not need internet egress.

## Requirements

- Docker Engine with Linux containers and Docker Compose v2.20 or later.
- Linux/AMD64 or Linux/ARM64 host (or Docker Desktop configured for Linux
  containers on Windows/macOS).
- The configured service hard ceilings total 2.25 CPU and 2.125 GiB RAM.
  Allow additional headroom for Docker Engine, image builds, and the host
  operating system; actual minimum startup memory and runtime use remain
  **unmeasured** until the runtime workflow produces evidence.
- Free disk space for pinned image layers, build cache, SQLite, raw artifacts,
  and backups. The amount and retention rate are **unmeasured**; persistent
  volumes do not currently have a global quota.

## Install and start

Clone the repository and switch to `rebuild/codex-native`. From its root,
generate the local operator verifier and one-time token:

**PowerShell:**

```powershell
$operatorToken = python deploy/configure_operator.py --output .env
Set-Clipboard -Value $operatorToken
docker version
docker compose version
docker compose config --quiet
docker compose build --pull
docker compose up --detach --wait --wait-timeout 180
```

Paste the clipboard token into the frontend sign-in form at
`http://127.0.0.1:5173`. Clear the clipboard after sign-in. The token is
printed once by the configuration command and is not written to `.env`; only
its SHA-256 verifier and an eight-hour expiry are stored there.

**Linux/macOS shell:**

```sh
operator_token="$(python3 deploy/configure_operator.py --output .env)"
chmod 600 .env
docker version
docker compose version
docker compose config --quiet
docker compose build --pull
docker compose up --detach --wait --wait-timeout 180
```

Paste `operator_token` into the sign-in page at `http://127.0.0.1:5173`, then
unset the shell variable. Never put the plaintext token in a command argument,
source file, browser build variable, or log. On Windows, restrict access to
`.env` using the user's file ACLs. The checked-in `.env.example` contains only
placeholders and conservative local limits. The configuration script refuses
to overwrite an existing `.env`.

The default limits are 10 configured VUs, 15 seconds per workload, and a
30-second k6 execution timeout. Campaigns retain their own lower bounds. Only
the canonical demo at `127.0.0.1:8080` is enrolled. Do not publish ports on
`0.0.0.0` or change the internal network setting.

## Health checks and logs

```powershell
docker compose ps
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
docker compose exec demo python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/health').status)"
docker compose logs --since 10m backend demo frontend
```

```sh
docker compose ps
curl --fail http://127.0.0.1:5173/api/v1/health
docker compose exec demo python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/health').status)"
docker compose logs --since 10m backend demo frontend
```

Health is liveness/readiness of each process. It does not mean a performance
run passed. Logs go to Docker stdout/stderr; k6 artifacts and summaries remain
in the persistent artifact volume. The deterministic analysis mode is
available without provider credentials. Natural-language interpretation and
live-provider verification remain blocked unless separately authorized and
configured.

## Backup and restoration

Back up the SQLite database and artifacts together while the backend is
stopped. The named backup volume survives container recreation.

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
docker compose stop backend
docker compose run --rm --no-deps --entrypoint python backend scripts/local_snapshot.py backup /data/performance-evaluator.sqlite3 /artifacts "/backups/$stamp"
docker compose start backend
```

```sh
stamp="$(date -u +%Y%m%d-%H%M%S)"
docker compose stop backend
docker compose run --rm --no-deps --entrypoint python backend scripts/local_snapshot.py backup /data/performance-evaluator.sqlite3 /artifacts "/backups/$stamp"
docker compose start backend
```

The backup operation runs SQLite integrity checks and copies artifacts without
following links. Before restoring, stop the backend and check the snapshot:

```sh
docker compose stop backend
docker compose run --rm --no-deps --entrypoint python backend -m scripts.verify_snapshot_restore "/backups/$stamp"
```

Restore into a new directory in the persistent `evaluator-restore` volume;
never overwrite the current database or artifact volume in place:

```sh
docker compose run --rm --no-deps --entrypoint python backend scripts/local_snapshot.py restore "/backups/$stamp" "/restore/candidate-$stamp"
```

After reviewing the restore output, edit `.env` to set:

```dotenv
DATABASE_URL=sqlite:////restore/candidate-YYYYMMDD-HHMMSS/app.db
ARTIFACTS_DIR=/restore/candidate-YYYYMMDD-HHMMSS/artifacts
```

Then recreate the backend and verify run, comparison, analysis, campaign, and
artifact history. Keep the original `evaluator-db` and `evaluator-artifacts`
volumes intact until the restored instance has been checked. To roll back,
restore the original `/data` and `/artifacts` values in `.env`, then recreate
the backend. This procedure retains both the previous live state and the
restored copy.

## Shutdown, upgrade, and rollback

```sh
docker compose stop
```

The backend receives a graceful stop and can wait up to 40 seconds for a
bounded execution. Interrupted runs are recorded as execution errors and are
never resumed. `docker compose down` removes containers/network but keeps
named volumes. Do not use `docker compose down --volumes` outside disposable
CI runs; that deletes the local database, artifacts, backups, and restore
copies.

For an upgrade, stop the stack, make a verified snapshot, fetch the intended
branch commit, review its migration notes, then run `docker compose build
--pull` and `docker compose up --detach --wait`. Roll back by checking out the
previous verified commit, rebuilding, and restoring the matching database and
artifact snapshot into a separate restore directory. Do not point an older
image at a database schema introduced by a newer image without first verifying
compatibility.

## Verified runtime boundary

The Compose deployment passed the checked-in runtime workflow on GitHub?s
`ubuntu-24.04` Linux-container runner. The workflow built and started services,
executed real k6 against the canonical fixture, checked network and resource
controls, restarted the backend, and verified backup restoration. This confirms
the isolated local single-operator package only. Actual utilization and disk
growth remain unmeasured, the artifact volume has no global quota, and no image
CVE scan was run. See [Phase 5A report](RECONSTRUCTION_PHASE5A_REPORT.md) and
[operations runbook](OPERATIONS_RUNBOOK.md) for branch-head evidence.

## Phase 6 operational limits

`PERF_ARTIFACT_MAX_BYTES` defaults to 1 GiB, `PERF_ARTIFACT_MIN_FREE_BYTES`
defaults to 64 MiB, and admission reserves 12 MiB per potential run. The
backend rechecks at launch. Configure space separately for database and backup
volumes. Treat the storage budget as application-level admission. Use a
filesystem quota for a strict volume-size guarantee.

The disposable container regression workflow measures resource use and
scans built images locally. Review the resulting evidence before changing
resource allocations. [Benchmarks](RESOURCE_BENCHMARKS.md) · [Image security audit](CONTAINER_SECURITY_AUDIT.md)
