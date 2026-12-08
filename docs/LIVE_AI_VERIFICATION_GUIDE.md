# Owner-only live AI verification

Live verification is BLOCKED until an owner authorizes and executes real provider requests. Use the separately documented native loopback backend. The isolated Compose deployment intentionally disables the provider key and blocks external egress. Keep those isolation settings in place.

1. Supply a fresh, least-privilege provider key to the backend process through a trusted local secret mechanism. Configure `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, and a conservative `LLM_TIMEOUT_S`. Use the provider's reviewed HTTPS endpoint. Keep the key out of source, browser configuration, shell history, screenshots and chat.
2. Sign in as the local operator. Submit a simple interpretation request such as “Run two users for five seconds against /products and require p95 below 100 ms.” Confirm that the structured intent stays within the known endpoint set. Compile the result and inspect the plan. Keep approval separate from interpretation.
3. Check missing or malformed fields and unsupported endpoint requests with controlled inputs. Confirm that invalid provider output is rejected, that network, timeout and rate-limit failures produce sanitized errors or an honestly labeled fallback, and that no workload launches from interpretation.
4. Run an authorized local demo experiment after reviewing its plan. Request provider analysis against that run or a compatible comparison. Confirm the validated provider mode and check cited evidence values and units. Invalid or unsupported claims must yield a deterministic fallback or a rejection. Keep provider response bodies out of shared evidence.
5. Stop the backend, remove the key and provider settings from the session and secret store as appropriate, then restart with provider access disabled. Record only sanitized results and timestamps.

## Windows native process configuration

For external acceptance, enroll the isolated fixture's literal GET paths
on the native loopback app. Use a one-user, five-second baseline mission
that names an enrolled path. Review the interpretation and compiled plan
without executing it from the provider-enabled process. Repeat with an
underspecified mission and an unsupported objective. Restore a verified
isolated Docker snapshot into a separate native database and artifact
directory, then request analysis of its completed measured run. Check
the analysis mode, claim references, values and units. Any subsequent
manual execution stays in the isolated Docker project.

In PowerShell 7, open a dedicated backend terminal. Use the commands below
before launching Uvicorn as documented in [local startup](LOCAL_STARTUP.md).
These variables apply to that terminal and its children. The existing
operator configuration remains separate.

```powershell
$env:LLM_BASE_URL = Read-Host 'Approved OpenAI-compatible HTTPS base URL (including API prefix)'
$env:LLM_MODEL = Read-Host 'Approved model identifier'
$env:LLM_TIMEOUT_S = '15'
$env:LLM_API_KEY = Read-Host -MaskInput 'Fresh provider API key'
```

Use an HTTPS base URL without credentials, query parameters, or fragments.
Restart the backend after changing these values. Close the dedicated terminal
after stopping the backend, or clear the four variables with
`Remove-Item Env:LLM_API_KEY,Env:LLM_BASE_URL,Env:LLM_MODEL,Env:LLM_TIMEOUT_S`.
The k6 runner strips provider variables from its ordinary and campaign
subprocess environments. The frontend configuration indicator reports local
settings only. Submitting an approved test **interpretation request** checks
actual provider access and does not launch k6. The handlers send one bounded
request per action and leave retries to explicit operator action, including
after rate limits or timeouts. No proxy environment or provider redirect is
used by the default clients.

## OpenRouter free-model verification

The supported selector remains `LLM_MODEL`. On December 7, 2026, the
OpenRouter catalog listed the models below at zero prompt and completion
cost with JSON response support. The live checks used the controlled demo
intent and measurements only.

| Model ID | Intent and deterministic compilation | Evidence-backed analysis |
| --- | --- | --- |
| `nvidia/nemotron-3.5-super-vl:free` | Passed | Timed out initially. The retry returned a malformed response and fell back to deterministic analysis. |
| `particle-ai/particle-1:free` | Passed | Timed out and fell back to deterministic analysis. |

Neither result establishes compatibility for provider analysis. The local
deterministic analysis path remains available. Check catalog and availability
again before selecting a free model, and send only data permitted by the
provider's terms. [OpenRouter model catalog](https://openrouter.ai/models?max_price=0)

The interpreter schema, analyzer timeout and response limits, error sanitization, evidence registry, and execution separation can be audited with deterministic tests. These checks cannot establish a provider's live availability, plan allowance or free-text accuracy.
