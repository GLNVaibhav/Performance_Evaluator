# Performance Evaluator: portfolio case study

## Problem

Performance experiments commonly involve hand-maintained scripts, separate
dashboards, and subjective comparison. That makes it difficult to reproduce a
test, know whether a result is trustworthy, or explain exactly which evidence
supports a conclusion. This project reconstructs an AI-assisted workflow
around actual k6 measurements and server-owned execution decisions.

## Engineering work

The implementation uses React and TypeScript as a presentation layer and
FastAPI as the single authority. Structured intent compiles deterministically
to a validated `TestPlan`. The server binds approval to the exact plan,
enforces target authorization and admission, launches a real k6 subprocess,
parses raw k6 output into canonical metrics, evaluates thresholds, and
persists results and artifacts in SQLite-backed history.

The intelligence layer adds deterministic workload-compatible regression
comparisons, versioned materiality rules, evidence identifiers, structured
claim validation, deterministic analysis fallback, and bounded adaptive
campaign orchestration. Provider generated claims cannot override execution
authorization, verdicts, or candidate selection.

The local deployment packages the UI, API, k6 executable, and canonical demo
into a Compose topology with pinned inputs, persistent storage, non-root
read-only containers, resource ceilings, fixed ingress, and an internal
backend/demo network. It preserves loopback target authorization instead of
adding a container-specific target bypass.

## Verification evidence

The final CI branch-head revision passed 616 backend tests, 23 demo API tests,
TypeScript checks, a frontend production build, npm audit, and Windows
real-k6 integration. The native browser suite separately passed 30 scenarios.
The container runtime verifier passed authentication, exact approval and
replay checks, cross-client duplicate protection, healthy and degraded real
k6 experiments, regression comparison, deterministic analysis, adaptive
campaign execution and active cancellation, target rejection, admission
limits, process cleanup, restart retrieval, and backup restoration.

The recorded container experiment used 2 configured VUs for 10 seconds.
Healthy fixture: 100 requests, 9.9997 average requests/s, 1.368 ms p95, PASS.
`db_latency` fixture: 56 requests, 5.5995 average requests/s, 168.813 ms p95,
FAIL at 100 ms. Both had zero failed requests. This is fixture evidence, not a
capacity claim or a production performance claim.

## Constraints and next work

The deployment is intended for one trusted local operator and an enrolled
local fixture. Actual resource usage, artifact growth, global storage quotas,
and container image vulnerability scanning remain unverified. Public
deployment and live AI-provider verification remain blocked. Appropriate
future work includes measured storage/CPU profiles, retention design, image
scanning, and a reviewed production threat model before any external exposure.

More detail: [technical report](TECHNICAL_REPORT.md), [security model](SECURITY_MODEL.md),
and [Phase 5A runtime evidence](RECONSTRUCTION_PHASE5A_REPORT.md).
