# Phase 6 operational hardening

Starting point `cf5856b8ace92164678b1d9728d71251557af9ac`. The clean Windows worktree fast-forwarded from its Phase 4 tip to the verified remote release candidate. GitHub runs 47365558890 and 47365558675 succeeded on the starting candidate. Those runs are historical evidence.

## Independent audit

| Severity | Source | Observed behavior and impact | Repair and verification |
|---|---|---|---|
| High in unattended use | Run and campaign admission in backend/app/api and backend/app/services | The candidate limited execution concurrency and individual k6 files. The admission and launch paths had no aggregate retained-byte check. Repeated successful runs could consume an unbounded amount of shared volume space. | Apply budget checks at transactional submission, campaign start, each candidate, and serialized launch. The regression fixture fills the logical quota without consuming the underlying disk. |
| Medium | backend/app/services/k6_engine/engine.py | Script materialization preceded any per-script budget. The renderer can expand operation data into a file much larger than its original inputs. | Reject a script above 1 MiB before writing it. Existing measurement error semantics still yield no performance result. |
| Medium, optional provider | backend/app/services/llm_intent_interpreter.py | A mock provider returning a JSON array raised TypeError. A mock status containing a controlled marker returned the marker in API error text. The interpreter buffered the response. | Validate the envelope and object before indexing, suppress provider values in validation errors, and bound streaming reads. Focused tests cover both reproductions and an oversized response. |
| Medium | Container workflow and pinned runtime bases | Version pins and package checks establish reproducibility. Image-level operating-system and binary advisories had no current scan evidence. | Scan actual built images using pinned Trivy and record database metadata, identities and full findings. |
| Medium | deploy/verify_runtime.py | Functional recovery and runtime limit checks existed. Idle, loaded and startup/shutdown utilization were unmeasured. | Wrap the existing controlled runtime verification with resource samples and a bounded repeated sequence. |
| Informational | Intent, approval, replay, campaigns, k6 execution and rendering, SQLite, analysis and React | The Python API remains authoritative. The browser presents compiled plans and measured data. The provider has no execution authority. Existing server-side approval, replay, evidence and measurement paths remain in place. | Preserve architecture and test assertions. Use live local real-k6 exercises and add an owner-only provider verification guide. |

The intended deployment remains an isolated single-operator system. The storage scan treats regular retained bytes as used space, including incomplete executions. It rejects filesystem links and leaves evidence intact. Admission reserves 12 MiB for a potential run. The logical quota does not replace an OS filesystem quota or protect against a separate process that writes to the same volume.

## Verification and readiness

The initial focused Windows gate passed 56 tests and skipped a symlink test requiring workstation privileges. The Phase 6 full suites, runtime benchmark and container scan evidence are recorded separately after completion. Docker is absent from the local environment. The authorized GitHub runner performs the container checks on a disposable isolated stack.

- [Resource benchmarks](RESOURCE_BENCHMARKS.md)
- [Container security audit](CONTAINER_SECURITY_AUDIT.md)
- [Owner's live AI verification guide](LIVE_AI_VERIFICATION_GUIDE.md)
- [Operations runbook](OPERATIONS_RUNBOOK.md)

Live AI verification remains BLOCKED. Public deployment is NOT AUTHORIZED. Phase 7 requires Phase 6 acceptance and does not grant permission to modify protected or release references.
