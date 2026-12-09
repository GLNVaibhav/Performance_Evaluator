# External testing capability status

The public-target default is a pinned HTTPS baseline with one VU,
one forwarding slot, one-second pacing and at most five seconds of
configured workload duration. The opt-in isolated profile adds one
active workload lease with two slots. Its Linux gateway refuses to open
a lease in a namespace with a default route or a routed IPv4 interface.
The profile requires a separately configured `.example` identity and
administrator pin. It retains the prior TLS fixture as its default
when no profile map is provided.

| Capability | Deployable status | Verification and limits |
| --- | --- | --- |
| Target enrollment and authorization | Available for HTTPS GET | Browser and Docker cover enrollment, active pin scope, and exact-plan approval. |
| Endpoint intelligence | Available within enrolled scope | Supports literal paths, offline OpenAPI inspection and an explicit single GET. Imported paths remain unverified until checked. Automatic site crawling is unavailable. |
| Manual compilation and approval | Available for baselines | Docker browser verification compiled and approved a weighted plan, ran real k6, and retrieved the persisted result after reload. |
| External natural-language planning | Available when configured | Offline provider-contract tests exercise scoped paths and limits. Live interpretation of an external mission remains unverified. |
| Concurrent gateway admission | Available in the isolated profile | One lease authorizes exact paths, one or two slots, the configured dispatch rate and a bounded duration. The gateway reconciles dispatched requests and complete upstream responses with k6. Missing samples prevent an experiment verdict. |
| Isolated stress and soak | Available | Docker browser verification completed a stress run and a 12-second soak. The server allows at most 15 seconds with a matching administrator profile and target ceiling. Sustained production stability remains unverified. |
| External adaptive campaigns | Available in the isolated profile | Docker browser campaign `5f7bbaed3a9a4974b914c9482ed1a66d` observed PASS at one VU and FAIL at two VUs after controlled HTTP 503s. Each probe used its own gateway lease under a frozen approval. |
| External regression comparisons | Available with compatibility checks | Controlled Docker runs passed the sample requirement for healthy repeat, added latency and HTTP error injection comparisons. Classifications describe observed changes. |
| Results, history, artifacts and deterministic analysis | Available for baselines | The Docker fixture completed run `ff5329b1ca7d4c6782ba0298ce1450aa` with five requests, zero failures and a PASS verdict. Browser reload showed verified gateway timing. Offline restoration recovered the run and verified the k6 artifacts. |
| Evidence-backed live AI analysis | Unverified | Deterministic analysis remains available. |
| Public staging acceptance | Pending | Controlled verification uses isolated fixtures. UCIF requires hosting authorization and an approved exact workload. |

See [External Baseline](EXTERNAL_BASELINE.md) for the candidate startup
procedure and the measurement boundaries.
