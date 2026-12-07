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

IPv6, plain HTTP, custom ports, target authentication, query strings and
state-changing requests are outside this profile. The gateway permits one
in-flight request and enforces pacing. k6 runs one fixed-load VU for at most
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
3. Make a manual baseline plan with one VU and at most five seconds. Review
   the displayed origin, path, duration and thresholds. Click **Approve exact
   workload**, then **Execute approved workload** after approval.
4. Verify the run in History, inspect `results.json`, and compare runs only
   when their measurement and gateway policy evidence is compatible.
   Deterministic analysis remains available without an AI provider.

k6 measures HTTP timing from the executor through the gateway. The numbers
include gateway and network overhead. They do not establish browser render
time, infrastructure utilization, exact capacity, or root causes. The
profile does not enable external stress, soak, or adaptive campaigns.

The UCIF candidate has not received discovery or workload traffic. Confirm
its owner authorization and Vercel restrictions before configuring its
origin or approving traffic. The first acceptance is a read-only one-VU
baseline. It does not include a 25-VU test.

## Controlled verification

With k6 and OpenSSL available, run `python -m pytest -q tests/test_external_execution.py`
from `backend`. Set `K6_BINARY` and, if OpenSSL is outside PATH,
`PERF_TEST_OPENSSL` to their executable paths. The integration test creates
a temporary TLS server and routes the numeric pin inside the test fixture
only. It verifies the real gateway transport, stale approval rejection,
measured k6 output, preserved target identity and artifact hash, and
redirect rejection. It makes no public requests.

The Playwright case tagged `external gateway fixture` requires a dedicated
Compose TLS fixture and `PERF_BROWSER_EXTERNAL_FIXTURE=1`. For the Windows
verification, both gateway networks were internal and the pinned address
was assigned to the local TLS fixture. The test used the existing
`PERF_BROWSER_APP_URL` and `PERF_BROWSER_TEST_TOKEN` settings. It verified
manual plan review, separate approval and execution, measured results,
and history after reload. Use these test settings only in a disposable
fixture project.
