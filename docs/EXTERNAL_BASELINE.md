# Authorized external HTTPS baselines

The external baseline is opt-in. Use it only against a staging origin whose
owner and hosting provider authorize the exact read-only workload. Keep the
existing default Compose application and its data intact.

## Authorization and isolation

Two independently checked scopes are required. The signed-in local operator
records an authorization reference and literal GET paths in **External
Targets**. The administrator configures a canonical HTTPS origin, a reviewed
public IPv4 address on port 443, and explicit literal GET paths in the
gateway policy. The executable paths are the intersection. Catalog
registration and preview send no traffic.

The candidate overlay keeps the backend and k6 on internal networks. A
separate gateway has the egress interface. It verifies its service credential
and the exact policy identifier, path and method. The gateway dials a
configured numeric address and verifies both the peer address and the
origin's TLS certificate. It never resolves caller-supplied DNS, follows
redirects, or forwards client credentials or upstream headers. An
administrator-reviewed pin change invalidates pending approval bindings and
gateway routes. Use new approvals after a pin or catalog revision.

Each administrator pin entry also requires `expires_at`, a future Unix time in
seconds. For example, the locally stored policy shape is
`{"https://staging.example":{"address":"<reviewed-public-IPv4>","paths":["/health"],"expires_at":<approved-expiry>}}`.
The backend and gateway reject an expired or missing expiry; the gateway checks
before connecting and immediately before sending the GET after TLS setup.
An expired entry disables only its own origin. Missing or malformed expiry
values invalidate the configuration. Load the policy only when the approved
window opens and set the expiry to its end. Allow time for responses to drain. Renewal requires an updated administrator
policy and fresh workload approval. Existing pin files without `expires_at`
must be reviewed and updated before external execution resumes.

IPv6, plain HTTP, custom ports, target authentication, query strings and
state-changing requests are outside this profile. The gateway permits one
forwarding slot across discovery and execution. The slot holder may wait up
to one second for the cooldown. Other concurrent requests are rejected
without queuing. A disconnect during the wait prevents dialing. After
dispatch, an interrupted client leaves the slot reserved until bounded
upstream I/O finishes. Gateway rejection or transport failure is an
execution error. An upstream HTTP 503 remains a measured application error.
k6 runs one fixed-load VU for at most
five seconds with one second of pacing between iterations. Discovery sends
one explicit GET to an approved path. If the approved path is
`/openapi.json`, a bounded response can be classified as specification
metadata. Imported or returned endpoints require separate enrollment.

## Windows candidate deployment

Use a fresh candidate checkout and the trusted Docker Desktop Linux engine.
Save the independently approved pin policy as a local JSON file outside the
repository. Its shape maps an origin to an object with `address` and
`paths`. Use only a verified public address allocated to the approved
staging origin. Do not copy any test fixture pin into live configuration.

```powershell
if (Test-Path .env) { throw 'Use a new candidate checkout, or review its existing .env' }
$env:PERF_EXTERNAL_PINS = Get-Content -LiteralPath (Read-Host 'Reviewed pin policy JSON path') -Raw
$env:PERF_EXTERNAL_EGRESS_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
$operatorToken = python deploy/configure_operator.py --output .env
Set-Clipboard -Value $operatorToken
Remove-Variable operatorToken
docker compose -p phase8-owner-staging -f compose.yaml -f compose.external.yaml config --quiet
docker compose -p phase8-owner-staging -f compose.yaml -f compose.external.yaml build
docker compose -p phase8-owner-staging -f compose.yaml -f compose.external.yaml up --detach --wait --wait-timeout 120
```

Sign in at `http://127.0.0.1:5175` using the temporary operator token, then
clear it from the clipboard. The candidate has separate image tags, volumes
and a distinct loopback port. Keep the terminal for subsequent Compose
commands so it retains the gateway configuration. Avoid printing interpolated
Compose configuration because it contains the gateway credential. Stop only
the candidate with
`docker compose -p phase8-owner-staging -f compose.yaml -f compose.external.yaml stop`.

## Operator workflow

1. Confirm the staging owner and hosting provider allow the intended time
   window and workload. If a deployment access control or CAPTCHA appears,
   use a separately approved staging deployment and access mechanism.
2. Register the HTTPS origin and the exact authorized GET paths. Review which
   paths the administrator policy enables. For an ordinary page, use its
   exact path. Only send a live discovery GET after confirming authorization.
3. Make a manual baseline plan with one VU and at most five seconds. Select
   one or more enrolled GET paths and provide positive weights for a path
   mix. Weights are relative. Small samples may not exercise every path or
   reflect the requested ratio. If a provider is configured, **Interpret and
   preview** also accepts a mission and constrains it to the selected target's
   enrolled paths. Interpretation creates no approval or traffic to the
   target. Keep credentials and authorization details out of mission text.
   Review the displayed origin, paths, duration and thresholds. Click
   **Approve exact workload**, then **Execute approved workload**.
4. Verify the run in History, inspect `results.json`, and compare runs only
   when their measurement and gateway policy evidence is compatible.
   Deterministic analysis remains available without an AI provider.

k6 measures HTTP timing from the executor through the gateway. This includes
any remaining gateway cooldown, connection and TLS setup, and upstream
response time. New external k6 summaries also contain these gateway-owned
measurements for completed upstream responses, including HTTP errors:

