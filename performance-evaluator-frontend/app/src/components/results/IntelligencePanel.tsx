import { useState } from "react";
import { api } from "../../api/client";

type Evidence = {
  id: string; source_id: string; path: string; metric: string;
  value: number | string; unit: string; kind: string; endpoint?: string;
};
type Snapshot = {
  id: string; summary: string; mode: string; status: string; validation_status: string;
  policy_version: string; fallback_reason?: string; provider?: string;
  validation_findings: string[];
  registry: { context: string; subject_id: string; version: string; entries: Evidence[]; limitations: string[] };
  findings: { category: string; text: string; evidence_ids: string[] }[];
};

const categories: Record<string, string> = {
  OBSERVED: "Observed", INFERRED: "Inferred", UNKNOWN: "Unknown", RECOMMENDATION: "Recommendations",
};

export function IntelligencePanel({ context, id }: { context: "run" | "comparison"; id: string }) {
  const [analysis, setAnalysis] = useState<Snapshot>();
  const [savedId, setSavedId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function load(mode?: "deterministic" | "provider") {
    setBusy(true);
    setError("");
    try {
      if (!mode) {
        const saved = await api.get<Snapshot>(`/analyses/${encodeURIComponent(savedId.trim())}`);
        if (saved.registry.context !== context || saved.registry.subject_id !== id) {
          throw new Error("This analysis belongs to a different run or comparison.");
        }
        setAnalysis(saved);
      } else if (context === "run") {
        const response = await api.post<{ intelligence: Snapshot }>(`/runs/${id}/analyze`, { mode });
        setAnalysis(response.intelligence);
      } else {
        setAnalysis(await api.post<Snapshot>(`/comparisons/${id}/analyze`, { mode }));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analysis appears unavailable.");
    } finally {
      setBusy(false);
    }
  }
  return <section className="space-y-4 rounded-lg border border-[var(--color-hairline)] p-5" aria-label="Performance intelligence">
    <h3 className="text-lg font-semibold">Performance intelligence</h3>
    <div className="flex flex-wrap gap-3">
      <button disabled={busy} onClick={() => load("deterministic")} className="rounded border p-2">Generate deterministic analysis</button>
      <button disabled={busy} onClick={() => load("provider")} className="rounded border p-2">Request provider analysis</button>
    </div>
    <form onSubmit={e => { e.preventDefault(); void load(); }} className="flex flex-wrap gap-2">
      <input aria-label="Saved analysis ID" value={savedId} onChange={e => setSavedId(e.target.value)} className="rounded border p-2" placeholder="Saved analysis ID" />
      <button disabled={busy || !savedId.trim()} className="rounded border p-2">Load saved analysis</button>
    </form>
    {busy && <p role="status">Analyzing evidence…</p>}
    {error && <p role="alert">{error}</p>}
    {analysis && <div className="space-y-3">
      <p className="font-semibold">{analysis.summary}</p>
      <p>Mode {analysis.mode.replaceAll("_", " ")} · Status {analysis.status.replaceAll("_", " ")} · Validation {analysis.validation_status.replaceAll("_", " ")}</p>
      {analysis.fallback_reason && <p>Deterministic fallback ({analysis.fallback_reason.replaceAll("_", " ")})</p>}
      <p className="break-all text-sm">Analysis ID <code>{analysis.id}</code></p>
      <p className="text-sm">Evidence {analysis.registry.version} · Policy {analysis.policy_version}{analysis.provider && ` · Provider ${analysis.provider}`}</p>
      {Object.entries(categories).map(([category, title]) => {
        const items = analysis.findings.filter(f => f.category === category);
        return items.length > 0 && <div key={category}>
          <h4 className="font-medium">{title}</h4>
          <ul className="list-disc pl-5">{items.map((finding, index) => <li key={index}>
            {finding.text}
            <details className="mb-1 text-sm">
              <summary>Inspect evidence</summary>
              <ul className="break-all pl-4">{analysis.registry.entries.filter(e => finding.evidence_ids.includes(e.id)).map(e =>
                <li key={e.id}><code>{e.source_id}</code> · {e.endpoint && `${e.endpoint} · `}{e.path} · {e.value} {e.unit} · {e.kind} · <code>{e.id}</code></li>)}</ul>
            </details>
          </li>)}</ul>
        </div>;
      })}
      <details><summary>Evidence limitations and validation</summary>
        <ul className="list-disc pl-5">{[...analysis.registry.limitations, ...analysis.validation_findings].map((item, i) => <li key={i}>{item.replaceAll("_", " ")}</li>)}</ul>
      </details>
    </div>}
  </section>;
}
