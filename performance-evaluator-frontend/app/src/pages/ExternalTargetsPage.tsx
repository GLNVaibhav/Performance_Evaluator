import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { runsApi } from "../api/runs";
import type { IntentCompilationResponse, InterpretationResult } from "../api/types";

type Target = {
  id: string;
  name: string;
  origin: string;
  authorization_reference: string;
  get_paths: string[];
  enabled: boolean;
  max_duration_s: number;
  max_baseline_vus?: 1 | 2;
  executable_paths: string[];
  execution_enabled: boolean;
};
type Endpoint = { path: string; enrolled: boolean };
type Preview = { origin: string; execution_enabled: boolean; compilation: IntentCompilationResponse };
const catalog = "/targets/external";
const inputClass = "block w-full rounded border border-[var(--color-hairline)] bg-transparent p-2";
const buttonClass = "rounded border border-[var(--color-hairline)] px-3 py-2 disabled:opacity-40";

export function ExternalTargetsPage() {
  const navigate = useNavigate();
  const [targets, setTargets] = useState<Target[]>([]);
  const [selection, setSelection] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [imported, setImported] = useState<Endpoint[] | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [checked, setChecked] = useState<{ path: string; observed_status: number } | null>(null);
  const [approvalId, setApprovalId] = useState("");
  const [missionResult, setMissionResult] = useState<InterpretationResult | null>(null);
  const [testType, setTestType] = useState<"baseline" | "stress" | "soak">("baseline");
  const selected = targets.find((target) => target.id === selection);
  const plan = preview?.compilation.test_plan;

  useEffect(() => {
    let active = true;
    void api.get<{ targets: Target[] }>(catalog).then(({ targets }) => {
      if (active) setTargets(targets);
    }).catch(() => {
      if (active) setError("Could not load the target catalog.");
    }).finally(() => {
      if (active) setBusy(false);
    });
    return () => { active = false; };
  }, []);

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Target request failed.");
    } finally {
      setBusy(false);
    }
  }

  function choose(id: string) {
    setSelection(id);
    setImported(null);
    setPreview(null);
    setChecked(null);
    setApprovalId("");
    setMissionResult(null);
    setTestType("baseline");
  }

  function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    void act(async () => {
      const target = await api.post<Target>(catalog, {
        name: values.get("name"),
        origin: values.get("origin"),
        authorization_reference: values.get("authorization"),
        authorization_attested: values.has("attested"),
        get_paths: String(values.get("paths")).split(/\r?\n/).map((path) => path.trim()).filter(Boolean),
        max_duration_s: Number(values.get("maxDuration") ?? 5),
      });
      setTargets((current) => [target, ...current]);
      choose(target.id);
      form.reset();
    });
  }

  return (
    <main className="mx-auto max-w-4xl space-y-6 px-8 py-10">
      <header>
        <h1 className="text-2xl font-semibold">External target catalog</h1>
        <p className="mt-2 text-[var(--color-ink-dim)]">
          Record authorized staging targets, inspect OpenAPI metadata and approve a bounded baseline.
        </p>
      </header>
      {error && <p role="alert" className="text-[var(--color-danger)]">{error}</p>}
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={register}>
        <label>Target name<input required name="name" maxLength={80} className={inputClass} /></label>
        <label>HTTPS origin<input required name="origin" type="url" placeholder="https://staging.example.com" className={inputClass} /></label>
        <label>Authorization reference<input required name="authorization" placeholder="Ticket or approval reference, no credentials" maxLength={160} className={inputClass} /></label>
        <label>Allowed GET paths, one per line<textarea required name="paths" placeholder="/" className={inputClass} /></label>
        <label>Maximum duration (seconds)<input name="maxDuration" type="number" min={1} max={15}
          defaultValue={5} required className={inputClass} /></label>
        <label className="sm:col-span-2"><input required type="checkbox" name="attested" /> I have authorization for this target and these paths.</label>
        <div><button disabled={busy} className={buttonClass}>Register target</button></div>
      </form>
      <label className="block">Registered target
        <select className={inputClass} value={selection} onChange={(event) => choose(event.target.value)} disabled={busy}>
          <option value="">Select a target</option>
          {targets.map((target) => <option key={target.id} value={target.id}>{target.name} ({target.origin})</option>)}
        </select>
      </label>
      {selected && (
        <section className="space-y-4" aria-label="Selected target">
          <p><strong>{selected.origin}</strong> · {selected.enabled ? "Enabled" : "Disabled"} · {selected.authorization_reference}</p>
          <p>{selected.execution_enabled ? "Gateway-authorized GET paths: " + selected.executable_paths.join(", ") : "External execution is unavailable."}</p>
          <button className={buttonClass} disabled={busy} onClick={() => void act(async () => {
            const updated = await api.post<Target>(`${catalog}/${selected.id}/state`, { enabled: !selected.enabled });
            setTargets((current) => current.map((target) => target.id === updated.id ? updated : target));
            choose(updated.id);
          })}>{selected.enabled ? "Disable target" : "Enable target"}</button>
          <form key={selected.id} className="space-y-2" onSubmit={(event) => {
            event.preventDefault();
            const document = new FormData(event.currentTarget).get("spec");
            setImported(null);
            void act(async () => {
              const result = await api.post<{ endpoints: Endpoint[] }>(`${catalog}/${selected.id}/import-openapi`, { document });
              setImported(result.endpoints);
            });
          }}>
            <label>OpenAPI 3 JSON<textarea name="spec" required rows={4} maxLength={65536} className={inputClass} /></label>
            <button className={buttonClass} disabled={busy || !selected.enabled}>Inspect specification</button>
          </form>
          {imported && (imported.length ? (
            <ul aria-label="Specification-derived paths">
              {imported.map(({ path, enrolled }) => (
                <li key={path}><code>GET {path}</code> · specification-derived, unverified · {enrolled ? "enrolled" : "outside enrolled scope"}</li>
              ))}
            </ul>
          ) : <p>No literal GET paths found.</p>)}
          {selected.execution_enabled && (
            <form key={`check-${selected.id}`} className="space-y-2" onSubmit={(event) => {
              event.preventDefault();
              const path = new FormData(event.currentTarget).get("livePath");
              setChecked(null);
              void act(async () => {
                const response = await api.post<{ path: string; observed_status: number; endpoints: Endpoint[] }>(
                  `${catalog}/${selected.id}/check`, { path },
                );
                setChecked(response);
                if (response.endpoints.length) setImported(response.endpoints);
              });
            }}>
              <label>Gateway-authorized path for one live GET<select name="livePath" className={inputClass}>
                {selected.executable_paths.map((path) => <option key={path}>{path}</option>)}
              </select></label>
              <button className={buttonClass} disabled={busy}>Send one discovery GET</button>
            </form>
          )}
          {checked && <p role="status">GET {checked.path} returned HTTP {checked.observed_status}. Redirects are disabled.</p>}
          <form key={`mission-${selected.id}`} className="space-y-2" onSubmit={(event) => {
            event.preventDefault();
            const mission = new FormData(event.currentTarget).get("mission");
            setMissionResult(null);
            setPreview(null);
            setApprovalId("");
            void act(async () => {
              const result = await api.post<{ interpretation: InterpretationResult; preview: Preview | null }>(
                `${catalog}/${selected.id}/interpret-preview`, { mission },
              );
              setMissionResult(result.interpretation);
              setPreview(result.preview);
            });
          }}>
            <label>External mission (optional)<textarea name="mission" required maxLength={2048}
              placeholder="Run a one-user, five-second baseline on an enrolled path"
              disabled={busy || !selected.enabled} className={inputClass} /></label>
            <button className={buttonClass} disabled={busy || !selected.enabled}>Interpret and preview</button>
            {missionResult && <p>{missionResult.status}{missionResult.reason && ` · ${missionResult.reason}`}</p>}
          </form>
          <form key={`preview-${selected.id}`} className="space-y-2" onChange={() => {
            setPreview(null);
            setApprovalId("");
          }} onSubmit={(event) => {
            event.preventDefault();
            const fields = new FormData(event.currentTarget);
            const paths = fields.getAll("path").map(String);
            setPreview(null);
            setApprovalId("");
            setMissionResult(null);
            if (!paths.length) {
              setError("Select at least one enrolled GET path.");
              return;
            }
            void act(async () => {
              const result = await api.post<Preview>(`${catalog}/${selected.id}/preview`, {
                test_type: testType,
                load_profile: testType === "stress" ? { peak_users: 2 } : {
                  concurrent_users: testType === "soak" ? 2 : Number(fields.get("users") ?? 1),
                },
                duration: `${fields.get("duration")}s`,
                target_scope: {
                  endpoints: paths,
                  endpoint_weights: paths.length > 1
                    ? Object.fromEntries(paths.map((path) => [path, Number(fields.get(`weight:${path}`))]))
                    : undefined,
                },
                success_criteria: {
                  p95_latency_ms: Number(fields.get("latency")),
                  error_rate: Number(fields.get("errors")) / 100,
                },
              });
              setPreview(result);
            });
          }}>
            <fieldset disabled={busy || !selected.enabled} className="space-y-2">
              <legend>Enrolled GET paths and traffic weights</legend>
              {selected.get_paths.map((path, index) => (
                <div className="flex items-center gap-4" key={path}>
                  <label><input type="checkbox" name="path" value={path} defaultChecked={index === 0} /> {path}</label>
                  <label>Weight for {path}<input type="number" name={`weight:${path}`} min={1} max={100}
                    defaultValue={1} required className={inputClass} /></label>
                </div>
              ))}
            </fieldset>
            <div className="grid gap-3 sm:grid-cols-3">
              {selected.max_baseline_vus === 2 && <label>Testing objective
                <select className={inputClass} value={testType} onChange={(event) =>
                  setTestType(event.target.value as typeof testType)}>
                  <option value="baseline">Baseline</option>
                  {selected.max_duration_s >= 3 && <option value="stress">Isolated stress</option>}
                  <option value="soak">Isolated soak</option>
                </select>
              </label>}
              {selected.max_baseline_vus === 2 && testType === "baseline" && <label>Configured virtual users
                <select name="users" className={inputClass} defaultValue={1}>
                  <option value={1}>1 (single-slot baseline)</option>
                  <option value={2}>2 (isolated gateway lease)</option>
                </select>
              </label>}
              {testType !== "baseline" && <p>Configured workload is 2 VUs.</p>}
              <label>{testType === "stress" ? "Hold (seconds)" : "Duration (seconds)"}
                <input key={testType} name="duration" required type="number" min={1}
                  max={selected.max_duration_s - (testType === "stress" ? 2 : 0)}
                  defaultValue={selected.max_duration_s - (testType === "stress" ? 2 : 0)} className={inputClass} />
              </label>
              <label>p95 limit (ms)<input name="latency" required type="number" min={1} defaultValue={1000} className={inputClass} /></label>
              <label>Error limit (%)<input name="errors" required type="number" min={0} max={100} step={0.1} defaultValue={1} className={inputClass} /></label>
            </div>
            <button className={buttonClass} disabled={busy || !selected.enabled}>
              {selected.max_baseline_vus === 2 ? `Preview ${testType}` : "Preview one-VU baseline"}
            </button>
          </form>
          {preview && <pre className="overflow-x-auto rounded border p-3">{JSON.stringify(plan ?? preview.compilation, null, 2)}</pre>}
          {preview?.execution_enabled && plan && (
            <div className="flex gap-3">
              <button className={buttonClass} disabled={busy || Boolean(approvalId)} onClick={() => void act(async () => {
                setApprovalId(await runsApi.approve(plan, { base_url: preview.origin }));
              })}>Approve exact workload</button>
              <button className={buttonClass} disabled={busy || !approvalId} onClick={() => void act(async () => {
                const run = await runsApi.submit(plan, { base_url: preview.origin }, approvalId);
                navigate(`/history/${run.run_id}`);
              })}>Execute approved workload</button>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
