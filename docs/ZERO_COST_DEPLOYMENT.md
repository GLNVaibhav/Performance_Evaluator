# Zero-cost OCI deployment runbook

## Recommendation

Use one Oracle Cloud Infrastructure Always Free Ubuntu ARM64 VM in the tenancy's home region. Run the existing Compose worker, demo, and Nginx frontend with SQLite and artifacts on an attached block volume. Expose the working operator UI privately over Tailscale Serve, with the application operator check still enabled. A personal Vercel Hobby deployment can serve the static portfolio build. Authenticate and accept the real operator workflow on the VM’s private same-origin URL. The current browser client deliberately blocks authenticated requests to a separate remote API origin, so the Vercel build by itself cannot run tests. See [the existing cloud boundary audit](CLOUD_DEPLOYMENT_PLAN.md#https-ingress-and-identity).

The proposed recurring infrastructure cost is **₹0/month if capacity is available and the account stays inside the included allowances**. Vercel is optional. The gateway, target registry, compiler and k6 runtime remain independent of all hosting providers. Do not use any temporary credit, paid upgrade, custom domain purchase or paid networking service to make this plan work.

## Allowances and eligibility

| Service | Current free allowance and constraint |
| --- | --- |
| OCI Ampere A1 | One `VM.Standard.A1.Flex` with **2 OCPUs and 12 GB RAM**. Oracle documents 1,500 OCPU-hours and 9,000 GB-hours per month. Even a 31-day month uses 1,488 and 8,928 respectively. Count all A1 instances in the tenancy. Capacity is confirmed only when provisioning succeeds in the home region. [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) |
| OCI storage | 200 GB aggregate boot and block volumes in the home region and five eligible volume backups. Use a default boot disk plus a 100 GB data volume if that fits the entire tenancy. Always Free-only Object Storage allows 20 GB combined and 50,000 requests/month. Keep encrypted backup objects in Standard storage and stay below the smallest applicable allowance throughout trial and free account states. [Storage allowances](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) |
| OCI networking | One ordinary Oracle-provided ephemeral public IPv4 on the VM for outbound access, with a public subnet and Internet Gateway. No separate IP charge is listed in Oracle's public-IP guidance. Confirm the proposed configuration in the console before provisioning. Inbound and the first 10 TB/month of regular internet egress are listed as free. Omit NAT, load balancers and other billable services. Publish no operator, worker or gateway port to the internet. [Address documentation](https://docs.oracle.com/en-us/iaas/Content/Network/Tasks/managingpublicIPs.htm) · [Address charge guidance](https://www.oracle.com/a/ocom/docs/cloud/virtual-cloud-network-100.pdf#page=16) · [Network prices](https://www.oracle.com/cloud/price-list/#oci-networking) |
| OCI account lifecycle | Oracle India describes a card and identity check with a possible temporary authorization hold. Always Free quotas continue after the separate 30-day trial on an eligible account. Do not use the trial's $300. Idle A1 instances can be reclaimed after a seven-day period meeting the documented CPU, network and RAM thresholds below 20%. The account can separately become eligible for suspension if inactive for 30 days. Plan for rebuild and recovery. [India FAQ](https://www.oracle.com/in/cloud/free/faq/) · [Idle instances](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) |
| Vercel Hobby | Free for personal, non-commercial use. A student portfolio fits if the actual usage remains personal and non-commercial. Use the generated domain and stay within quotas. Vercel's published load-testing policy applies separately to Vercel-hosted targets and limits load testing to Enterprise or a prior arrangement with its sales team. [Hobby](https://vercel.com/docs/plans/hobby) · [Target testing policy](https://vercel.com/kb/guide/what-s-vercel-s-policy-regarding-load-testing-deployments) |
| Tailscale Personal | Free for up to six personal users. Serve can provide HTTPS and a private `ts.net` name. Restrict access to the owner's approved devices and identities. Serve remains inside the tailnet. [Free plan](https://tailscale.com/docs/account/manage-plans/free-plans-discounts) · [Serve](https://tailscale.com/docs/features/tailscale-serve) |
| OpenRouter | Keep `nvidia/nemotron-3-ultra-550b-a55b:free` and `https://openrouter.ai/api/v1`. The public catalog returned zero prompt and completion prices when checked. The documented unpaid limit is 20 requests/minute and 50/day, with availability subject to change. Keep manual planning and labeled deterministic analysis available. [Free model limits](https://openrouter.ai/collections/free-models) · [Selected model](https://openrouter.ai/nvidia/nemotron-3-ultra-550b-a55b:free) |
| GitHub Free | Standard runners for public repositories are free. Private repositories on Free have 2,000 standard runner minutes/month and 500 MB of artifact storage. Use standard ARM64 runner labels when approved, cap spending and retention, and keep private performance artifacts outside CI. [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Runner labels](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job) |

OCI's published security testing policy prohibits load testing against Oracle Cloud Services. Obtain a written determination for the intended use of this tenancy as an outbound testing runner before enabling external egress. Target-owner approval is separate from the target host's terms and approval. Leave the cloud deployment in demo/manual mode until both applicable provider conditions and the workload are approved. Never use synthetic activity to avoid reclaim policies. [Oracle testing policy](https://www.oracle.com/corporate/security-practices/testing/cloud/)

## Host and build

Run the following only on an approved **new and dedicated** Ubuntu ARM64 VM. Pin the source to the reviewed Git commit. Install Docker Engine and the Compose and Buildx plugins from the [Docker Ubuntu installation instructions](https://docs.docker.com/engine/install/ubuntu/). Use an encrypted home-region data volume with a persistent mount. Configure the fresh Docker daemon's `data-root` as `/srv/perfeval-docker` and set its systemd service's `RequiresMountsFor=/srv/perfeval-docker`. Keep the volume mounted at boot by UUID. Confirm freshness, mount identity and filesystem contents before starting any container. An existing daemon or disk needs a separate migration plan.

```sh
test "$(uname -m)" = aarch64
mountpoint -q /srv/perfeval-docker
test "$(docker info --format '{{.DockerRootDir}}')" = /srv/perfeval-docker
docker compose version
docker buildx version

# Run from the reviewed checkout. This command refuses to replace an existing .env.
umask 077
python3 deploy/configure_operator.py --output .env
chmod 600 .env

compose=(docker compose -p performance-evaluator-oci -f compose.yaml -f compose.free-vm.yaml)
"${compose[@]}" config --quiet
"${compose[@]}" build --pull
bash deploy/scan_images.sh
# Review the exact images and security findings before first startup.
"${compose[@]}" up -d --wait --wait-timeout 180
curl --fail --silent http://127.0.0.1:5173/api/v1/health
"${compose[@]}" exec -T backend k6 version
```

Use the operator generator's one-time token in the private UI. Keep the SHA-256 verifier and expiry on the VM. For the initial demo profile, retain the default workload, execution timeout, artifact quota and private demo-port settings. The optional override caps nominal service CPU quotas to 1.55 cores for demo mode and 1.80 with the optional gateway. Existing container memory caps total 2,176 MiB for demo mode and 2,368 MiB with the gateway. Treat these as caps, not expected consumption. Reserve host headroom and measure native CPU throttling, memory, process count, k6 dropped iterations and timing, gateway accounting, and disk growth during authorized controlled acceptance. If the runner is constrained, report it separately from target latency or throughput. Avoid simultaneous native Docker builds and measurements.

In the local Linux AMD64 test of this profile, four services used about 178 MiB at idle and peaked at 212 MiB across the sampled verification intervals. The 5-VU, 5-second canonical local workload completed 125 requests with zero errors and p95 of 3.30 ms. Raw k6 output, the API and SQLite agreed. The restore drill recovered one run and verified its raw artifact. These measurements are a small local sample and do not predict native A1 throughput or soak stability.

Run Linux ARM builds on Docker Desktop for compatibility with `docker buildx build --platform linux/arm64 --load -f <Dockerfile> -t <audit-only-tag> .`. Build `backend/Dockerfile`, `demo-api/Dockerfile` and `performance-evaluator-frontend/app/Dockerfile`. Python 3.12, Node 24.11.1 and Nginx remain digest-pinned. Python/FastAPI/gateway dependencies use the existing constraints file. SQLite is supplied by Python. The k6 archive is selected by `TARGETARCH` and checked against the pinned Grafana digest. Trivy selects the upstream Linux amd64 or ARM64 bundle and checks its digest before extraction. The existing Windows amd64 CI gate is unchanged. The npm lockfile and native dependencies are resolved by `npm ci`. ARM emulation is a compatibility check. Run the native timing and security gates on the approved VM before acceptance.

All three ARM64 images built. The emulated stack reached healthy status and ran k6 v2.4.0 for 5 VUs over 5 seconds against the isolated demo. Run `fe4918c416a141598e74cac6f9cb423a` completed 108 requests with zero errors and matched raw k6, API and SQLite values. The snapshot verifier restored one run and verified its artifact. The disposable emulation retry allowed longer health checks and temporarily raised the gateway CPU quota for slow startup. These changes were limited to the test harness. The emulated p95 of 85.88 ms is unsuitable for sizing the A1 VM or comparing target performance.

## Private connectivity and configuration

1. Allow SSH only from the owner's address during bootstrap. Keep no public admission rules for ports 80, 443, 5173, 5175, 8000 or 8090. Keep the Compose frontend bound to host loopback and the worker and gateway on their internal paths.
2. After owner approval, enroll the VM and client in the personal tailnet, enable HTTPS certificates, and restrict the node and port 443 to the operator. Run `sudo tailscale serve --bg http://127.0.0.1:5173` and check `tailscale serve status`. Confirm the operator page works on the printed private HTTPS URL, an anonymous API request receives 401, and a non-tailnet client cannot reach the service. Leave Funnel disabled. The existing Compose frontend proxies the API within the stack as the same origin.
3. Optional portfolio deployment after approval uses the Vercel Hobby Vite settings in [the frontend configuration](../performance-evaluator-frontend/app/vercel.json) and the automatic `vercel.app` subdomain. The working application URL is the private tailnet URL. For a connected Vercel frontend, a separately reviewed HTTPS API transport and end-to-end authentication check are still required. Do not put a public external rewrite in front of a private API to simulate connectivity.
4. Public TLS can use Let's Encrypt with an owned DNS name, or a short-lived IP certificate with supported automated validation. It requires public ingress review and native acceptance. The private `ts.net` TLS path needs neither a purchased DNS name nor a publicly bound API. [Let's Encrypt IP certificates](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability)

| Scope | Variables and decisions |
| --- | --- |
| Operator, backend and storage | `PERF_OPERATOR_TOKEN_SHA256`, `PERF_OPERATOR_TOKEN_EXPIRES_AT`, `DATABASE_URL`, `ARTIFACTS_DIR`, `CORS_ALLOWED_ORIGINS`, `PERF_LOCAL_TARGET_PORTS`, `TARGET_SSRF_POLICY`, `MAX_VUS`, `MAX_DURATION_S`, `K6_EXECUTION_TIMEOUT_S`, `PERF_ARTIFACT_MAX_BYTES`, `PERF_ARTIFACT_MIN_FREE_BYTES`. Keep existing authenticated and local-only defaults. Same-origin Serve needs no CORS expansion. |
| Gateway, after separate approval | Default off on OCI. Keep `PERF_EXTERNAL_ISOLATED_PROFILE=0` on internet-connected deployments. Require approved entries in `PERF_EXTERNAL_PINS` and server-only `PERF_EXTERNAL_EGRESS_KEY` and `PERF_EXTERNAL_GATEWAY_URL`. Recheck public IP peers and allowed GET paths. Current public baseline limits still apply. |
| Optional hosted AI | `LLM_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free`, `LLM_BASE_URL=https://openrouter.ai/api/v1`, `LLM_API_KEY`, `LLM_TIMEOUT_S`, `LLM_ANALYSIS_TIMEOUT_S`, `LLM_ANALYSIS_MAX_TOKENS`. Base Compose intentionally clears the key and blocks worker internet access. Leave AI off until an explicitly allowed AI-only backend egress route has been verified. Do not join the worker/k6 network to the internet or share the key with the gateway to enable it. |
| Frontend | `VITE_API_BASE_URL` is public configuration. The private Docker build uses an empty value for same-origin requests. Frontend builds receive no operator, gateway, database or provider credentials. |
| Off-host backup | `OCI_BACKUP_BUCKET`, `AGE_RECIPIENT`. Use a private Standard bucket and a least-privilege upload identity. Store the restore identity and decryption key off the VM. |

## Backup and restore

Take a consistent application snapshot after quiescing the worker and verifying no active run or campaign. Use the built-in verifier before exporting. An encrypted off-host copy survives instance loss. Keep an independently recoverable encrypted copy off the OCI tenancy as well, since suspension can affect the bucket. Container volume backups alone are insufficient.

```sh
stamp=$(date -u +%Y%m%dT%H%M%SZ)
"${compose[@]}" stop backend
"${compose[@]}" run --rm --no-deps --entrypoint python backend scripts/local_snapshot.py backup /data/performance-evaluator.sqlite3 /artifacts "/backups/$stamp"
"${compose[@]}" run --rm --no-deps --entrypoint python backend -m scripts.verify_snapshot_restore "/backups/$stamp"
mkdir -p "backup-export/$stamp"
"${compose[@]}" cp "backend:/backups/$stamp/." "backup-export/$stamp/"
"${compose[@]}" start backend
set -o pipefail
tar -C backup-export -czf - "$stamp" | age -r "$AGE_RECIPIENT" -o "perfeval-$stamp.tgz.age"
sha256sum "perfeval-$stamp.tgz.age" > "perfeval-$stamp.tgz.age.sha256"
oci os object put --bucket-name "$OCI_BACKUP_BUCKET" --file "perfeval-$stamp.tgz.age"
oci os object put --bucket-name "$OCI_BACKUP_BUCKET" --file "perfeval-$stamp.tgz.age.sha256"
```

Keep the aggregate archive size under 10 GB with room for a new archive and the tenant's other stored data. Keep at least two verified generations, with cap and pruning decisions based on measured byte totals. Re-download from the private bucket using an approved restore identity, verify SHA-256, decrypt with the offline age identity, and import the snapshot into a new restore destination using [the restore runbook](OPERATIONS_RUNBOOK.md#backup-schedule-and-restore-drill). Verify SQLite integrity and raw artifact hashes before accepting the restored deployment. Restore to separate volumes first. Save the exact Git revision, image identifiers and nonsecret deployment configuration off-host. Reissue runtime credentials on a replacement VM. The off-host OCI upload and download remain acceptance checks after account and bucket approval.

## Alternatives and owner acceptance

- Google Cloud's ongoing Free Tier has an e2-micro only in listed US regions, 30 GB of standard disk, and 1 GB/month of outgoing transfer. The VM is small for the current Compose resource envelope and standard VM public IPv4 gets only one free hour per month per account. This is not an equivalent always-on IPv4 runner at ₹0. [Free Tier](https://docs.cloud.google.com/free/docs/free-cloud-features#compute) · [IPv4 pricing](https://cloud.google.com/vpc/network-pricing#ipaddress)
- AWS new-account EC2 credits and the free account plan expire. Azure for Students supplies renewable credits while eligible, with a 12-month entitlement. Neither is a permanent free equivalent for this runner. No other suitable always-on free VM is verified. [AWS](https://aws.amazon.com/free/free-tier-faqs/) · [Azure for Students](https://learn.microsoft.com/azure/education-hub/about-azure-for-students)
- If OCI capacity or policy blocks hosting, keep the working local Docker deployment and use private Serve for scheduled student demonstrations when approved. Static frontend hosting alone is insufficient.

Before deployment, the owner confirms an eligible single OCI tenancy and home region, completes personal verification, approves account without upgrades, confirms eligible A1 capacity and block volume, approves the source revision and private access, and sets up the private bucket and off-host recovery key. Confirm hosted and repository publication separately. Only after accepting the private demo pipeline and security findings should the owner request provider and target approval for any external run.

| Native cloud acceptance check | Required evidence |
| --- | --- |
| Cost and allocation | Eligible resources in home region, zero paid products, recurring cost review of actual usage. |
| Native runtime | `aarch64`, pinned image verification, k6 version, same-origin browser sign-in, authenticated demo execution and raw/API/SQLite consistency. |
| Secure access | Anonymous denial, private ingress, exact approval and replay rejection, cancellation and restart recovery, no reachable gateway from client devices. |
| Backup | Verified encrypted upload, download, offline copy and restoration into a fresh volume with matching artifact hashes. |
| External workload | Provider authorization, exact target and pin, conservative approved plan. Expanded administrator-authorized public stress, soak and adaptive policies remain outside current execution support. |
| Security disposition | ARM64 Trivy 0.77.0 scan found no critical findings and no high findings with a listed fix. The backend and demo each retain 47 high findings without a listed fix. The frontend has one medium and no high findings. Review these findings and rescan the exact OCI images before approval. |
| Optional live AI | Approved narrow AI egress, model at zero catalog price, actual structured response and evidence validation, and deterministic fallback with the provider unavailable. |
