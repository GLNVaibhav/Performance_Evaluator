import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { UniversalPerformanceIntent } from "../api/types";
import { useMission } from "../state/useMission";
import { intentsApi } from "../api/intents";
import { MissionComposer } from "../components/mission/MissionComposer";
import { PipelineStepper } from "../components/pipeline/PipelineStepper";
import { InterpretationPanel } from "../components/intent/InterpretationPanel";
import { CompilationPanel } from "../components/compiler/CompilationPanel";
import { ApprovalGate } from "../components/approval/ApprovalGate";
import { ExecutionPanel } from "../components/execution/ExecutionPanel";
import { ResultsPanel } from "../components/results/ResultsPanel";
import { StructuredIntent } from "../components/mission/StructuredIntent";
import { RotateCcw } from "lucide-react";

const providerMessages = {
  missing: "Live AI is unconfigured. Use manual structured intent below.",
  invalid: "Check the backend’s HTTPS provider URL and model, or use manual structured intent.",
  configured: "Live AI settings are present. Submit a mission to check provider access.",
  unknown: "Live AI configuration status is unavailable.",
};

export function MissionControlPage() {
  const { state, reset, submitMission, approveAndExecute, compileStructured } = useMission();
  const [knownEndpoints, setKnownEndpoints] = useState<string[]>([]);
  const [providerConfiguration, setProviderConfiguration] =
    useState<keyof typeof providerMessages | null>(null);

  useEffect(() => {
    intentsApi
      .knownEndpoints()
      .then((r) => setKnownEndpoints(r.endpoints))
      .catch(() => setDiscoveryError("Endpoint catalog unavailable. Reload to retry."));
    intentsApi
      .providerConfiguration()
      .then(({ configuration }) => setProviderConfiguration(configuration))
      .catch(() => setProviderConfiguration("unknown"));
  }, []);

  const [draft, setDraft] = useState<UniversalPerformanceIntent>();
  const [endpoint, setEndpoint] = useState("");
  const [paths, setPaths] = useState<string[]>([]);
  const [discovering, setDiscovering] = useState(false);
  const [discoveryError, setDiscoveryError] = useState("");

  async function discover() {
    setDiscovering(true);
    setDiscoveryError("");
    try {
      const data = await api.post<{ reachable: boolean; endpoints: string[]; error?: string }>(
        "/targets/discover", { base_url: state.targetBaseUrl });
      if (!data.reachable) throw new Error(data.error || "Demo target unavailable");
      const supported = data.endpoints.filter(path => knownEndpoints.includes(path));
      if (!supported.length) throw new Error("No supported paths found. Check the demo and endpoint catalog.");
      setPaths(supported);
    } catch (error) {
      setPaths([]);
      setDiscoveryError(error instanceof Error ? error.message : "Discovery failed");
    } finally {
      setDiscovering(false);
    }
  }

  const isIdle = state.stage === "idle";

  return (
    <div className="mx-auto max-w-5xl px-8 py-10">
      <header className="mb-10 flex items-start justify-between">
        <div>
          <h1 className="text-[26px] font-semibold tracking-tight">Plan a performance test</h1>
          <p className="mt-2 max-w-xl text-[14px] text-[var(--color-ink-dim)]">
            Describe your performance objective in natural language. The system interprets, validates,
            compiles, and prepares a real k6 workload — nothing executes until you approve it.
          </p>
        </div>
        {!isIdle && (
          <button
            disabled={["interpreting", "compiling", "launching"].includes(state.stage)}
            onClick={() => { setDraft(undefined); setEndpoint(""); reset(); }}
            className="flex shrink-0 items-center gap-1.5 rounded-md border border-[var(--color-hairline)] px-3 py-1.5 text-[12px] text-[var(--color-ink-dim)] hover:text-[var(--color-ink)]"
          >
            <RotateCcw size={12} />
            New mission
          </button>
        )}
      </header>

      {isIdle && (
        <>
          <section className="mb-6 space-y-3 rounded-lg border border-[var(--color-hairline)] bg-[var(--color-panel)] p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <strong>Local demo · {state.targetBaseUrl}</strong>
              <Link className="text-sky-400" to="/targets">Use an approved external target →</Link>
            </div>
            <button disabled={discovering || !knownEndpoints.length} className="rounded border px-3 py-2 disabled:opacity-50" onClick={discover}>
              {discovering ? "Discovering…" : "Discover demo endpoints"}
            </button>
            {discoveryError && <p role="alert">{discoveryError}</p>}
            {paths.length > 0 && <div className="flex flex-wrap items-center gap-2">
              Replace both drafts with a baseline for
              {paths.map(path => <button key={path} disabled={endpoint === path && !draft} aria-pressed={endpoint === path}
                className="rounded border px-2 py-1 aria-pressed:text-sky-400"
                onClick={() => { setEndpoint(path); setDraft(undefined); }}>{path}</button>)}
            </div>}
          </section>
          {providerConfiguration && (
            <p role="status" className="mb-3 text-sm text-[var(--color-ink-dim)]">
              {providerMessages[providerConfiguration]}
            </p>
          )}
          <MissionComposer key={endpoint} initialObjective={endpoint ? `Run a baseline on ${endpoint} with 5 users for 5s, p95 below 1000ms and error rate below 1%.` : ""} disabled={false} onSubmit={submitMission} knownEndpoints={knownEndpoints} />
          <StructuredIntent key={endpoint} endpoint={endpoint || "/products"} draft={draft} onCompile={compileStructured} />
        </>
      )}

      {!isIdle && (
        <div className="grid lg:grid-cols-[220px_minmax(0,1fr)] gap-10">
          <div className="pt-2">
            <PipelineStepper stage={state.stage} />
          </div>

          <div className="min-w-0 space-y-5 pb-16">
            <div className="rounded-lg border border-[var(--color-hairline)] bg-black/20 px-4 py-3">
              <div className="text-[11px] text-[var(--color-muted)]">Mission</div>
              <div className="mt-0.5 text-[14px] text-[var(--color-ink-dim)]">{state.input}</div>
            </div>

            {state.networkError && (
              <div className="rounded-md border border-[var(--color-danger)]/30 bg-[var(--color-danger-dim)]/30 px-4 py-3 text-[13px] text-[var(--color-danger)]">
                {state.networkError}
              </div>
            )}

            {state.interpretation && <InterpretationPanel result={state.interpretation} />}

            {state.compilation && <CompilationPanel result={state.compilation} />}

            {state.compilation?.intent && ["awaiting_approval", "blocked"].includes(state.stage) && (
              <button className="rounded border px-3 py-2" onClick={() => {
                setDraft(state.compilation?.intent);
                reset();
              }}>Edit structured intent</button>
            )}

            {state.stage === "awaiting_approval" && state.compilation?.test_plan && (
              <ApprovalGate
                plan={state.compilation.test_plan}
                targetBaseUrl={state.targetBaseUrl}
                onApprove={approveAndExecute}
                busy={false}
              />
            )}

            {(state.stage === "launching" || state.stage === "running") && state.compilation?.test_plan && (
              <ExecutionPanel
                runId={state.runId ?? "…"}
                runState={state.runState ?? "QUEUED"}
                plan={state.compilation.test_plan}
                targetBaseUrl={state.targetBaseUrl}
              />
            )}

            {state.stage === "execution_error" && (
              <div className="rounded-lg border border-[var(--color-danger)]/30 bg-[var(--color-danger-dim)]/20 p-5">
                <div className="text-[14px] font-medium text-[var(--color-danger)]">Execution failed</div>
                <div className="mt-1 text-[13px] text-[var(--color-ink-dim)]">{state.runErrorMessage}</div>
                <div className="mt-2 text-[12px] text-[var(--color-muted)]">
                  This is an execution failure, not a performance threshold breach — the k6 process itself
                  could not complete.
                </div>
              </div>
            )}

            {state.stage === "completed" && state.result && <ResultsPanel result={state.result} />}
          </div>
        </div>
      )}
    </div>
  );
}
