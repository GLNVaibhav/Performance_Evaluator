# Private laptop deployment

Stable stays on `127.0.0.1:5173`. Candidate stays on `127.0.0.1:5175`. Tailscale Serve terminates private HTTPS on tailnet port 8443 and forwards to candidate Nginx. The browser uses one origin for React and FastAPI. Protected routes retain the application operator check. Only Nginx is published on host loopback. The worker, gateway, demo, SQLite and artifact volumes stay internal.

Use a Personal tailnet restricted to approved operator devices. Enable HTTPS when Tailscale prompts and leave Funnel disabled. From an Administrator PowerShell 7 session in the verified checkout:

```powershell
docker compose ls
Invoke-RestMethod http://127.0.0.1:5175/api/v1/health
./deploy/private-serve.ps1 -Action Start
./deploy/private-serve.ps1 -Action Status
./deploy/private-serve.ps1 -Action Stop
```

Start checks candidate health before opening the route. Status checks HTTPS frontend loading and anonymous API rejection. Stop removes only the matching listener. It leaves both Compose stacks and their volumes running. Check from a second approved tailnet device and sign in with the short-lived application operator token. Keep the private URL and token out of public screenshots, source and build settings. [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)

Start Docker Desktop manually and confirm Linux containers with `docker info --format '{{.OSType}}'`. If the candidate is stopped, run `docker compose start` with its original project name, env file and override arguments. To close a demo, stop Serve first and let runs finish or cancel them through the application. If the candidate must stop, use `docker compose stop` with its original arguments once idle. Keep named volumes. After a restart, verify the port and route again. Windows sleep, shutdown, network loss and Docker Desktop outages make the service unavailable. This setup changes no Windows power, startup or firewall policy and provides no uptime guarantee.

## Demonstration and recovery

Check the private HTTPS page and confirm anonymous catalog requests receive 401. Sign in, view the catalog, compile a read-only controlled workload, approve its exact plan, and inspect the measured result, run history and artifact access. Use an independently isolated fixture project for stress, short soak and adaptive acceptance. No policy expansion is required for a portfolio demonstration. Watch `docker stats --no-stream`, gateway accounting and artifact capacity. Runner resource limits are separate from target measurements.

Base Compose disables provider credentials and isolates the worker network. The optional `compose.ai.yaml` overlay adds a private authenticated relay with its own internet bridge and no published port. Only the relay can send AI traffic to OpenRouter's fixed HTTPS chat completion endpoint. The worker and k6 retain their existing networks. The relay limits concurrent requests, token count, response size and time. Set `LLM_RELAY_TOKEN` to a separate, random, deployment-local token and set `AI_RELAY_IMAGE` to the verified backend image containing the relay. The default `LLM_MODEL` is `nvidia/nemotron-3-ultra-550b-a55b:free`. Apply the overlay to the candidate project and start only its relay and backend services.

The masked local launcher streams the provider key to the relay's UID-restricted tmpfs. The key needs to be reentered whenever the relay restarts. Keep the OpenRouter key out of Compose environment variables, Git, and the browser. Manual planning and explicitly labeled deterministic analysis remain available if the key is absent or the provider fails.

For backups, close private ingress and quiesce the worker. Use the project’s existing SQLite and artifact snapshot and restore checker with a fresh snapshot name. Restore into a separate destination and check raw artifact hashes before opening it. Encrypt an off-device copy using the age and checksum procedure below and keep the restore identity separate. [Snapshot and restore runbook](OPERATIONS_RUNBOOK.md#backup-schedule-and-restore-drill) · [Encryption workflow](ZERO_COST_DEPLOYMENT.md#backup-and-restore)

## Security disposition

Trivy 0.77.0 found zero critical and zero fixable high findings in the audited AMD64 and ARM64 images. Each Python image retains 47 high OS-package findings without a listed fix. Package presence establishes risk, with runtime reachability unverified. Non-root users, dropped capabilities, read-only roots, resource limits, private ingress and operator authentication reduce exposure. The remaining findings require review for any broader operator exposure. The static portfolio has no operator or execution endpoint.

The external registry, approval, lease and gateway remain hosting-independent. The public profile permits the conservative HTTPS baseline only. Administrator-authorized public stress, soak and adaptive work needs a versioned target policy, expiry, workload and aggregate ceilings bound into approval, lease enforcement and isolated validation. Current expanded workloads are fixture-only. [External capability status](EXTERNAL_CAPABILITY_STATUS.md)

A future Linux host uses the same Compose architecture. Restore a verified encrypted data snapshot and issue new runtime credentials on the new host. [ARM64 and zero-cost deployment runbook](ZERO_COST_DEPLOYMENT.md)
