# External testing capability status

The deployable external profile is a pinned HTTPS baseline with one VU,
one forwarding slot, one-second pacing and at most five seconds of
configured workload duration. Its latency includes the gateway.

| Capability | Deployable status | Verification and limits |
| --- | --- | --- |
| Target enrollment and authorization | Available for HTTPS GET | Browser and Docker cover enrollment, active pin scope, and exact-plan approval. |
| Endpoint intelligence | Available within enrolled scope | Supports literal paths, offline OpenAPI inspection and an explicit single GET. Imported paths remain unverified until checked. Automatic site crawling is unavailable. |
| Manual compilation and approval | Available for baselines | Docker browser verification compiled and approved a weighted plan, ran real k6, and retrieved the persisted result after reload. |
| External natural-language planning | Available when configured | Offline provider-contract tests exercise scoped paths and limits. Live interpretation of an external mission remains unverified. |
| Concurrent gateway admission | Unavailable for deployable external runs | Only the earlier pytest fixture exercised two forwarding slots. Per-workload admission and request budgets are absent in the deployable gateway. |
| External stress, soak and adaptive campaigns | Unavailable | Controlled local campaign coverage does not establish external execution. |
| External regression comparisons | Available with compatibility checks | Prior external baseline comparisons returned insufficient evidence at their sample sizes. The existing evidence threshold remains in effect. |
| Results, history, artifacts and deterministic analysis | Available for baselines | The Docker fixture completed run `ff5329b1ca7d4c6782ba0298ce1450aa` with five requests, zero failures and a PASS verdict. Browser reload showed verified gateway timing. Offline restoration recovered the run and verified the k6 artifacts. |
| Evidence-backed live AI analysis | Unverified | Deterministic analysis remains available. |
| Public staging acceptance | Pending | Controlled verification uses isolated fixtures. UCIF requires hosting authorization and an approved exact workload. |

See [External Baseline](EXTERNAL_BASELINE.md) for the candidate startup
procedure and the measurement boundaries.