| Raw metric | Measurement boundary |
| --- | --- |
| `gateway_pacing_ms` | Wall time spent in the forwarding slot before dispatch to satisfy the cooldown. Zero when there is no cooldown. |
| `upstream_connect_tls_ms` | Wall time for the pinned TCP connection, connected-peer check and TLS handshake. |
| `upstream_response_ms` | Wall time from TLS establishment through sending the GET and reading the complete bounded response. Includes upstream networking and processing. |
| `gateway_busy_rejections` | Count of observed 599 replies emitted because the forwarding slot was occupied. Absent when no such response was observed. |

Origin-supplied timing headers are discarded. Phase timings come from the
gateway's monotonic clock. They describe separate portions of the request and
must not be subtracted from k6 percentiles to estimate server processing time.
There is no separate admission queue, and client or worker scheduling delays
are not published as standalone measurements. Actual application concurrency
requires fixture or target-side instrumentation. The gateway imposes a
ceiling of one request start per second, with zero concurrent upstream
requests beyond the slot holder. This ceiling measures gateway policy.
The single-slot profile supports baselines only. A new request-policy
version prevents older measurements with different pacing behavior from
being treated as directly comparable.

The isolated gateway additionally requires `PERF_EXTERNAL_ISOLATED_PROFILE=1`
and a Linux namespace with directly attached routes only. Set the same
`PERF_EXTERNAL_ISOLATED_POLICIES` JSON map on the backend and gateway.
Each key is an enrolled `.example` origin and each value declares the
administrator-pinned `address`, `max_duration_s` (1–15), and
`starts_per_second` (1–10). The pin and approved GET paths are configured
independently. The existing isolated TLS fixture profile remains the
default when the map is absent. The public baseline remains at five
seconds and one slot. Leave the isolated profile off in the public-target
candidate.

An isolated campaign approval freezes the catalog revision, destination,
paths, policy, thresholds, time limit and both request ceilings. Its
aggregate limit is enforced by the frozen number of probes and the
gateway's independent per-probe budget. Isolated probes run for two to
five seconds with at most two experiments and two VUs. A policy change
invalidates the approval. Gateway-limited or insufficiently measured
probes cannot establish a passing or failing bracket.

Isolated leases allow bounded response drain on termination. The
`gateway-accounting.json` artifact records dispatches, complete upstream
responses, transport failures, policy rejections and pending requests.
The raw k6 summary separately records completed HTTP samples and
application HTTP status codes. Only an upstream observer can establish
when a request arrived at the application. A completed isolated run
requires matching dispatch, upstream response and k6 sample counts.

External baselines run with the same isolated k6 subprocess controls as
controlled campaigns. k6 ignores ambient proxy and k6 settings, uses a
clean configuration, and has an execution timeout of the configured
duration plus eight seconds or the lower operator-configured timeout.
Gateway policy and pacing are bound into approval validation.

Completed run details show the gateway timings when the stored execution
manifest identifies the supported gateway policy and the raw summary
matches its recorded SHA-256. Missing or mismatched artifacts leave
gateway measurements unavailable while preserving the stored result.

The UCIF candidate starts with an empty pin policy. For the first staging
acceptance, confirm Vercel approval for the exact hostname, source, schedule,
and rate, then confirm `GET /` is read-only on that deployment. After
authorization, review the public A record against the hosting configuration
before adding its IPv4 address and literal path to the candidate policy.
Use a one-VU, five-second plan and approve the rendered plan before
executing. If deployment protection denies access, record the observed
status and use a separately authorized staging deployment. See the
[Vercel load-testing policy](https://vercel.com/kb/guide/what-s-vercel-s-policy-regarding-load-testing-deployments).

## Requirements for capacity measurements

Establish upstream concurrency first on an isolated fixture with a known
capacity and observed in-flight counts. Any broader staging profile would
need independently reviewed per-target ceilings, an overall request budget,
and bounded resource admission. Preserve the origin, pin, TLS and path
checks. Capture gateway admission and upstream timing independently. Treat
gateway saturation as a measurement limitation and stop the experiment at
that boundary. Keep the current single-slot profile for external baselines.

## Controlled verification

With k6 and OpenSSL available, run `python -m pytest -q tests/test_external_execution.py`
from `backend`. Set `K6_BINARY` and, if OpenSSL is outside PATH,
`PERF_TEST_OPENSSL` to their executable paths. The integration test creates
a temporary TLS server and routes the numeric pin inside the test fixture
only. It verifies the real gateway transport, stale approval rejection,
measured k6 output, preserved target identity and artifact hash, and
redirect rejection. It makes no public requests.

The same suite verifies the loopback capacity fixture with two fixed k6
requests. Its server-side arrival barrier proves the requests overlapped
before returning one healthy response and one capacity-limited HTTP 503.
This direct fixture check validates the observer. The pinned gateway
integration still verifies one upstream request in flight.

A separate pytest-only gateway test submits an exact two-VU, one-second
plan through the approval API and runs it through the canonical k6 engine.
The test substitutes a fixture validator and forwarding policy for this
single plan. It reuses the gateway's authentication, destination validation,
pinned TLS transport and timing response. The fixture policy permits two
starts with at least 100 ms between them and verifies that a third request
is refused. The gateway and HTTPS fixture each observe peak concurrency
independently. The fixture policy is only available inside pytest. The
deployable gateway remains on its single-slot baseline policy.

The Playwright case tagged `external gateway fixture` requires a dedicated
Compose TLS fixture and `PERF_BROWSER_EXTERNAL_FIXTURE=1`. For the Windows
verification, both gateway networks were internal and the pinned address
was assigned to the local TLS fixture. The test used the existing
`PERF_BROWSER_APP_URL` and `PERF_BROWSER_TEST_TOKEN` settings. It verified
manual plan review, separate approval and execution, measured results,
and history after reload. Use these test settings only in a disposable
fixture project.
