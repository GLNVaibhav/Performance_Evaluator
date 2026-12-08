# External testing capability status

The public-target default is a pinned HTTPS baseline with one VU,
one forwarding slot, one-second pacing and at most five seconds of
configured workload duration. The opt-in isolated profile adds one
active workload lease with two slots. Its Linux gateway refuses to open
a lease in a namespace with a default route or a routed IPv4 interface.
The profile accepts only the fixed HTTPS fixture identity and pin.

| Capability | Deployable status | Verification and limits |
| --- | --- | --- |
| Target enrollment and authorization | Available for HTTPS GET | Browser and Docker cover enrollment, active pin scope, and exact-plan approval. |
| Endpoint intelligence | Available within enrolled scope | Supports literal paths, offline OpenAPI inspection and an explicit single GET. Imported paths remain unverified until checked. Automatic site crawling is unavailable. |
| Manual compilation and approval | Available for baselines | Docker browser verification compiled and approved a weighted plan, ran real k6, and retrieved the persisted result after reload. |
| External natural-language planning | Available when configured | Offline provider-contract tests exercise scoped paths and limits. Live interpretation of an external mission remains unverified. |
| Concurrent gateway admission | Available in the isolated profile | The gateway accepts one lease with exact paths, a duration ceiling, two forwarding slots and at least 100 ms between dispatches. The budget is at most ten starts per approved second. The browser-to-k6 Docker run `c69e58be54e24ecdab578f8b407839b1` recorded 12 completed requests and the HTTPS fixture independently measured peak concurrency of two. |
| Isolated stress and soak | Available | Docker ran a two-VU stress experiment with one second ramp-up, a two-second hold and one second ramp-down. Two five-second soaks also completed. This verifies short soak orchestration. |
| External adaptive campaigns | Unavailable | The campaign service still requires its existing controlled-target enrollment and execution context. |
| External regression comparisons | Available with compatibility checks | The isolated Docker soak pair produced 22 and 21 completed requests and a compatible `LATENCY_REGRESSION` verdict under the existing policy. No degradation was injected in that comparison. |
| Results, history, artifacts and deterministic analysis | Available for baselines | The Docker fixture completed run `ff5329b1ca7d4c6782ba0298ce1450aa` with five requests, zero failures and a PASS verdict. Browser reload showed verified gateway timing. Offline restoration recovered the run and verified the k6 artifacts. |
| Evidence-backed live AI analysis | Unverified | Deterministic analysis remains available. |
| Public staging acceptance | Pending | Controlled verification uses isolated fixtures. UCIF requires hosting authorization and an approved exact workload. |

See [External Baseline](EXTERNAL_BASELINE.md) for the candidate startup
procedure and the measurement boundaries.
