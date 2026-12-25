import { CheckCircle2, XCircle } from "lucide-react";
import type { TestResult } from "../../api/types";
import { IntelligencePanel } from "./IntelligencePanel";
import { JsonView } from "../common/JsonView";

function MetricCard({ label, value, unit }: { label: string; value: string | number; unit?: string }) {
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-panel)] p-4">
      <div className="text-[11px] text-[var(--color-muted)]">{label}</div>
      <div className="mt-1 font-mono text-2xl font-semibold">
        {value}
        {unit && <span className="ml-1 text-sm font-normal text-[var(--color-ink-dim)]">{unit}</span>}
      </div>
    </div>
  );
}

// Pre-existing deterministic insight (kept as-is -- still useful, low-cost,
// purely frontend-side heuristic over the raw per-endpoint metrics; does
// NOT overlap with the new Statistics/failure-localization/AI sections
// below, which are the backend's own structured evidence rather than a
// client-side re-sort of it).
function buildInsight(result: TestResult): string | null {
  const rows = result.metrics.per_endpoint;
  if (rows.length < 2) return null;

  const slowest = [...rows].sort((a, b) => b.p95_ms - a.p95_ms)[0];
  const busiest = [...rows].sort((a, b) => b.total_requests - a.total_requests)[0];
  const errored = [...rows].sort((a, b) => b.error_rate - a.error_rate)[0];

  if (errored.error_rate > 0) {
    return `${errored.endpoint} showed the highest error rate (${(errored.error_rate * 100).toFixed(1)}%) of all tested endpoints.`;
  }
  if (slowest.endpoint !== busiest.endpoint) {
    return `${slowest.endpoint} had the highest p95 latency (${slowest.p95_ms.toFixed(0)}ms) despite ${busiest.endpoint} receiving the most traffic (${busiest.total_requests} requests).`;
  }
  return `${slowest.endpoint} exhibited the highest latency relative to the other tested endpoints (p95 ${slowest.p95_ms.toFixed(0)}ms).`;
}

// ms formatter for an optional (possibly absent) percentile -- Session 5's
// p75/p90 are genuinely absent (not zero) for a result predating that
// collection mechanism; never render a guessed number.
function fmtMs(value?: number | null): string {
  return value == null ? "N/A" : `${value.toFixed(1)}ms`;
}

function LatencyDetail({ result }: { result: TestResult }) {
  const lat = result.statistics?.latency;
  if (!lat) return null;
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-panel)] p-5">
      <div className="mb-3 text-[13px] font-medium text-[var(--color-ink-dim)]">Latency detail</div>
      <div className="grid grid-cols-2 lg:grid-cols-7 gap-3 font-mono text-[13px]">
        {(["p50_ms", "p75_ms", "p90_ms", "p95_ms", "p99_ms", "average_ms", "max_ms"] as const).map((key) => (
          <div key={key}>
            <div className="text-[10px] text-[var(--color-muted)]">{key.replace("_ms", "").replace("average", "avg")}</div>
            {fmtMs(lat[key])}
          </div>
        ))}
      </div>
      {lat.tail_latency_ratio != null && (
        <div className="mt-3 text-[12px] text-[var(--color-ink-dim)]">
          p99/p50 ratio: <span className="font-mono">{lat.tail_latency_ratio.toFixed(2)}x</span>
        </div>
      )}
    </div>
  );
}

