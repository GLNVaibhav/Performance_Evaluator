# Unified candidate evidence · 25 December 2026

[Launch and reproduce](../../PRODUCT_WALKTHROUGH.md) · [Draft PR 16](https://github.com/GLNVaibhav/Performance_Evaluator/pull/16)

The tested application revision is `70dd3618fd4a68a2455c6eee604efc37256db6da` on top of dev `58776d8`. Later commits only document the workflow and preserve evidence. The candidate incorporates #13, its #15 follow-up and both #14 commits without excluding changes. Source drafts remain independent.

## Browser demonstration

These captures come from Chromium using the running Compose stack on a disposable hosted Linux runner. No API interception or AI provider was used. The objective was seeded by endpoint selection. The operator used the manual compiler and the deterministic analyzer. The historical IDs belong to that disposable stack. A fresh installation generates new IDs.

| Screen | What to check |
| --- | --- |
| [Mission Control](01-studio.png) · [Phone](02-phone.png) | The demo returned /products and the provider is unconfigured |
| [Manual configuration](03-manual.png) | Five virtual users, five seconds, GET /products |
| [Review](04-review.png) | Compiled plan and explicit approval gate |
| [Execution](05-execution.png) | Actual RUNNING state from the backend |
| [Result](06-results.png) | PASS, 125 HTTP 200 responses, zero errors, 1.968 ms p95, 24.996 requests/s |
| [Evidence](07-evidence.png) | Deterministic analysis with expanded evidence |
| [History](08-history.png) | Reopening the run returned identical result JSON and its saved analysis loaded |
| [Compare](09-comparison.png) | Selected run populated the baseline. The operational test separately executed a comparison |

[Browser measurements](measured.json) include run `80eb58aeac8143f68b3fbf6837cccc1b` and analysis `29cfea9b4fd04d93ad35b459be8b236b`.

## Hosted verification

[Container job](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/51724983633) passed. Commands included `docker compose config --quiet`, `docker compose build --pull`, `python deploy/measure_runtime.py`, `docker compose up -d --wait --wait-timeout 180`, `npx playwright test tests/compose.spec.ts` (one passed) and `bash deploy/scan_images.sh`.

[Isolated measurements and controls](isolated-checks.json) include checks against raw k6 summaries. At a separate 100 ms threshold the normal fixture passed at 1.400 ms p95 and the delayed fixture failed at 152.456 ms. This expected threshold failure demonstrated degradation detection. Approval replay, target mismatch rejection, admission, storage limits, campaign cancellation, process cleanup, denied external egress, interruption recovery and backup restoration passed. The execution error in history is the deliberate interruption check.

Trivy completed in reporting mode. It reported 62 high-severity package findings in the backend image and 57 in the demo image, with none in the frontend. No critical entries were reported. Counts can include the same advisory across packages. Pinned images are unchanged. Review and remediate or explicitly disposition the findings before deployment.

Earlier [Windows](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/51724580464) and [Compose](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/51724664217) attempts failed because duplicate React keys produced a stale editor. Distinct editor keys fixed this in the tested revision.

Live OpenRouter planning and provider analysis remain unverified on this candidate. Remote staging is pending separate written authorization and infrastructure. The isolated checks establish neither of those results.

[Windows job](https://github.com/GLNVaibhav/Performance_Evaluator/actions/runs/51724974219) passed. The Python 3.12.10 backend ran with a loopback demo and pinned native k6. The suite mixes unit tests, fixtures and integration tests. Browser mocks do not establish provider access.

| Command | Outcome |
| --- | --- |
| `python -m pip check` | Passed |
| `npm ci`, `npx tsc -b --noEmit`, `npm run build` | Passed |
| `PERF_MOCK_UI=1 npx playwright test -g "editing an external mission"` | 1 mocked pass |
| `PERF_MOCK_UI=1 npx playwright test tests/ui.spec.ts -g "mocked"` | 13 mocked passes |
| `python -m pytest -q -ra` in demo-api | 23 passed |
| `python -m pytest -q -ra` in backend | 705 passed, 4 warnings, 1 skipped because Windows symlink creation depends on privileges |
