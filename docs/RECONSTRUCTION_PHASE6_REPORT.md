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

Docker is absent from the local environment. The authorized GitHub runner performs the container checks on a disposable isolated stack.

| Command | Executed outcome |
|---|---|
| `python -m pytest -q -ra --junitxml=../../work/phase6-backend-final.xml` in backend, with k6 0.57.0 and the local demo | 624 passed, 0 failed, 1 skipped, exit 0, four dependency deprecation warnings. The symlink test was skipped on Windows because creating filesystem links depends on workstation privileges. |
| `python -m pytest -q -ra` in demo-api | 23 passed, 0 failed, 0 skipped, exit 0. |
| `npx.cmd tsc -b --noEmit` and `npm.cmd run build` | Both exited 0. |
| `node node_modules/@playwright/test/cli.js test` against the isolated local services, k6 0.57.0 | 30 passed, 0 failed, 0 skipped, exit 0. |
| `npm.cmd audit --json` | Exit 0, zero reported vulnerabilities. |
| `python deploy/measure_runtime.py` and `bash deploy/scan_images.sh` in Ubuntu workflow 47609890307 on `7975e32` | Both exited 0. The image scan reported severe advisories, which triggered a runtime-image refresh and a rescan. |

The first Ubuntu runtime run verified HTTP 507 quota exhaustion, retry-safe
approval, duplicate submissions, mixed admission, activated campaign
cancellation, interrupted recovery, and offline restoration. It completed
two ordinary campaigns and a cancelled campaign, plus discrete fixed-load
experiments including a 15-second case under the existing ceiling. Its
15-second run `f6b9d7eccd1e4e49a759b7c3c319aa84` measured 149 requests
and 1.72 ms p95 with PASS. This was a bounded stability sequence.

An independent Windows check used the checksum-verified k6 2.4.0 binary
and the same approved 2-VU, 15-second plan. Normal run
`b341af6dc2bf493d8d5493240fa27097` measured 150 requests and 2.37 ms p95
with PASS. Database-latency run `001fe3588f784280a5b2be17eba718be`
measured 84 requests and 162.49 ms p95 with FAIL. Both completed, retained
raw hash evidence, and remained retrievable after reopening the backend
and offline restoration. Comparison
`1816a71e0e1c4608a2505d57a6aafedb` classified MULTIPLE_REGRESSIONS.
[Windows k6 2.4.0 evidence](evidence/phase6/k6-2.4.0-windows-extended.json)

- [Resource benchmarks](RESOURCE_BENCHMARKS.md)
- [Container security audit](CONTAINER_SECURITY_AUDIT.md)
- [Owner's live AI verification guide](LIVE_AI_VERIFICATION_GUIDE.md)
- [Operations runbook](OPERATIONS_RUNBOOK.md)

Live AI verification remains BLOCKED. Public deployment is NOT AUTHORIZED. Phase 7 requires Phase 6 acceptance and does not grant permission to modify protected or release references.

## Final acceptance

Runtime source `61cb562418b3fc8eff3391fa6f10399edadcf342` was rebuilt from
the pinned Trixie and Alpine images, installed the targeted TLS and
compression fixes, and ran the measured real-k6 container gate. The final
Windows browser suite with k6 2.4.0 passed 30 tests, with 18 actual-service
and 12 isolated cases. It exited 0 with zero failures or skips. The local
demo and runner services were stopped and their listeners verified closed.

| Criterion | Result |
|---|---|
| Existing Phase 1–5B capabilities | PASS |
| Independent release audit and defect remediation | PASS |
| Resource utilization measurement | PASS |
| Global artifact quota and safe exhaustion | PASS |
| Container vulnerability scanning and available severe fixes | PASS for isolated use. Unfixed high findings remain documented. |
| Operational stability | PASS for a bounded discrete workload sequence |
| AI configuration readiness audit | PASS |
| Live AI-provider verification | BLOCKED |
| Full regression suite | PASS |
| Container runtime regression | PASS |
| Documentation accuracy | PASS |
| Public deployment | NOT AUTHORIZED |

The final Ubuntu runner recorded normal PASS
`ffa2697f05c34aef81e8767a96711ca5`, database-latency FAIL
`d17a5d338e50417287047a62386495e5`, 15-second PASS
`1c8a55e38e93491faee43855bd10d71b`, and repeated fixed-load PASS
`4aa9be4ef470464bb64d6be65679e716`. It exercised completed campaigns
`1d2c02172a014d0da46a1fb341012ba8` and
`2dffcba917e34a7ba15dae386e3eeeaf`, and cancelled active campaign
`d38dc070e18f43a297ed70b875c7c5fb`. The archive records run results,
raw artifact hashes, physical runtime controls and retrieval after
restart and snapshot restoration.

[Container and scanner result](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/47611431907) · [Final sanitized operational evidence](evidence/phase6/workflow-47611431907-stability.json)
