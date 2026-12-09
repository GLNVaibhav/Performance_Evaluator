# Phase 8 repository audit

Audited baseline: main at `78ec1b0539561c67503904a6995855686e748ca0`. The owner clone and remote main agreed. The isolated demo remains the supported execution environment.

| Area | Classification | Repository evidence |
| --- | --- | --- |
| Execution and evidence | Existing capability | `engine_provider.py` wires real k6. The engine keeps raw summaries, operator approval, idempotent run creation, storage admission, and persistent results. Analysis claims are checked against observed evidence. |
| Outbound topology | Deployment and security restriction | `compose.yaml` explicitly clears the provider key. The backend and demo share an internal network; an isolated frontend ingress publishes only on loopback. |
| Target admission | Security restriction | `target_enrollment.py` accepts a literal loopback origin and enrolled port. Discovery and run creation call this gate, and browser campaigns have their own local-fixture constraints. |
| Discovery | Existing capability with missing functionality | `routes_targets.py` returns sanitized paths from same-origin `/openapi.json`. The loader bounds reads and disables unvalidated redirects. Page discovery and operator-managed method and endpoint catalogs are absent. |
| Intent and mission UI | Missing functionality | `routes_intents.py` exposes a process-wide demo endpoint list. `useMission.ts`, `MissionComposer.tsx`, and `CampaignPage.tsx` include demo defaults. There is no persisted external catalog to bind to compilation or approval. |
| AI | Provider configuration and security | `llm_intent_interpreter.py` and `ai_analyzer.py` already support OpenAI-compatible HTTPS APIs and validated output. Compose does not provide egress or credentials. Native k6 inherited provider environment variables on ordinary runs before this phase. |
| Regression coverage | Existing capability | Operator-access tests keep unenrolled targets from discovery or execution. k6 redirect and real-demo regressions verify the controlled path. |

## Implementation order and connection risks

1. Close the native provider-to-k6 credential inheritance gap before entering any credentials. Use fixed provider failure diagnostics, keep interpretation and analysis independent from execution, and record live evidence only after a real provider response.
2. Preserve the existing execution boundary. Before considering external acceptance, review the deployment's authorization and outbound policy. DNS validation at enrollment alone cannot bind the eventual peer. HTTP redirects, proxy environment, target mutations, stale approvals, and credentials crossing service boundaries are separate risks. A reviewed design needs connect-time enforcement, isolated provider traffic, bounded requests, explicit target ownership and scope, and an approval that binds to the current endpoint policy.
3. Verify the secured native demo path and clearly separate missing external or live-provider evidence from passed local tests. Use only the controlled demo in CI. No UCIF network or workload checks have been executed.

## External target design review

The trust boundary is the authenticated operator and independently administered
target ownership policy. An entered URL, a model suggestion, and a document
served by the target are untrusted descriptions. An ownership attestation in
the app alone does not establish hosting-provider permission.

| Risk | Required design property |
| --- | --- |
| Out-of-scope host, ports, or path | Use an immutable reviewed origin and explicit method/path policy. Disablement or a policy revision invalidates approvals. Keep read-only routes distinct from routes with side effects. |
| Network boundary crossing | Keep external testing separate from the demo network. Require independent connection-time destination enforcement and prevent direct egress outside that control. Validation and the actual peer must agree. |
| Cross-domain redirects and credential spill | Default to no external redirects. Keep provider, operator, and target credentials in separate scopes. Do not forward credentials across origins. |
| Unsafe discovery and model output | Accept metadata with source provenance. Restrict discovery to its approved scope, and require the deterministic compiler and approval to bind to an allowed endpoint revision. Treat target text and provider output as data. |
| Excess load or replay | Require independently enforced bounds and explicit approval. Preserve resource admission, cancellation, quotas, and auditable run identities. |
| Misleading evidence | Keep real k6 rather than synthetic results. Preserve exact target and policy revision with raw artifacts. HTTP metrics characterize requests, while browser rendering and machine telemetry require separate measurements. |

Any external candidate must first have a reviewed staging origin and authorized
test scope.

## External catalog increment

In the authenticated **External Targets** page, register a named HTTPS origin and
explicit GET paths using the target owner's approval reference. Keep credentials
out of the reference and specification. The catalog stores this metadata in the
local SQLite database. Enablement governs catalog preview and inspection.
An independently administered gateway pin is also required for workload approval.

Paste an OpenAPI 3 JSON document to inspect literal GET paths offline. The
importer ignores server URLs and external references, labels paths
specification-derived and unverified, and flags paths outside the existing
enrollment. Paths are not automatically added to authorization.

The preview reuses the existing deterministic compiler. It only accepts a
one-VU baseline for enrolled paths for up to five seconds, subject to any lower
catalog and server limits. The response indicates whether a matching gateway
policy makes it eligible for a separate approval. Preview creates no approval
or run record. Enrollment and preview require no AI provider.

| Local API | Purpose |
| --- | --- |
| GET or POST `/api/v1/targets/external` | List or register catalog records. |
| POST `/api/v1/targets/external/{id}/state` | Enable or disable catalog use. |
| POST `/api/v1/targets/external/{id}/import-openapi` | Inspect a bounded inline specification without network access. |
| POST `/api/v1/targets/external/{id}/preview` | Compile and validate a baseline preview without approval. |

The subsequent opt-in [external baseline profile](EXTERNAL_BASELINE.md)
adds administrator-pinned HTTPS egress, an explicit single-GET discovery
action, and real k6 execution for separately approved one-VU baselines.
The default Compose deployment and its loopback execution boundary remain
unchanged.
