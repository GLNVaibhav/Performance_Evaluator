# Feature and source commit dependencies

Integrate the Phase 6 reconstruction and Phase 7A documentation as one
foundational review unit on feature/native-platform-integration.
The following rows are commit review boundaries, in dependency order.
They are not independent cherry-pick queues. Preserve the history behind
both integration parents.

| Logical work | Source references | Depends on / reviewer focus |
|---|---|---|
| Native engine and backend | PRs #1–#3 through the common ancestor, then `b9a57ff` and `fb49007` | Canonical TestPlan, summary artifact, error versus verdict, guarded redirects |
| Native intent and frontend integration | PRs #4–#7 through `2f300f9`, then `83ea28e`, `a14c142` | Direct React–FastAPI contracts and actual measured browser workflows |
| Deterministic regression | `2a72476` | Canonical measures and retained run provenance, versioned compatibility and materiality |
| Evidence-backed analysis | `3b61615` | Existing measurements and regression snapshots. The provider cannot execute work. |
| Adaptive boundary search | `a9cf1ce` | Single-invocation k6, approval, immutable candidate evidence, deterministic selection and budgets |
| Security and persistence | `d83784e`, `347cbc3` | Shared operator checks, approved work, replay, interruption fencing and offline restores |
| Container packaging | `8d38aef` through `f28dc99` | Single local operator, CORS/host/network restrictions, persistent volumes, isolated execution |
| Release evidence and documentation | `32a42de`, `808fc43`, `cf5856b` | Functional and operator documentation and bounded production claims |
| Operational hardening and final evidence | `7975e32`, `c97bd90`, `1445434`, `ff59dd6`, `61cb562`, `e1917eb` | Storage reservations, provider parsing, refreshed runtime libraries, health, resource, audit and recovery evidence |

After the foundation, use separate feature branches only for genuine
future changes. `feature/integration-qa` at `1a2e4f3` has a unique
test commit. The owner can propose a separate review of still-useful
tests after adapting them to the integrated local authentication and
approval contract. Keep that QA ref intact through integration. Keep
the original feature branches intact as historical review evidence.

The following remote feature tips were verified to be ancestors of
the current dev tip and of the common reconstruction baseline.

| Branch | Tip |
|---|---|
| feature/backend-foundation | `5abf71d` |
| feature/demo-api | `74689a5` |
| feature/k6-performance-engine | `3f5bb97` |
| feature/ai-intent-architecture | `46cd3b4` |
| feature/target-auth-and-ai-analyzer | `b3feb13` |
| feature/frontend-app | `dcb4c63` |

The QA tip is not an ancestor of dev. Its unique test commit retains
Surendra's original attribution.

## Equivalence checks

The Phase 7 rehearsal staged Git tree `9b6f41002183c35950a607e29df423126d9918a7`,
identical to the verified Phase 6 snapshot tree. Equality covers the
execution engine, API routes, frontend, canonical models, policies,
SQLite storage, Compose deployment and documentation. The rehearsal
changes the integration topology while preserving the candidate
implementation. Relative to the former dev tree, it removes the
Convex runtime, duplicate compiler, simulation and probe paths, and
external bridge deployment assets. The archive retains those files.

For Phase 7A, compare the foundation tree with the reconstruction tip
that includes these three documents. Repeat the comparison on the PR
merge commit. If further
QA, CI triggers or documentation changes alter that tree, list each
authorized difference and prove its security and functional effect.
The two-parent approach preserves original Git attribution, including
Dev-3 Integration Lead, Vaibhav Gollamudi and Vighnesh-SV.

[Integration plan](GIT_INTEGRATION_PLAN.md)
