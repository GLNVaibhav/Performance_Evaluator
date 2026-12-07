import { api } from "./client";
import type {
  AIAnalysisResponse,
  RunCreateResponse,
  RunStatusResponse,
  TargetConfig,
  TestPlan,
  TestResult,
} from "./types";

export const runsApi = {
  approve: async (plan: TestPlan, target: TargetConfig) => {
    const approval = await api.post<{ approval_id: string }>("/runs/approvals", { plan, target });
    if (!/^[a-f0-9]{32}$/.test(approval.approval_id)) {
      throw new Error("The server did not return a usable run approval");
    }
    return approval.approval_id;
  },
  submit: (plan: TestPlan, target: TargetConfig, approval_id: string) =>
    api.post<RunCreateResponse>("/runs", { plan, target, approval_id }),

  create: async (plan: TestPlan, target: TargetConfig) =>
    runsApi.submit(plan, target, await runsApi.approve(plan, target)),

  status: (runId: string) => api.get<RunStatusResponse>(`/runs/${runId}`),

  result: (runId: string) => api.get<TestResult>(`/runs/${runId}/result`),

  list: (limit = 20) => api.get<RunStatusResponse[]>(`/runs?limit=${limit}`),

  // Final session -- separate, explicit AI-analysis step
  // (POST /api/v1/runs/{id}/analyze, verified against the real route in
  // backend/app/api/routes_runs.py). Never called automatically by
  // result(); the caller decides when (or whether) to request it.
  analyze: (runId: string) => api.post<AIAnalysisResponse>(`/runs/${runId}/analyze`),
};
