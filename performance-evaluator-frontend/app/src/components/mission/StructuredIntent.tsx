import { useState } from "react";
import type { UniversalPerformanceIntent } from "../../api/types";

const example = {
  objective: "Controlled local baseline", test_type: "baseline",
  load_profile: { concurrent_users: 5 }, duration: "5s",
  target_scope: { endpoints: ["/products"] },
  success_criteria: { p95_latency_ms: 1000, error_rate: 0.01 },
};

// Submits structured input to the existing Python compiler; no client compiler.
export function StructuredIntent({ endpoint, draft, onCompile }: { endpoint: string; draft?: UniversalPerformanceIntent; onCompile: (intent: UniversalPerformanceIntent) => Promise<void> }) {
  const [value, setValue] = useState(JSON.stringify(draft ?? { ...example, target_scope: { endpoints: [endpoint] } }, null, 2));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return <details open={!!draft} className="mt-6 rounded border border-[var(--color-hairline)] p-4">
    <summary>Manual structured intent (no AI)</summary>
    <p className="my-3 text-sm">Use the authoritative Python compiler directly. This does not interpret natural language or execute a workload.</p>
    <textarea aria-label="Structured intent JSON" rows={16} className="w-full bg-black/30 p-3 font-mono text-sm" value={value} onChange={e => setValue(e.target.value)} />
    {error && <p role="alert">{error}</p>}
    <button disabled={busy} className="mt-3 rounded border p-2" onClick={async () => {
      setError(null); setBusy(true);
      try { await onCompile(JSON.parse(value)); }
      catch { setError("Enter valid structured intent JSON."); }
      finally { setBusy(false); }
    }}>Compile structured intent</button>
  </details>;
}
