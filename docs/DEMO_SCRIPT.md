# Reproducible demonstration script

This is a real local demonstration against the enrolled demo API. Use a
Docker-capable host, low workload settings, and no external targets.

## 1. Start and authenticate

From the repository root:

```powershell
$operatorToken = python deploy/configure_operator.py --output .env
docker compose config --quiet
docker compose build --pull
docker compose up --detach --wait --wait-timeout 180
```

Open `http://127.0.0.1:5173`, sign in with the one-time token, and clear it
from clipboard and shell state. In another terminal verify health:

```powershell
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
docker compose ps
```

## 2. Compile, inspect, and approve

In the UI, choose the structured baseline workflow for the enrolled demo,
select `/products`, 2 VUs, 10 seconds, and a 100 ms p95 threshold. Inspect the
compiled TestPlan. Submit its approval through the UI and confirm the API
returns an approval for the displayed exact configuration. A changed plan
requires a new approval.

## 3. Execute healthy and degraded tests

Run and save the baseline healthy fixture result. Select the documented
`db_latency` fixture condition with the same workload, compile and approve
again, and execute it. The recorded Phase 5A container run saw 100 requests,
9.9997 average requests/s, 1.368 ms p95 for healthy (PASS), and 56 requests,
5.5995 average requests/s, 168.813 ms p95 for `db_latency` (FAIL at 100 ms).
Use those figures as historical expected evidence, not as a promise that a
new run will match exactly.

## 4. Compare and analyze

Open the two saved runs and request a comparison. Confirm the result uses the
deterministic regression policy and cites the compared metric evidence. Open
the analysis view; with no provider credentials it should identify
deterministic analysis mode. Unsupported numeric or endpoint claims should
not be presented as observed.

## 5. Run and cancel a bounded campaign

Use the adaptive campaign flow with the canonical demo, low VU ceiling, and
small experiment/time budgets. Inspect the frozen configuration and approve
it. Observe candidate history and the bracket as it forms. Start a second
campaign request to demonstrate duplicate protection. Cancel a running
campaign and verify it stops without launching further candidates.

Historical evidence for a 150 ms p95 threshold observed 3 configured VUs
passing and 4 failing, with midpoint refinement. This fixture result is not
the app's true capacity.

## 6. Restart and retrieve

Restart only the API container, then re-open the run, comparison, analysis,
and campaign history:

```powershell
docker compose restart backend
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
```

Verify raw artifacts remain available. For an actual backup/restore drill,
follow the [deployment guide](DEPLOYMENT_GUIDE.md) and [runbook](OPERATIONS_RUNBOOK.md).

## 7. Shutdown

```powershell
docker compose stop
```

Keep named volumes if the history is needed. Do not use `docker compose down
--volumes` on data that must be retained. Live natural-language AI is not part
of this demonstration because provider credentials are intentionally absent.
