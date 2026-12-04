// Single fetch wrapper. Base URL is configurable via VITE_API_BASE_URL
// (build-time env) so the same build can point at any backend instance --
// never hardcoded, per the project's own configuration convention.
const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

const TOKEN_KEY = "perf-evaluator.operator-token";

export function operatorToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setOperatorToken(token: string | null) {
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = operatorToken();
  if (token && BASE_URL !== "" && !/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(BASE_URL)) {
    throw new ApiError(503, "Operator access requires a local API origin");
  }
  const res = await fetch(`${BASE_URL}/api/v1${path}`, {
    ...init,
    redirect: "error",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (res.status === 401 && token && token === operatorToken()) {
    setOperatorToken(null);
    window.dispatchEvent(new Event("operator-session-ended"));
  }
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = (await res.json()).detail;
    } catch {
      detail = res.statusText;
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  let data: unknown;
  try { data = await res.json(); }
  catch { throw new ApiError(502, "Malformed API response: invalid JSON"); }
  validateResponse(path, data);
  return data as T;
}

// Validate required render inputs at the trust boundary, without calculating
// metrics, compiling plans, or changing the server's authoritative verdict.
function validateResponse(path: string, data: unknown) {
  const object = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
  const fail = () => { throw new ApiError(502, "Malformed API response: incompatible schema"); };
  const states = ["QUEUED", "RUNNING", "COMPLETED", "EXECUTION_ERROR", "CANCELLED"];
  const run = (v: unknown) => object(v) && typeof v.run_id === "string" && states.includes(String(v.status));
  if (path.startsWith("/runs?") && (!Array.isArray(data) || !data.every(run))) fail();
  if (!path.startsWith("/runs?") && !object(data)) fail();
  if (!object(data)) return;
  if (path === "/runs/approvals") {
    if (typeof data.approval_id !== "string" || !/^[a-f0-9]{32}$/.test(data.approval_id) ||
        typeof data.expires_at !== "number" || !Number.isFinite(data.expires_at)) fail();
  } else if ((path === "/runs" || /^\/runs\/[^/]+$/.test(path)) && !run(data)) fail();
  if (path.endsWith("/interpret") && !["COMPLETE", "INCOMPLETE", "AMBIGUOUS", "INVALID", "INTERPRETATION_FAILURE"].includes(String(data.status))) fail();
  if (path.endsWith("/compile")) {
    if (!["READY", "NEEDS_CLARIFICATION", "INVALID"].includes(String(data.status)) || !Array.isArray(data.clarifications_needed)) fail();
    if (data.status === "READY" && (!object(data.test_plan) || !Array.isArray(data.test_plan.selected_endpoints) || !object(data.test_plan.thresholds) || !Array.isArray(data.test_plan.assumptions))) fail();
  }
  if (path.endsWith("/result")) {
    const keys = ["p50_ms", "p95_ms", "p99_ms", "average_ms", "max_ms", "rps", "total_requests", "failed_requests", "error_rate"];
    const metrics = (m: unknown) => object(m) && keys.every(k => typeof m[k] === "number" && Number.isFinite(m[k]) && Number(m[k]) >= 0);
    if (!["PASS", "FAIL"].includes(String(data.threshold_status)) || !metrics(data.metrics)) fail();
    const m = data.metrics as Record<string, unknown>;
    if (!Array.isArray(m.per_endpoint) || !m.per_endpoint.every(metrics) || typeof m.duration_s !== "number") fail();
  }
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
};

export async function checkHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${BASE_URL}/api/v1/health`);
    return res.ok;
  } catch {
    return false;
  }
}

export { BASE_URL };
