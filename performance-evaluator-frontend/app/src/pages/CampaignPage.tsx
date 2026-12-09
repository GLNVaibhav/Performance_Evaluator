import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";

type Probe = {
  run_id: string; vus: number; execution_status: string; verdict: string | null;
  p95_ms: number | null; rps: number | null; error_rate: number | null;
  evidence_error?: string; execution_error?: string;
};
type Settings = {
  target: string; plan: { duration: string; target_vus: number; thresholds: { p95_latency_ms: number } };
  min_vus: number; max_vus: number; tolerance: number; time_budget_s: number; max_experiments: number;
};
type Campaign = {
  id: string; state: string; reason: string | null; digest: string; policy: string;
  approved_digest: string | null; methods: Record<string, string>; config: Settings;
  cancel_requested: boolean; candidates: Probe[]; remaining_experiments: number;
  remaining_time_s: number; highest_pass: number | null; lowest_fail: number | null;
  bracket: [number, number] | null; inconsistent: boolean; limitation: string;
  external_authority?: Record<string, unknown> | null;
};
type ExternalChoice = {id: string; origin: string; name: string; executable_paths: string[]; max_baseline_vus: number; execution_enabled: boolean};
type History = Pick<Campaign, "id" | "state" | "reason">;
const format = (value: number | null) => value === null ? "Unavailable" :
  new Intl.NumberFormat(undefined, {maximumFractionDigits: 2}).format(value);
const display = (value: string | null) => value?.replaceAll("_", " ") ?? "Pending";

function BoundaryChart({ data }: { data: Campaign }) {
  const points = data.candidates.filter(p => p.p95_ms !== null);
  if (!points.length) return null;
  const max = Math.max(...points.map(p => p.p95_ms ?? 0), data.config.plan.thresholds.p95_latency_ms);
  const maxVus = Math.max(...points.map(p => p.vus));
  const left = (vus: number) => 50 + 355 * vus / maxVus;
  const top = (ms: number) => 165 - 120 * ms / max;
  return <figure>
    <figcaption>Measured p95 latency by configured VUs</figcaption>
    <svg viewBox="0 0 450 210" role="img" aria-label="Measured p95 points and the approved threshold. Exact values are in the candidate table."
      className="w-full max-w-lg text-[var(--color-ink)]">
      <path d="M50 35V165H413" stroke="currentColor" fill="none" />
      <path d={`M50 ${top(data.config.plan.thresholds.p95_latency_ms)}H411`} stroke="#fbbf24" strokeDasharray="5 4" />
      {points.map(p => <g key={p.run_id}>
        <circle cx={left(p.vus)} cy={top(p.p95_ms!)} r="4" fill={p.verdict === "PASS" ? "#4ade80" : "#fb7185"} />
        <text x={left(p.vus)} y={top(p.p95_ms!) - 7} fontSize="10" fill="currentColor" textAnchor="middle">{p.verdict}</text>
        <text x={left(p.vus)} y="180" fontSize="10" fill="currentColor" textAnchor="middle">{p.vus}</text>
      </g>)}
      <text x="9" y="28" fontSize="11" fill="currentColor">p95 ms</text>
      <text x="190" y="202" fontSize="11" fill="currentColor">Configured VUs</text>
    </svg>
    <p className="text-sm">Dashed line shows the approved p95 threshold. Execution errors appear in the table.</p>
  </figure>;
}

const fieldClass = "block rounded border border-[var(--color-hairline)] bg-[var(--color-panel)] p-2";
const fields = [
  ["Initial VUs", "initial", 1], ["Minimum VUs", "minimum", 1], ["Maximum VUs", "maximum", 8],
  ["Probe duration (seconds)", "duration", 3], ["Maximum experiments", "experiments", 6],
  ["Tolerance (VUs)", "tolerance", 1], ["Total budget (seconds)", "budget", 60],
  ["p95 threshold (ms)", "p95", 150], ["Error-rate threshold (%)", "error", 1],
] as const;

