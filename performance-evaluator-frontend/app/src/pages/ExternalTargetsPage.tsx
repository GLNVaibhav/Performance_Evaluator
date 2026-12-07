import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { IntentCompilationResponse } from "../api/types";

type Target = {
  id: string;
  name: string;
  origin: string;
  authorization_reference: string;
  get_paths: string[];
  enabled: boolean;
  max_duration_s: number;
};
type Endpoint = { path: string; enrolled: boolean };
const catalog = "/targets/external";
const inputClass = "block w-full rounded border border-[var(--color-hairline)] bg-transparent p-2";
const buttonClass = "rounded border border-[var(--color-hairline)] px-3 py-2 disabled:opacity-40";

export function ExternalTargetsPage() {
  const [targets, setTargets] = useState<Target[]>([]);
  const [selection, setSelection] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [imported, setImported] = useState<Endpoint[] | null>(null);
  const [preview, setPreview] = useState<IntentCompilationResponse | null>(null);
  const selected = targets.find((target) => target.id === selection);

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
          Record authorized staging targets, inspect OpenAPI metadata and preview baseline plans.
          External execution is unavailable.
        </p>
      </header>
      {error && <p role="alert" className="text-[var(--color-danger)]">{error}</p>}
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={register}>
        <label>Target name<input required name="name" maxLength={80} className={inputClass} /></label>
        <label>HTTPS origin<input required name="origin" type="url" placeholder="https://staging.example.com" className={inputClass} /></label>
        <label>Authorization reference<input required name="authorization" placeholder="Ticket or approval reference, no credentials" maxLength={160} className={inputClass} /></label>
        <label>Allowed GET paths, one per line<textarea required name="paths" placeholder="/" className={inputClass} /></label>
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
          <p><strong>{selected.origin}</strong> · {selected.enabled ? "Enabled for previews" : "Disabled"} · {selected.authorization_reference}</p>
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
          <form key={`preview-${selected.id}`} className="space-y-2" onSubmit={(event) => {
            event.preventDefault();
            const path = new FormData(event.currentTarget).get("path");
            setPreview(null);
            void act(async () => {
              const result = await api.post<{ compilation: IntentCompilationResponse }>(`${catalog}/${selected.id}/preview`, {
                test_type: "baseline", load_profile: { concurrent_users: 1 },
                duration: `${selected.max_duration_s}s`, target_scope: { endpoints: [path] },
              });
              setPreview(result.compilation);
            });
          }}>
            <label>Enrolled GET path<select name="path" className={inputClass}>
              {selected.get_paths.map((path) => <option key={path}>{path}</option>)}
            </select></label>
            <button className={buttonClass} disabled={busy || !selected.enabled}>Preview one-VU baseline</button>
          </form>
          {preview && <pre className="overflow-x-auto rounded border p-3">{JSON.stringify(preview.test_plan ?? preview, null, 2)}</pre>}
        </section>
      )}
    </main>
  );
}
