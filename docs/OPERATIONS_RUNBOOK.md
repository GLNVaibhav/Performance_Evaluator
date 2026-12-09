# Operations runbook

This runbook covers the isolated Compose deployment. It is not authorization
for public access or production customer workloads.

The runtime package passed the checked-in Ubuntu container workflow, including
real k6, restart retrieval, process cleanup, backup, and restoration. Refer to
the [Phase 5A report](RECONSTRUCTION_PHASE5A_REPORT.md) for branch-head run IDs
and sanitized evidence. Storage and utilization limits remain unmeasured.

## Daily checks

- Check `docker compose ps` and all three health states.
- Review backend logs for startup failures, execution errors, interrupted
  workloads, or SQLite lock messages.
- Confirm the operator verifier has not expired. Rotate by stopping the
  frontend session, creating a new `.env` with
  `python deploy/configure_operator.py --output .env.new`, replacing `.env`
  while the backend is stopped, recreating the backend, and signing in with
  the new one-time token. Remove the old file after verifying the new login.
- Check Docker's data-root capacity with `docker system df -v` and host disk
  monitoring. This project does not implement automatic artifact deletion or
  a global volume quota. Preserve experiment artifacts required for analysis
  and comparisons; create and verify backups before any manual retention work.
- Keep the default local VU/duration limits and the internal network enabled.

## Starting and stopping

Start only after `.env` has valid operator verifier and expiry values:

```sh
docker compose up --detach --wait --wait-timeout 180
```

Graceful stop:

```sh
docker compose stop
```

Check whether a run was interrupted after restart:

```sh
docker compose up --detach --wait
docker compose logs --since 10m backend
```

The backend converts queued/running individual work to `EXECUTION_ERROR` and
campaign work to `INTERRUPTED`. It does not replay any workload automatically.
Check the run history before any manually approved retry.

## Logs and diagnosis

```sh
docker compose logs --since 15m --timestamps backend demo frontend
docker compose ps
docker inspect "$(docker compose ps -q backend)" --format '{{.State.Status}} {{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Memory}} {{.HostConfig.NanoCpus}} {{.HostConfig.PidsLimit}}'
```

Do not put operator tokens, target authentication values, provider keys, or
`.env` content in support logs. The application redacts known target secrets
from k6 logs, but operators must still treat Docker logs and artifacts as
private local data.

## Backup schedule and restore drill

Back up while the API worker is stopped. Store backups on operator-only local
storage and copy them to encrypted offline storage using the workstation's
approved tools. No cloud backup service is configured.

PowerShell:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
docker compose stop backend
docker compose run --rm --no-deps --entrypoint python backend scripts/local_snapshot.py backup /data/performance-evaluator.sqlite3 /artifacts "/backups/$stamp"
docker compose start backend
```

Linux/macOS:

```sh
stamp="$(date -u +%Y%m%d-%H%M%S)"
docker compose stop backend
docker compose run --rm --no-deps --entrypoint python backend scripts/local_snapshot.py backup /data/performance-evaluator.sqlite3 /artifacts "/backups/$stamp"
docker compose start backend
```

On a scheduled recovery drill, run
`docker compose run --rm --no-deps --entrypoint python backend -m
scripts.verify_snapshot_restore /backups/<snapshot>`. This performs an
offline restore into scratch space and verifies SQLite integrity and the
recorded hashes of real-k6 scripts and summaries. To activate the snapshot,
restore it to a new `/restore/<name>` directory and point `DATABASE_URL` and
`ARTIFACTS_DIR` at that restored tree as described in the deployment guide.
Verify persisted run results, raw artifacts, comparisons, analyses, and
campaign history before retiring the previous data. Keep the old volumes to
support rollback.

## Upgrade and rollback

1. Record the current Git commit and container image IDs.
2. Stop the backend and produce a verified backup.
3. Check out the intended, reviewed branch commit and inspect its migration
   notes and Phase 5A report.
4. Rebuild all pinned images and start with health checks enabled.
5. Run the sanitized runtime verification workflow before accepting an
   upgraded installation.
6. If startup, data migration, or runtime verification fails, stop the stack,
   rebuild the prior commit, and point it at the known-good state or restore
   snapshot. Preserve failed-run logs for diagnosis.

Do not perform database file surgery while the backend is running. Do not
automatically resume interrupted k6 jobs.

## Incident boundaries

- If the frontend port is listening beyond host loopback, stop the stack and
  correct the Compose port binding before restarting. The backend and demo
  ports must not be published directly to the host.
- If Docker's internal network is not `Internal: true`, stop the stack and
  correct `compose.yaml` before permitting experiments.
- If target authorization rejects the canonical demo, do not widen the
  allowlist or enable a host-gateway alias. Inspect the shared network
  namespace and target service health instead.
- If CPU or memory limits are absent from `docker inspect`, do not run k6.
- If disk space is low, stop new experiments, back up the data, and resolve
  retention with an explicit evidence-preservation plan. Do not delete raw
  measurements required for comparisons or provenance.
- Public ingress, arbitrary internet targets, multi-tenant access, live AI
  providers, and production workload execution are outside this deployment.

## Phase 6 artifact operations

Read authenticated `GET /api/v1/runs/artifact-storage` for logical usage, quota,
free disk space, reserve and minimum free space. HTTP 507 leaves an unused
individual approval available for retry until expiry. A campaign that loses
capacity between candidates terminates with an execution error and preserves
prior results. Inspect incomplete artifacts while the worker is stopped.

Back up SQLite and raw evidence together before any operator cleanup. Use an
offline snapshot and confirm the restored evidence hashes. Move only reviewed,
terminal run directories to external archival storage. The application retains
the measurement row and treats archived raw evidence as unavailable in place.
The service does not automatically delete artifacts.

[Resource benchmarks](RESOURCE_BENCHMARKS.md) and [container security audit](CONTAINER_SECURITY_AUDIT.md) describe measurement and scanning.

## Native AI provider checks

For a separately authorized provider check, use a dedicated native loopback
backend session and the [live AI procedure](LIVE_AI_VERIFICATION_GUIDE.md).
Keep provider values out of the frontend and out of the Compose deployment.
Mission Control shows local provider configuration state. Live availability
requires a successful interpretation request. The analyzer remains explicit
about deterministic fallback.