export function CampaignPage() {
  const [search, setSearch] = useSearchParams();
  const id = search.get("id");
  const [data, setData] = useState<Campaign>();
  const [history, setHistory] = useState<History[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState("http://127.0.0.1:8080");
  const [external, setExternal] = useState<ExternalChoice[]>([]);
  const fixture = external.find(item => item.origin === target);
  const paths = fixture?.executable_paths ?? ["/products", "/categories"];
  useEffect(() => {
    let active = true;
    void api.get<{targets: ExternalChoice[]}>("/targets/external").then(result => {
      if (active) setExternal(result.targets.filter(item => item.execution_enabled && item.max_baseline_vus === 2));
    }).catch(() => {});
    return () => { active = false; };
  }, []);
  useEffect(() => {
    let active = true;
    void api.get<{campaigns: History[]}>("/campaigns").then(result => { if (active) setHistory(result.campaigns); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [id, data?.state]);
  useEffect(() => {
    if (!id) return;
    let active = true;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const result = await api.get<Campaign>(`/campaigns/${encodeURIComponent(id)}`);
        if (!active) return;
        setData(result);
        if (result.state === "RUNNING") timer = window.setTimeout(poll, 700);
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : "Campaign unavailable.");
      }
    };
    void poll();
    return () => { active = false; window.clearTimeout(timer); };
  }, [id, data?.state]);
  const selected = id && data?.id === id ? data : undefined;

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const n = (name: string) => Number(form.get(name));
    setBusy(true);
    setError("");
    try {
      const endpoints = form.getAll("endpoints").map(String);
      const weights = Object.fromEntries(endpoints.map(endpoint => [endpoint, n(endpoint)]));
      const result = await api.post<Campaign>("/campaigns", {
        target: form.get("target"), min_vus: n("minimum"), max_vus: n("maximum"),
        tolerance: n("tolerance"), max_experiments: n("experiments"), time_budget_s: n("budget"),
        plan: {objective_type: "fixed_load", test_type: "baseline", target_vus: n("initial"),
               duration: `${n("duration")}s`, selected_endpoints: endpoints, endpoint_weights: weights,
               thresholds: {p95_latency_ms: n("p95"), error_rate: n("error") / 100}},
      });
      setData(result);
      setSearch({id: result.id});
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to validate the campaign.");
    } finally {
      setBusy(false);
    }
  }

  async function action(name: "approve" | "start" | "cancel") {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      const path = `/campaigns/${selected.id}`;
      await api.post(path + "/" + name, name === "approve" ? {digest: selected.digest} : undefined);
      setData(await api.get<Campaign>(path));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Campaign update failed.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="mx-auto max-w-6xl space-y-6 p-8">
    <h1 className="text-2xl font-semibold">Boundary search</h1>
    <nav aria-label="Campaign history" className="flex flex-wrap gap-3">
      <Link to="/campaigns" className="underline">New campaign</Link>
      {history.map(row => <Link key={row.id} className="underline" to={`/campaigns?id=${row.id}`}>{row.id.slice(0, 8)} · {display(row.state)}</Link>)}
    </nav>
    {error && <p role="alert" className="break-all">{error}</p>}
    {!id && <form onSubmit={create} className="space-y-4">
      <label className="block">Controlled target
        <select className={fieldClass} name="target" value={target} onChange={event => setTarget(event.target.value)}>
          <option value="http://127.0.0.1:8080">Canonical local demo (8080)</option>
          <option value="http://127.0.0.1:8082">Optional local contention fixture (8082)</option>
          {external.map(item => <option key={item.id} value={item.origin}>{item.name} · Isolated HTTPS</option>)}
        </select>
      </label>
      {fixture && <p>Isolated HTTPS only. At most two VUs, two experiments, and five seconds per probe.</p>}
      <fieldset key={target} className="space-y-2"><legend>Read-only endpoints and traffic weights</legend>
        {paths.map((endpoint, index) => <div key={endpoint} className="flex items-center gap-4">
          <label><input type="checkbox" name="endpoints" value={endpoint} defaultChecked={index === 0} /> GET {endpoint}</label>
          <label>Traffic weight <input className={fieldClass} aria-label={`Weight for ${endpoint}`} type="number" min="0.001" step="any" name={endpoint} defaultValue={1} required /></label>
        </div>)}
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-3">{fields.map(([label, name, initial]) =>
        <label key={`${target}-${name}`}>{label}<input className={fieldClass} type="number" step={name === "error" ? "any" : 1} min={name === "error" ? 0 : 1}
          max={fixture && ["initial","minimum","maximum","experiments"].includes(name) ? 2 : undefined}
          name={name} defaultValue={fixture && (name === "maximum" || name === "experiments") ? 2 : initial} required /></label>)}</div>
      <button disabled={busy} className={fieldClass}>Validate campaign</button>
    </form>}
    {id && !selected && !error && <p role="status">Loading campaign…</p>}
    {selected && <section className="space-y-4">
      <p role="status" className="font-semibold">{display(selected.state)}{selected.reason ? ` · ${display(selected.reason)}` : ""}</p>
      <p>Campaign <code>{selected.id}</code> · Policy {selected.policy}</p>
      <p>{selected.limitation}</p>
      <details open={selected.state === "AWAITING_APPROVAL"}><summary>Frozen campaign configuration</summary>
        <pre className="overflow-auto text-sm">{JSON.stringify({configuration:selected.config, HTTP_methods:selected.methods, external_authority:selected.external_authority, digest:selected.digest}, null, 2)}</pre>
      </details>
      {selected.state === "AWAITING_APPROVAL" && <p>Approval authorizes up to {selected.config.max_experiments} bounded experiments against the frozen target.</p>}
      <div className="flex gap-3">
        {selected.state === "AWAITING_APPROVAL" && <button className={fieldClass} disabled={busy} onClick={() => action("approve")}>Approve campaign</button>}
        {selected.state === "APPROVED" && <button className={fieldClass} disabled={busy} onClick={() => action("start")}>Start approved campaign</button>}
        {["AWAITING_APPROVAL","APPROVED","RUNNING"].includes(selected.state) && <button className={fieldClass} disabled={busy || selected.cancel_requested} onClick={() => action("cancel")}>Cancel campaign</button>}
      </div>
      {selected.cancel_requested && <p>Cancellation requested. Any active bounded probe may finish. No further probes will start.</p>}
      <p>Experiments remaining {selected.remaining_experiments} · Time budget remaining {format(selected.remaining_time_s)} s</p>
      <p>Highest observed PASS {format(selected.highest_pass)} · Lowest observed FAIL {format(selected.lowest_fail)} configured VUs</p>
      {selected.bracket && <p>Observed bracket {selected.bracket[0]} to {selected.bracket[1]} configured VUs</p>}
      {selected.inconsistent && <p role="alert">Observed outcomes conflict with the assumed ordering. A consistent bracket is unavailable.</p>}
      <BoundaryChart data={selected} />
      <div className="overflow-auto"><table className="w-full text-left text-sm">
        <caption className="text-left font-semibold">Candidate experiments</caption>
        <thead><tr>{["Run","Configured VUs","p95 ms","Average req/s","Error %","Execution","Threshold"].map(label => <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
        <tbody>{selected.candidates.map(p => <tr key={p.run_id} className="border-t">
          <td className="p-2"><Link className="underline" to={`/history/${p.run_id}`}>{p.run_id.slice(0, 8)}</Link></td><td>{p.vus}</td>
          <td>{format(p.p95_ms)}</td><td>{format(p.rps)}</td><td>{format(p.error_rate === null ? null : p.error_rate * 100)}</td>
          <td>{display(p.execution_status)}{p.evidence_error && <small className="block">{display(p.evidence_error)}</small>}{p.execution_error && <small className="block">{p.execution_error}</small>}</td>
          <td>{p.verdict ?? "Unavailable"}</td>
        </tr>)}</tbody>
      </table></div>
    </section>}
  </div>;
}