function StatusCodes({ result }: { result: TestResult }) {
  const sc = result.statistics?.status_codes;
  const counts = sc?.counts ?? {};
  const codes = Object.keys(counts);
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-panel)] p-5">
      <div className="mb-3 text-[13px] font-medium text-[var(--color-ink-dim)]">HTTP status codes</div>
      {codes.length === 0 ? (
        <div className="text-[13px] text-[var(--color-muted)]">No status-code evidence available</div>
      ) : (
        <div className="flex flex-wrap gap-3 font-mono text-[13px]">
          {/* Deterministic display order; never assumes a fixed set of codes. */}
          {codes.sort().map((code) => (
            <div key={code} className="rounded-md border border-[var(--color-hairline)] px-3 py-1.5">
              {code}: {counts[code].toLocaleString()}
              {sc?.percentages[code] != null && (
                <span className="ml-1 text-[var(--color-ink-dim)]">({sc.percentages[code].toFixed(1)}%)</span>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function FailureLocalizationPanel({ result }: { result: TestResult }) {
  const fl = result.failure_localization;
  if (!fl || fl.violations.length === 0) return null;

  return (
    <div className="rounded-lg border border-[var(--color-danger)]/25 bg-[var(--color-danger-dim)]/10 p-5">
      <div className="mb-3 text-[13px] font-medium text-[var(--color-danger)]">Failure localization</div>
      {fl.primary_failure && (
        <div className="mb-3 font-mono text-[13px]">
          <span className="text-[var(--color-ink-dim)]">Primary: </span>
          {fl.primary_failure.scope} {fl.primary_failure.metric} {fl.primary_failure.observed} &gt;{" "}
          {fl.primary_failure.threshold}
        </div>
      )}
      <div className="space-y-1 font-mono text-[12px] text-[var(--color-ink-dim)]">
        {fl.violations.map((v, i) => (
          <div key={i}>
            {v.scope} {v.metric}: {v.observed} &gt; {v.threshold}
          </div>
        ))}
      </div>
      {fl.load_context && (
        <div className="mt-3 text-[11px] text-[var(--color-muted)]">
          Planned load: {fl.load_context.target_vus} VUs, {fl.load_context.duration}
        </div>
      )}
    </div>
  );
}

export function ResultsPanel({ result }: { result: TestResult }) {
  const pass = result.threshold_status === "PASS";
  const insight = buildInsight(result);
  const gateway = result.gateway_measurements;

  return (
    <div className="space-y-6">
      <div
        className={`flex items-center gap-3 rounded-lg border p-5 ${
          pass ? "border-[var(--color-success)]/30 bg-[var(--color-success-dim)]/20" : "border-[var(--color-danger)]/30 bg-[var(--color-danger-dim)]/20"
        }`}
      >
        {pass ? (
          <CheckCircle2 size={22} className="text-[var(--color-success)]" />
        ) : (
          <XCircle size={22} className="text-[var(--color-danger)]" />
        )}
        <div>
          <div className="text-[13px] text-[var(--color-ink-dim)]">Performance evaluation complete</div>
          <div className={`text-xl font-semibold ${pass ? "text-[var(--color-success)]" : "text-[var(--color-danger)]"}`}>
            {pass ? "PASS" : "FAIL — Threshold breach"}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <MetricCard label="P95 latency" value={result.metrics.p95_ms.toFixed(1)} unit="ms" />
        <MetricCard label="Error rate" value={(result.metrics.error_rate * 100).toFixed(2)} unit="%" />
        <MetricCard label="Total requests" value={result.metrics.total_requests.toLocaleString()} />
        <MetricCard label="Average throughput" value={result.metrics.rps.toFixed(1)} unit="req/s" />
        <MetricCard label="Execution elapsed" value={result.metrics.duration_s.toFixed(0)} unit="s" />
      </div>

      <MetricCard label="Failed requests" value={result.metrics.failed_requests.toLocaleString()} />
      {result.plan && <p>Configured workload: {result.plan.target_vus} VUs for {result.plan.duration ??
        `${result.plan.ramp_duration} ramp + ${result.plan.hold_duration} hold${gateway?.policy.startsWith("external-isolated-https-") ? " + 1s ramp-down" : ""}`}. These are planned parameters, not measured concurrency.</p>}
      {gateway && (
        <section aria-label="External gateway measurements" className="space-y-3 rounded-lg border p-4">
          <h2 className="font-semibold">External gateway measurements</h2>
          <p>{gateway.policy.startsWith("external-isolated-https-") ? "Isolated gateway policy" : "Single-slot baseline policy"} · <code>{gateway.policy}</code></p>
          <div className="grid gap-3 sm:grid-cols-3">
            {([
              ["Gateway pacing p95", gateway.pacing_p95_ms],
              ["Upstream TCP/TLS p95", gateway.connect_tls_p95_ms],
              ["Upstream response p95", gateway.upstream_response_p95_ms],
            ] as const).map(([label, value]) => {
              const measured = typeof value === "number" && Number.isFinite(value) && value >= 0;
              return <MetricCard key={label} label={label}
                value={measured ? value.toFixed(2) : "Unavailable"} unit={measured ? "ms" : undefined} />;
            })}
          </div>
          <p className="text-sm">Each p95 summarizes its own samples. Overall latency measures the path through the gateway. Application concurrency is unavailable.</p>
        </section>
      )}
      <LatencyDetail result={result} />
      <StatusCodes result={result} />

      {result.metrics.per_endpoint.length > 0 && (
        <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-panel)] p-5">
          <div className="mb-4 text-[13px] font-medium text-[var(--color-ink-dim)]">Endpoint intelligence</div>
          <table className="w-full text-left text-[13px]">
            <thead>
              <tr className="border-b border-[var(--color-hairline)] text-[11px] text-[var(--color-muted)]">
                <th className="pb-2 font-normal">Endpoint</th>
                <th className="pb-2 font-normal">Traffic</th>
                <th className="pb-2 font-normal">P95</th>
                <th className="pb-2 font-normal">Error rate</th>
              </tr>
            </thead>
            <tbody>
              {[...result.metrics.per_endpoint]
                .sort((a, b) => b.total_requests - a.total_requests)
                .map((row) => {
                  return (
                    <tr key={row.endpoint} className="border-b border-[var(--color-hairline)]/50">
                      <td className="py-2.5 font-mono">{row.endpoint}</td>
                      <td className="py-2.5 text-[var(--color-ink-dim)]">{row.total_requests} req</td>
                      <td className="py-2.5 font-mono">{row.p95_ms.toFixed(1)}ms</td>
                      <td className="py-2.5 font-mono">{(row.error_rate * 100).toFixed(1)}%</td>

                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
      )}

      {result.metrics.per_endpoint.length === 0 && (
        <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-panel)] p-5 text-[13px] text-[var(--color-muted)]">
          No endpoint evidence available
        </div>
      )}

      {insight && (
        <div className="rounded-lg border border-[var(--color-signal)]/25 bg-[var(--color-signal-dim)]/15 p-4">
          <div className="mb-1 text-[11px] text-[var(--color-signal)]">Performance insight</div>
          <div className="text-[13px] text-[var(--color-ink-dim)]">{insight}</div>
        </div>
      )}

      <FailureLocalizationPanel result={result} />
      <IntelligencePanel key={result.run_id} context="run" id={result.run_id} />

      <JsonView data={result} label="View raw TestResult" />
    </div>
  );
}
