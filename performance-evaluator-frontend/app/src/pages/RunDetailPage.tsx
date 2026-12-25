import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { runsApi } from "../api/runs";
import type { TestResult, RunStatusResponse } from "../api/types";
import { ResultsPanel } from "../components/results/ResultsPanel";
import { ResultBoundary } from "../components/results/ResultBoundary";

export function RunDetailPage() {
  const { runId } = useParams<{ runId: string }>();
  const [result, setResult] = useState<TestResult | null>(null);
  const [status, setStatus] = useState<RunStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    setResult(null); setStatus(null); setError(null);
    async function poll() {
      let terminal = false;
      try {
        const current = await runsApi.status(runId!);
        if (cancelled) return;
        setStatus(current); setError(null);
        if (current.status === "COMPLETED") {
          const measured = await runsApi.result(runId!);
          if (!cancelled) setResult(measured);
          terminal = true;
        } else if (["EXECUTION_ERROR", "CANCELLED"].includes(current.status)) {
          terminal = true;
        }
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Backend unavailable");
      }
      if (!cancelled && !terminal) timer = setTimeout(poll, 1200);
    }
    void poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [runId]);
  return <div className="mx-auto max-w-5xl px-8 py-10">
    <Link to="/history">Back to run history</Link>
    <h1 className="my-4 break-all font-mono">Run {runId}</h1>
    <p role="status">{status?.status ?? "Loading run status…"}</p>
    {status && ["QUEUED", "RUNNING"].includes(status.status) && (
      <div className="my-5 rounded-lg border border-sky-800 bg-sky-950/30 p-5">
        <h2 className="font-semibold">{status.status === "QUEUED" ? "Waiting for execution" : "Running k6"}</h2>
        {status.started_at && <p>Started {new Date(status.started_at).toLocaleTimeString()}</p>}
        <p>Status refreshes automatically. Measurements and threshold verdict appear after completion.</p>
      </div>
    )}
    {result && <Link className="my-4 inline-block text-sky-400" to={`/comparisons?baseline=${runId}`}>Compare this baseline</Link>}
    {error && <p role="alert">Unable to retrieve run evidence: {error}. Retrying; no result is assumed.</p>}
    {status?.status === "EXECUTION_ERROR" && <p role="alert">Execution failed: {status.error_message}. No performance result.</p>}
    {status?.status === "CANCELLED" && <p>Execution cancelled. No performance result.</p>}
    {result && <ResultBoundary key={runId}><ResultsPanel result={result} /></ResultBoundary>}
  </div>;
}
