# Interview explanation

## 30-second introduction

I built a local performance evaluation platform that connects structured
test intent to actual k6 execution. React is the UI, while FastAPI owns
compilation, target authorization, exact-plan approval, execution admission,
measurement parsing, verdicts, and SQLite history. On top of measured runs,
it supports deterministic regression comparisons, evidence-validated
analysis, and bounded adaptive workload search. I also packaged and verified
an isolated Compose deployment. The experiments target a controlled local
fixture; I do not present them as production capacity results.

## Two-minute technical explanation

The main design choice was to keep the backend authoritative. The frontend
submits structured intent; a deterministic Python compiler produces a
validated TestPlan. The user approves that exact configuration, and the API
checks the approval, enrolled target, limits, and execution admission before
launching k6. The canonical parser consumes the raw k6 result artifacts and
produces the persisted metrics and deterministic threshold verdict.

The intelligence features are deliberately constrained. Regression
comparisons reject incompatible workloads and use a versioned materiality
policy. Analysis claims must identify evidence, units, and endpoint scope;
unsupported claims fall back to deterministic analysis. Adaptive campaigns
freeze their configuration and use deterministic candidate selection with
experiment/time budgets and cancellation. An LLM cannot decide whether a run
is authorized or choose the next workload.

For deployment I preserved the existing loopback-only target policy. The
backend and local demo share a private network namespace so k6 can continue
calling the enrolled `127.0.0.1:8080` address. Only the static frontend is
published to host loopback; service ports are otherwise private. Containers
are non-root, read-only, resource bounded, and persist the database and
artifacts in separate volumes. GitHub Actions actually built and ran the
deployment, executed real k6 experiments, restarted the backend, and verified
restoration from backup.

## Architecture discussion

```text
UI → intent API → deterministic compiler → TestPlan → approval/admission
   → RunService → real k6 → authorized local target
   → canonical parser → threshold evaluator → SQLite + raw artifacts
   → comparisons / evidence-backed analysis / adaptive campaigns
```

- **Trust boundary:** the backend owns authentication, enrollment, approval,
  admission, and verdicts; the UI only presents state.
- **Measurement provenance:** raw k6 files are retained and hashed; the API
  canonical parser supplies metrics. Synthetic measurements are not used.
- **Regression interpretation:** materiality thresholds are engineering
  rules, not tests of statistical significance.
- **Campaign interpretation:** configured VUs are workload settings. The
  observed 3–4 bracket applies to one controlled fixture and threshold only;
  it is not exact capacity.
- **Deployment boundary:** one trusted local operator, internal demo, and
  loopback ingress. Public deployment is not authorized.

## Technical viva questions

### Why use k6 instead of synthetic metrics?

The goal is to evaluate real behavior under an actual workload. k6 executes
requests against the enrolled target and emits raw artifacts; the parser
derives metrics and the threshold evaluator assigns the verdict.

### Why make compilation deterministic?

It makes a plan reproducible and inspectable before approval. The server
validates the generated plan and binds approval to its exact configuration.

### How do you prevent an LLM from changing the experiment?

The model is outside the authorization and control path. Structured claim
validation can reject unsupported analysis, and deterministic fallback
remains available. Thresholds and campaign candidates are backend logic.

### What does the adaptive campaign establish?

It reports the tested bracket under the fixed fixture, duration, and
threshold. The historical campaign observed 3 configured VUs passing and 4
failing under a 150 ms p95 threshold. This is not universal capacity.

### How is regression classification performed?

The service checks that the runs have compatible workloads, then applies the
versioned `native-regression-v1` materiality policy: p95 at least 10% and
5 ms, average throughput at least 10% and 1 request/s, or error rate at least
1 percentage point. These are engineering thresholds, not significance
tests.

### What are the deployment limits?

The verified package is isolated for local engineering use. Utilization and
artifact growth have not been measured, the artifact volume has no global
quota, no container CVE scan was completed, live provider credentials are
absent, and public deployment is not authorized.
