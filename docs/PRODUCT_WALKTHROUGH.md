# Performance Evaluator candidate walkthrough

Use a private, single-operator workstation. Only the included synthetic demo is authorized for this walkthrough. A registered external target has a separate approval process.

## Start a clean local demo

Use Python 3 to create the operator verifier and Docker Compose v2.20+ with Linux containers for the pinned application stack. From the repository root in Bash or zsh, with no existing .env file, run

```sh
python3 deploy/configure_operator.py --output .env
docker compose config --quiet
docker compose build --pull
docker compose up -d --wait --wait-timeout 180
docker compose ps
curl -fsS http://127.0.0.1:5173/api/v1/health
```

Keep the printed operator token private. Sign in at http://127.0.0.1:5173. The verifier expires after eight hours by default. The script refuses to replace an existing file. Use the [deployment guide](DEPLOYMENT_GUIDE.md) for an existing installation. Never paste the token into a mission or issue.

The frontend proxies requests to FastAPI. On startup the single worker initializes file-backed SQLite and reconciles interrupted work. The worker runs k6 within the demo network namespace. Only the UI port is published. The demo URL in the approval form is relative to the worker's network. Use `docker compose stop` to preserve history and the named artifact volumes.

## Follow one run

1. In **Mission Control**, choose **Discover demo endpoints**, then **/products**. The choices come from the intersection of the enrolled OpenAPI document and the planning catalog. Selecting a new path replaces both starter drafts.
2. For the offline demonstration expand **Manual structured intent (no AI)** and choose **Compile structured intent**. For the optional live demonstration configure the relay below and use **Initialize evaluation** with the generated objective instead. A populated prompt alone provides no proof of AI interpretation.
3. Review the compiled plan. For this demo require baseline, 5 virtual users, 5 seconds, only /products, p95 at 1000 ms and error fraction 0.01 (1%). **Edit structured intent** returns the inputs for another compilation. Stop if the plan or target differs from your authorization.
4. Confirm the demo URL http://127.0.0.1:8080 and choose **Approve & execute** once. The server rechecks the target and policies and binds approval to this workload. No model can issue approval.
5. Keep the run URL. The page polls the persisted status. QUEUED and RUNNING describe execution. After COMPLETED inspect the separate PASS or FAIL threshold verdict, requests, throughput in requests per second, latency in milliseconds and error percentage. Cancellation and execution errors have no threshold verdict. The API supplies final metrics, without a live samples stream.
6. Choose **Generate deterministic analysis** and expand **Inspect evidence**. Save the analysis ID. With the relay configured, **Request provider analysis** is a separate action. Check mode, validation and any fallback reason before attributing findings to AI.
7. Open **Run History**, reopen the same ID and load the saved analysis ID. **Compare this baseline** preselects the run if it is among the last 100 records. Choose a second compatible completed run for a comparison. **Boundary Search** manages separately approved adaptive campaigns. **Architecture** explains the execution boundary.

## Configuration and optional OpenRouter

| Setting | Purpose |
| --- | --- |
| PERF_OPERATOR_TOKEN_SHA256, PERF_OPERATOR_TOKEN_EXPIRES_AT | Generated verifier and Unix deadline |
| MAX_VUS, MAX_DURATION_S, K6_EXECUTION_TIMEOUT_S | Default Compose ceilings of 10 users and 15 seconds, with a 30 second process timeout |
| DATABASE_URL, ARTIFACTS_DIR | SQLite under /data and raw evidence under /artifacts |
| PERF_LOCAL_TARGET_PORTS, CORS_ALLOWED_ORIGINS | Keep the enrolled demo port and loopback UI origin |
| LLM_RELAY_TOKEN, LLM_MODEL | Private relay authorization and optional OpenRouter model selection |

Base Compose intentionally disables AI. For a private provider demonstration use the existing [relay](PRIVATE_LAPTOP_DEPLOYMENT.md). After building the base stack, keep the same shell for overlay operations. The following command prompts without echo and writes the key only to relay tmpfs.

```sh
export LLM_RELAY_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
docker compose -f compose.yaml -f compose.ai.yaml up -d --wait
python3 -c 'import getpass,subprocess; subprocess.run(["docker","compose","-f","compose.yaml","-f","compose.ai.yaml","exec","-T","ai-egress","sh","-c","umask 077 && cat > /run/ai-secrets/openrouter_key"], input=getpass.getpass("OpenRouter key: ").encode(), check=True)'
```

Re-enter the provider key after relay restart. Configuration status alone does not confirm provider availability. Keep provider keys out of environment files, logs and the browser. Use only synthetic objectives and evidence approved for provider processing.

## Troubleshooting and limits

- If sign-in fails, check health and verifier expiry. If discovery fails, check demo health and the supported catalog. Never broaden enrollment to bypass a rejection.
- If interpretation fails, use **New mission** and the manual path. After an ambiguous submission error check history before retrying.
- If a run fails, inspect its reported error and storage bounds before rerunning. A threshold breach is a measured outcome.
- External registration alone grants no traffic rights. [Remote staging](EXTERNAL_BASELINE.md) remains pending. Supply written authorization, exact HTTPS origin, reviewed public IPv4, allowed GET paths, UTC test window and Unix expiry, allowed load and stop conditions, trusted certificate, operator access and isolated gateway connectivity. Do not use the demo procedure for external traffic.
- Arbitrary bodies, writes, authenticated application journeys, chained requests and public multi-tenant operation are outside this candidate.

## Repeat the browser evidence check

With a clean isolated base stack running, use the operator token through a private shell variable. From performance-evaluator-frontend/app run

```sh
npm ci
npx playwright install chromium --only-shell
PERF_BROWSER_TEST_TOKEN="$operatorToken" npx playwright test tests/compose.spec.ts
```

The test submits one real five-second demo workload. It saves screenshots and measured.json under test-results/compose. The hosted container workflow also runs controlled degradation, restoration and isolation checks in its own disposable environment. Never run the operational verification against a shared installation.
