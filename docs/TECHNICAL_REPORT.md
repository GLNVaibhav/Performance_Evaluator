# Performance Evaluator: technical report

## Abstract

Performance Evaluator is a local AI-assisted performance testing system. It
converts structured workload intent into a deterministic, validated plan,
requires server-side approval, executes real k6 against an enrolled target,
and persists canonical measurements with raw artifacts. It adds deterministic
regression comparison, evidence-validated analysis, and bounded adaptive
campaigns. This report describes the verified implementation and its limits;
it does not claim production use or business impact.

## Requirements and architecture

The core requirement is to conduct genuine performance experiments rather
than fabricate dashboards. React/TypeScript provides the operator interface.
FastAPI validates intent and compiles a `TestPlan`; the server owns
authentication, target policy, approval, admission, execution, canonical
parsing, thresholds, and persistence. A real k6 subprocess contacts the
authorized fixture. SQLite stores run, comparison, analysis, and campaign
records; raw k6 artifacts are retained for provenance and inspection.

The compiler is deterministic. Approval binds to the exact workload
configuration, replay is rejected, and duplicate submissions from separate
clients are idempotent. Resource admission is bounded. Individual execution
and campaign cancellation/time limits are enforced on the server. Interrupted
work is recorded as an error/interruption and never resumed automatically.

## Intelligence components

Regression comparison first checks workload compatibility and then applies
`native-regression-v1`: p95 latency changes of at least 10% and 5 ms, average
throughput changes of at least 10% and 1 request/s, and error-rate changes of
at least 1 percentage point are material. Zero baselines are handled
explicitly. These are engineering materiality thresholds, not statistical
significance tests.

Analysis uses a versioned evidence registry and validates claim structure,
units, numeric values, evidence references, and endpoint attribution. Results
distinguish observed facts, inferences, unknowns, and recommendations. A
deterministic fallback remains available without credentials. The live AI
provider path has not been verified because provider credentials were not
configured.

Adaptive campaigns freeze their approved limits and select candidate VUs
deterministically. They expand upward/downward and refine the bracket within
experiment and time budgets, support cancellation, and persist history. A
historical controlled fixture campaign found 3 configured VUs passing and 4
failing under a 150 ms p95 threshold. That observation applies only to that
fixture and setup; it is not exact application capacity.

## Security and deployment

The isolated deployment pins Python, Node/npm, Nginx, dependency inputs, and
the k6 archive checksum. The API and demo share a private network namespace
to preserve the already-enrolled `127.0.0.1:8080` target; the API/demo
backplane is internal and has no external egress. Only the static frontend is
published, bound to host loopback. The Nginx API proxy uses a fixed upstream.

Containers run non-root, with read-only root filesystems, all capabilities
dropped, `no-new-privileges`, CPU/memory/PID ceilings, bounded scratch space,
and graceful stop periods. SQLite, artifact, backup, and restore data use
persistent volumes. Process-group cleanup and container stop behavior were
exercised. This is a local single-operator boundary, not a public deployment
security claim.

## Verification results

On 2026-12-04, final-head GitHub Actions workflows passed on commit
`f28dc99b8c935a03f86fef22169e02a8323b03ce`:

- Backend: 616 passed, 0 failed, 0 skipped, 4 warnings (Windows Server 2025,
  CPython 3.12.10, actual k6 0.57.0 loopback integration).
- Demo API: 23 passed.
- Frontend TypeScript check, production build, and npm audit: pass; npm audit
  reports zero vulnerabilities.
- Container runtime: image build/start, authentication, plan approval,
  real-k6 workload, regression comparison, evidence analysis, adaptive
  campaign and cancellation, target rejection, admission, process cleanup,
  restart retrieval, backup and restoration: pass.
- Native browser suite: 30 passed in the local Windows environment.

The container experiment recorded a healthy 2-VU/10-second run with 100 HTTP
requests, 9.9997 average requests/s, 1.368 ms p95, and PASS; and a
`db_latency` run with 56 requests, 5.5995 average requests/s, 168.813 ms p95,
and FAIL at 100 ms. Both had zero failed requests. Raw summaries and complete
sanitized verifier results are stored in `docs/evidence/`.

## Limitations

The package does not have a global artifact quota or automatic retention.
Actual CPU/memory utilization, disk and artifact growth, k6 overhead, and
supported local concurrency have not been measured. No container image CVE
scan was run. Live AI-provider behavior is unverified. The demo results are
controlled local measurements, not customer or production evidence. Public
deployment, public ingress, arbitrary external targets, and release
publication were not authorized.
