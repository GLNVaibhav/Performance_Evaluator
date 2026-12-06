# Owner-only live AI verification

Live verification is BLOCKED until an owner authorizes and executes real provider requests. Use the separately documented native loopback backend. The isolated Compose deployment intentionally disables the provider key and blocks external egress. Keep those isolation settings in place.

1. Supply a fresh, least-privilege provider key to the backend process through a trusted local secret mechanism. Configure `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, and a conservative `LLM_TIMEOUT_S`. Use the provider's reviewed HTTPS endpoint. Keep the key out of source, browser configuration, shell history, screenshots and chat.
2. Sign in as the local operator. Submit a simple interpretation request such as “Run two users for five seconds against /products and require p95 below 100 ms.” Confirm that the structured intent stays within the known endpoint set. Compile the result and inspect the plan. Keep approval separate from interpretation.
3. Check missing or malformed fields and unsupported endpoint requests with controlled inputs. Confirm that invalid provider output is rejected, that network, timeout and rate-limit failures produce sanitized errors or an honestly labeled fallback, and that no workload launches from interpretation.
4. Run an authorized local demo experiment after reviewing its plan. Request provider analysis against that run or a compatible comparison. Confirm the validated provider mode and check cited evidence values and units. Invalid or unsupported claims must yield a deterministic fallback or a rejection. Keep provider response bodies out of shared evidence.
5. Stop the backend, remove the key and provider settings from the session and secret store as appropriate, then restart with provider access disabled. Record only sanitized results and timestamps.

The interpreter schema, analyzer timeout and response limits, error sanitization, evidence registry, and execution separation can be audited with deterministic tests. These checks cannot establish a provider's live availability, plan allowance or free-text accuracy.
