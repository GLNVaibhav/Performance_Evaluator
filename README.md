# Autonomous Performance Evaluator

"Describe the performance goal. The system plans, runs, investigates, and explains the test."

A local performance evaluation application: React/TypeScript communicates directly
with FastAPI, which validates intent, deterministically compiles a TestPlan, and
executes real k6 workloads after explicit user approval. Results are measured,
persisted in SQLite, and evaluated against deterministic thresholds.

## Status

Codex-native reconstruction, local-only. Start with [local startup](docs/LOCAL_STARTUP.md)
and the [Phase 1 verification report](docs/RECONSTRUCTION_PHASE1_REPORT.md).
Natural-language interpretation requires separately configured provider credentials;
structured intent compilation and real execution do not. Adaptive search is not
implemented in this branch. No Convex, Freebuff, tunnel or execution bridge is required.

## Branch model

- `rebuild/codex-native` — isolated reconstruction branch
- `archive/freebuff-v1.0.0` — preserved post-Freebuff release
- `dev` and `main` — existing branches, unchanged by reconstruction
- `feature/*` — individual development branches, PR'd into `dev`

## Team ownership

| Area | Owner |
|---|---|
| Backend, orchestration, domain contracts | Developer 1 |
| Performance engine (k6 renderer, payload generation, metrics) | Developer 2 |
| Integration / review gate | Developer 3 |
| Canonical demo target API | Developer 4 |
| Testing / tooling | Developer 5 |

## Layout

```
backend/       FastAPI app, domain schemas, run lifecycle, persistence
demo-api/      Canonical e-commerce demo target for performance testing
```
