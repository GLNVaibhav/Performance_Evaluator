# Local security model

## Identity and access

One trusted workstation operator owns the application's records. FastAPI checks a high-entropy operator token against a SHA-256 verifier and an expiry. Missing configuration fails closed. Sign-out clears the browser tab's session storage. Rotate the verifier and expiry to revoke copies in other clients. The frontend build has no built-in credential.

All application routers require this identity. Liveness and OpenAPI are available on the loopback listener. Run Uvicorn with proxy headers disabled and keep the browser, backend and demo on loopback. CORS uses explicit origins. Start with the local startup procedure.

## Approval and execution

The server stores five-minute individual-run approvals bound to the canonical plan, target and credential fingerprint. The binding and run association survive restart. A SQLite transaction consumes the approval and creates one run. Repeating the same approved request returns that run, while a changed workload conflicts. Expired unused approvals are pruned when creating new ones. Rotation invalidates outstanding approvals. Campaigns retain independent frozen approval and transactional start.

Server-side enrollment requires an exact literal IPv4 loopback origin and an operator-configured port for ordinary API discovery and runs. The OpenAPI override stays on that origin. Local discovery streams a bounded response and disables proxies and redirects. API-approved k6 workloads disable redirects and use a restricted child environment. Campaigns retain dedicated loopback origin and method restrictions.

One advisory OS lock coordinates the API worker and the snapshot tool for one local SQLite database. The API admits at most four pending or active approved individual runs and one active campaign. It limits individual approvals per minute and caps outstanding unused approvals. Campaign candidates and individual runs share an execution lock. Interrupted approved runs become execution errors. Queued approved individual runs can be cancelled before the worker claims them. Running individual runs stop at their configured timeout. Campaigns retain Phase 3C restart and cancellation semantics.

## Artifacts and containment

An authenticated artifact request can read approved artifact names for a server-issued run ID. The route rejects resolved paths outside the run directory and limits the response size. Logs are monitored and captured up to the local size budget. The runner truncates persisted logs and checks the raw summary before metrics parsing.

Windows timeout cleanup kills and reaps the direct k6 process. The POSIX path creates a process group and signals it on timeout while the parent is active. Polling can briefly overshoot file limits. Windows process-tree and parent-death guarantees, quota enforcement, egress isolation and public ingress are deployment prerequisites.

Keep backups in operator-only storage. Stop the owning backend before taking a snapshot. From the backend directory, run `python scripts/local_snapshot.py backup app.db artifacts <new-snapshot-dir>`. Restore with `python scripts/local_snapshot.py restore <snapshot-dir> <new-restore-dir>`. Point the isolated backend at the restored database and artifact directory. Keep non-secret configuration alongside the snapshot and protect it using workstation file permissions. Schedule retention explicitly and keep original experiment evidence.
