import { IntelligencePanel } from "../components/results/IntelligencePanel";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { runsApi } from "../api/runs";
import type { RunStatusResponse } from "../api/types";

type Delta = {
  unit: string; baseline: number | null; candidate: number | null;
  absolute: number | null; relative_percent: number | null;
  percentage_points: number | null; finding: string;
};
type Comparison = {
  comparison_id: string; baseline_run_id: string; candidate_run_id: string;
  compatibility: string; classification: string; policy_version: string;
  findings: { field: string; message: string }[];
  metrics: Record<string, Delta>; http_status_share: Record<string, Delta>;
  endpoints: { endpoint: string; method: string; metrics: Record<string, Delta> }[];
  missing_evidence: string[]; intentional_differences: string[]; limitations: string[];
};

const names: Record<string, string> = {
  p50_ms: "p50 latency", p95_ms: "p95 latency", p99_ms: "p99 latency",
  average_ms: "Average latency", max_ms: "Maximum latency", rps: "Average throughput",
  total_requests: "Total requests", failed_requests: "Failed requests", error_rate: "Error rate",
};
const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });
const format = (value: number | null, unit = "") => value === null ? "Unavailable" :
  unit === "fraction" ? `${number.format(value * 100)}%` : `${number.format(value)} ${unit}`.trim();
const readable = (value: string) => value.replaceAll("_", " ");

function MetricsTable({ rows, title }: { rows: Record<string, Delta>; title: string }) {
  return <div className="overflow-x-auto">
    <table className="w-full text-left text-sm">
      <caption className="py-3 text-left font-semibold">{title}</caption>
      <thead><tr>{["Metric", "Baseline", "Candidate", "Absolute change", "Relative change", "Percentage points", "Finding"].map(label =>
        <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
      <tbody>{Object.entries(rows).map(([key, d]) =>
        <tr key={key} className="border-t border-[var(--color-hairline)]">
          <th scope="row" className="p-2">{names[key] ?? key}</th>
          <td className="p-2">{format(d.baseline, d.unit)}</td><td className="p-2">{format(d.candidate, d.unit)}</td>
          <td className="p-2">{format(d.absolute, d.unit === "fraction" ? "" : d.unit)}{d.absolute !== null && d.unit === "fraction" ? " (fraction)" : ""}</td>
          <td className="p-2">{d.relative_percent === null && d.baseline === 0 && d.absolute !== null ? "Undefined (zero baseline)" : format(d.relative_percent, "%")}</td>
          <td className="p-2">{d.unit === "fraction" ? format(d.percentage_points, "pp") : "—"}</td>
          <td className="p-2">{readable(d.finding)}</td>
        </tr>)}</tbody>
    </table>
  </div>;
}

function LatencyChart({ latency }: { latency: Delta }) {
  const { baseline, candidate } = latency;
  if (baseline === null || candidate === null) return null;
  const scale = Math.max(baseline, candidate);
  if (scale === 0) return null;
  return <figure className="max-w-lg space-y-2">
    <figcaption className="font-semibold">p95 latency (ms)</figcaption>
    {([["Baseline", baseline], ["Candidate", candidate]] as const).map(([label, value]) =>
      <div key={label} className="grid grid-cols-[5rem_1fr_7rem] items-center gap-3 text-sm">
        <span>{label}</span>
        <div aria-hidden="true" className="h-2 rounded bg-[var(--color-panel-raised)]">
          <div className="h-full rounded bg-[var(--color-signal)]" style={{ width: `${value / scale * 100}%` }} />
        </div>
        <span>{format(value, "ms")}</span>
      </div>
    )}
  </figure>;
}

export function ComparisonPage() {
  const [search, setSearch] = useSearchParams();
  const id = search.get("id");
  const [runs, setRuns] = useState<RunStatusResponse[]>([]);
  const [historyError, setHistoryError] = useState("");
  const [result, setResult] = useState<Comparison | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    runsApi.list(100).then(rows => { if (active) setRuns(rows.filter(r => r.status === "COMPLETED")); })
      .catch(() => { if (active) setHistoryError("Run history is unavailable."); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!id) return;
    let active = true;
    api.get<Comparison>(`/comparisons/${encodeURIComponent(id)}`).then(value => {
      if (active) setResult(value);
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [id]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const comparison = await api.post<Comparison>("/comparisons", {
        baseline_run_id: data.get("baseline"), candidate_run_id: data.get("candidate"),
        baseline_condition: { demo_mode: data.get("baseline-mode") || null },
        candidate_condition: { demo_mode: data.get("candidate-mode") || null },
      });
      setResult(comparison);
      setSearch({ id: comparison.comparison_id });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Comparison request failed.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="mx-auto max-w-6xl space-y-6 p-8">
    <h1 className="text-2xl font-semibold">Run comparison</h1>
    <form onSubmit={submit} className="flex flex-wrap items-end gap-4">
      {(["baseline", "candidate"] as const).map(side => <fieldset key={side} className="space-y-2">
        <legend className="capitalize">{side}</legend>
        <label className="block">Completed run
          <select key={runs.length} defaultValue={side === "baseline" ? search.get("baseline") ?? "" : ""} required name={side} aria-label={`${side} run`} className="block bg-[var(--color-panel)] p-2">
            <option value="">Select a run</option>
            {runs.map(r => <option value={r.run_id} key={r.run_id}>{r.run_id}</option>)}
          </select>
        </label>
        <label className="block">Demo condition (optional)
          <select name={`${side}-mode`} className="block bg-[var(--color-panel)] p-2">
            <option value="">Unspecified</option>
            {["normal", "db_latency", "checkout_bottleneck", "error_injection"].map(mode =>
              <option key={mode} value={mode}>{readable(mode)}</option>)}
          </select>
        </label>
      </fieldset>)}
      <button className="rounded border p-2" disabled={busy || runs.length < 2}>{busy ? "Comparing…" : "Compare runs"}</button>
    </form>
    {historyError && <p role="alert">{historyError}</p>}
    {error && <p role="alert">{error}</p>}
    {id && !result && !error && <p role="status">Loading saved comparison…</p>}
    {result && <section className="space-y-4" aria-label="Comparison results">
      <h2 role="status" className="text-xl">{readable(result.classification)}</h2>
      <p>Compatibility: {readable(result.compatibility)} · Policy {result.policy_version}</p>
      <p>Baseline <code>{result.baseline_run_id}</code> · Candidate <code>{result.candidate_run_id}</code></p>
      {result.findings.map((f, i) => <p key={i}>{f.message}</p>)}
      {result.compatibility === "COMPATIBLE" && result.metrics.p95_ms && <LatencyChart latency={result.metrics.p95_ms} />}
      <MetricsTable title="Aggregate measurements" rows={result.metrics} />
      {result.endpoints.map(e => <MetricsTable key={`${e.method} ${e.endpoint}`} title={`${e.method} ${e.endpoint}`} rows={e.metrics} />)}
      {!!Object.keys(result.http_status_share).length && <MetricsTable title="HTTP status shares" rows={result.http_status_share} />}
      {[
        ["Intentional differences", result.intentional_differences],
        ["Missing evidence", result.missing_evidence],
        ["Limitations", result.limitations],
      ].map(([title, values]) => (values as string[]).length > 0 && <section key={title as string}>
        <h3 className="font-semibold">{title}</h3>
        <ul className="list-disc pl-5">{(values as string[]).map((value, i) => <li key={i}>{value}</li>)}</ul>
      </section>)}
      <IntelligencePanel key={result.comparison_id} context="comparison" id={result.comparison_id} />
    </section>}
  </div>;
}
