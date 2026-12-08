# Cloud deployment and target readiness

The approved budget is ₹0/month. Use the [zero-cost deployment runbook](ZERO_COST_DEPLOYMENT.md) for current provisioning decisions. The paid hosting comparison below is retained for reference.

## Deployment boundary

Vercel can build and serve the React/Vite application. Use the same repository and set the project root to `performance-evaluator-frontend/app`. The checked-in `vercel.json` uses `npm ci`, `npm run build`, and `dist`. The existing hash routes, such as `/#/history`, fetch `/` on refresh, so no catch-all rewrite is needed. API paths remain reserved for a separately approved ingress. Configure Node 24 and use the lockfile. Suggested project name is `performance-evaluator`. [Vite on Vercel](https://vercel.com/docs/frameworks/frontend/vite#using-vite-to-make-spas)

The application runtime needs a persistent single-writer FastAPI worker that owns its k6 subprocesses and campaigns, local block storage for SQLite and artifacts, and a separate policy-controlled HTTPS gateway. The gateway is private to the worker. It alone connects to approved destination pins. Keep the sandbox network, process teardown, artifact quotas, and backup/restore semantics in the existing Compose deployment. Vercel Functions have invocation lifetimes and cannot preserve this worker, network topology, and durable local state. [Function limits](https://vercel.com/docs/functions/limitations)

The least disruptive first hosted backend is a dedicated Linux VM with Docker Compose, a separate data disk or capacity-managed local volume, and encrypted off-host backups. Retain a single worker and disable autoscaling. SQLite remains viable for a single operator and single writer. A multi-worker or multi-instance deployment would require coordinated admission, job ownership, persistence, and recovery before it can be supported.

### HTTPS ingress and identity

The current client refuses to attach an operator bearer token to a remote absolute API URL. FastAPI also accepts only loopback Host values, and the existing Docker frontend publishes to loopback. The operator verifier is a single expiring bearer hash; it does not provide separate named accounts, roles, or per-operator rate limits. Preserve these defaults. Do not use a wildcard CORS setting or expose the worker's internal listener.

Use the same-origin `/api/v1` path for an approved operator deployment, with `VITE_API_BASE_URL` set to an empty string. The configuration in this branch prepares static routes only. Before connecting a hosted frontend, require a protected HTTPS ingress that authenticates operators, limits request rate and body size, and forwards only the intended API routes to the private backend. If routed through Vercel, authorize and test the proxy-to-origin connection separately, prevent direct origin bypass, preserve backend operator authorization, and keep tokens out of both proxy logs and caching. Use a protected preview against separate staging state. Never point an unreviewed branch preview at the real operator API. A VM-hosted, identity-protected same-origin UI and API is the simpler operational starting point if the split private ingress cannot meet those conditions.

Keep `CORS_ALLOWED_ORIGINS` exact if cross-origin access is separately designed and authorized. Verify invalid and expired credentials, unauthorized run and artifact access, non-operator enrollment, approval replay and mismatches, API limits, and both gateway and backend isolation before moving past protected staging. Prefer short-lived, individually attributable operator sessions before making a multi-operator service. Keep gateway keys and operator verification material on the backend host. The default Compose overlay clears `LLM_API_KEY` and keeps the worker off the public internet. Hosted live AI needs an independent approved OpenRouter-only outbound route or broker, with credentials confined to the AI transport. The gateway and k6 must never receive the AI key. Manual plans and deterministic analysis operate with AI disabled.

### Hosting cost comparison

Indicative USD per month as of December 8, 2026. Confirm region, taxes, backup storage, network egress, and policy before ordering.

| Option | Cost reference | Operational fit |
| --- | --- | --- |
| Vercel static frontend | Hobby $0 when eligible; Pro starts at $20 plus usage | Vite build, CDN, optional preview protection. Separate worker required. [Pricing](https://vercel.com/pricing) |
| DigitalOcean Basic Droplet | $24 for 2 vCPU, 4 GiB, 80 GiB; extra for backup or additional storage | Preserves Compose, local block storage, Linux firewall and Docker network controls. Operator owns patching and restore. Confirm permitted test traffic with the provider. [Pricing](https://www.digitalocean.com/pricing/droplets) · [AUP](https://www.digitalocean.com/legal/acceptable-use-policy) |
| Render managed containers | $25 for a 1 CPU/2 GB service or $85 at 2 CPU/4 GB; disks $0.25/GB per month and other services extra | Persistent disks are single-service and attached to a paid instance. Private networking does not establish the worker-to-gateway-only egress boundary. Budget for separate services and prove equivalent network controls before selecting. [Pricing](https://render.com/pricing?sid=fd383399-34c2-4faf-9a0e-f6893ade3d1a) · [Persistent disks](https://render.com/docs/disks) · [Private networking](https://render.com/docs/private-network) |

Budget about $44/month for a Pro frontend and the example VM before backup, domain, egress and optional AI. Price does not establish sufficient soak capacity. Use the existing resource limits as the starting envelope, with disk, CPU, descriptor and memory monitoring in protected staging.

## Hosting-independent target policy

Enrollment, compilation, measurement, and analysis use the canonical target, workload and result contracts. No target code needs to know whether DNS resolves to AWS, Azure, Google Cloud, Vercel, Render, Railway, a VPS, or a self-hosted service. Eligibility depends on the exact HTTPS origin, operator-approved GET paths, a reviewed public IPv4 pin, exact workload approval and successful TLS/peer checks. Dynamic or IPv6-only origins need supported pin lifecycle or address handling before acceptance. DNS or hosting-provider approval alone grants no execution authority. [Pin validation](../backend/app/services/external_egress.py) · [Plan approval](../backend/app/services/external_execution.py)

| Capability | Application boundary |
| --- | --- |
| Hosting-independent authorization design | Supported by provider-neutral origin, pin, endpoint and workload contracts. Each real origin needs enrollment and destination validation. |
| Public HTTPS baseline | One VU, at most five seconds, exact GET paths, one forwarding slot and paced requests. Enrolled origin and administrator pin are both required. Isolated evidence verifies the transport and enforcement. Actual authorized public execution remains pending. |
| Stress and soak | Verified using isolated HTTPS policy only. Current workload contract limits forwarding to two slots, up to ten starts per second, and at most 15 seconds per lease. Target, operator and global caps can reduce those limits. The current soak shows bounded orchestration. Long-duration stability remains unverified. |
| Adaptive path | Verified using isolated HTTPS policy and frozen campaign authority with probe and aggregate budgets. Public targets are outside the approved profile. A passing/failing bracket is evidence about the tested workloads. |
| Public stress, soak and adaptive readiness | Blocked by the application's isolated-policy gate and by the absence of approved real-origin verification. Provider permission alone cannot enable these modes. |
| Live AI | Target-aware interpretation and validated evidence analysis passed using the same OpenRouter model. Manual planning and labeled deterministic fallback remain available. |

For future administrator-authorized use, separate target ownership and provider conditions from the technical execution policy. Define versioned permissions per origin and environment with an approver, proof or review record, validity window, revocation, allowed workload types, and aggregate ceilings. Bind the applicable policy revision to exact-plan approval, campaign limits and lease enforcement. Enforce quotas across runs, and invalidate approvals when a target, pin, policy or authorized window changes. Start with a protected staging pilot and require rejection and recovery evidence before enabling any expanded policy. Longer soak requires duration, cancellation, disk and termination verification across worker restarts. For adaptive acceptance, prove that each probe stays inside the approved bounds and that a gateway-limited run never moves the target-performance bracket.

Provider policy is a separate gate for the target host and the runner host. Record any required permission from each applicable provider, required notice windows, workload ceilings, and stop criteria. Vercel specifically documents advance coordination and approval for load tests. Hosting the UI on Vercel has no bearing on what targets the worker may test. No origin has been accepted for public workload traffic by this plan. [Vercel load testing policy](https://vercel.com/kb/guide/what-s-vercel-s-policy-regarding-load-testing-deployments)

## Configuration and acceptance

| Scope | Configuration names |
| --- | --- |
| Public frontend build | `VITE_API_BASE_URL` only. Blank for the approved same-origin route. Never put secrets in a `VITE_*` variable. |
| Worker and persistence | `DATABASE_URL`, `ARTIFACTS_DIR`, `K6_BINARY`, `MAX_VUS`, `MAX_DURATION_S`, `K6_EXECUTION_TIMEOUT_S`, reviewed local demo safety settings, `CORS_ALLOWED_ORIGINS` |
| Operator backend | `PERF_OPERATOR_TOKEN_SHA256`, `PERF_OPERATOR_TOKEN_EXPIRES_AT` via the existing operator provisioning workflow |
| External backend and gateway | `PERF_EXTERNAL_PINS`, `PERF_EXTERNAL_EGRESS_KEY`; worker also uses `PERF_EXTERNAL_GATEWAY_URL`. Keep `PERF_EXTERNAL_ISOLATED_PROFILE=0` for any real-origin pilot. |
| Optional AI backend only | `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT_S`, `LLM_ANALYSIS_TIMEOUT_S`, `LLM_ANALYSIS_MAX_TOKENS` |

1. Approve the provider and budget, the isolated staging origin, the private ingress design, and the exact Git revision. Keep stable local data, volumes and ports separate.
2. Build pinned container images and a preview frontend. Check unauthenticated rejection, expired credentials, absent secrets in assets or logs, direct-origin isolation and authenticated browser deep-link refresh.
3. Accept a single exact test plan and verify real k6 execution, gateway accounting, raw artifact integrity, and measured result retrieval. Verify authorized controlled baseline, stress, soak and adaptive workflows; keep real-origin execution within its separately approved policy.
4. Verify cancellation, approval mismatch and replay rejection, bounded gateway policy, regression and analysis, a provider failure with labeled fallback, a worker restart, and an independently verified off-host restore.
5. Review a fresh dependency and image scan for the exact production builds before approving a promotion. Deny public access while any material finding remains unreviewed.

Pin the prior frontend deployment and the prior runtime image IDs. Before rollout, quiesce the worker, take a verified backup of SQLite and artifacts, and test restoration to a separate location. For rollback, disable ingress and workload admission, stop and reconcile in-flight work, restore the previous deployment/image set, and only use a separately restored compatible volume if state rollback is required. Preserve historical refs and (v1.0.0).

Proposed Git sequence is reviewed feature-branch publication, a draft integration PR to the approved integration branch, exact-SHA CI and protected staging acceptance, owner approval, then merge without rewriting history. Main promotion, provider purchases, hosted publication, and any external workload require separate approval. Static preparation alone leaves cloud acceptance blocked pending protected API connectivity and hosting authorization. [Local deployment](DEPLOYMENT_GUIDE.md) · [Recovery runbook](OPERATIONS_RUNBOOK.md)
