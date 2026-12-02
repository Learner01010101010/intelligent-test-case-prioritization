import type {
  ChangeSeverity,
  ComponentChangeResponse,
  ComponentDependencyEdge,
  ComponentGraph,
  DashboardData,
  ExecutionCreateItem,
  ExecutionRecordResult,
  RankedTest,
  RankingMode,
  SortField,
  TestDetail,
  TimeBoxPlan,
  TimeBoxRequest,
} from "../types";

const API_BASE = "/api";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) {
        message = errBody.detail;
      }
    } catch {
      // Ignore JSON parse failure on non-JSON error responses.
    }
    throw new Error(message);
  }

  return (await response.json()) as T;
}

export interface TestListParams {
  mode?: RankingMode;
  risk_level?: string;
  component_id?: number;
  trend?: string;
  search?: string;
  sort_by?: SortField;
  descending?: boolean;
}

export function fetchDashboard(groupBy: "build" | "date" = "build"): Promise<DashboardData> {
  return requestJson<DashboardData>(`/dashboard?group_by=${encodeURIComponent(groupBy)}`);
}

export function fetchRankedTests(params: TestListParams = {}): Promise<RankedTest[]> {
  const searchParams = new URLSearchParams();
  if (params.mode) searchParams.set("mode", params.mode);
  if (params.risk_level) searchParams.set("risk_level", params.risk_level);
  if (params.component_id !== undefined) {
    searchParams.set("component_id", String(params.component_id));
  }
  if (params.trend) searchParams.set("trend", params.trend);
  if (params.search) searchParams.set("search", params.search);
  if (params.sort_by) searchParams.set("sort_by", params.sort_by);
  if (params.descending !== undefined) {
    searchParams.set("descending", String(params.descending));
  }
  const qs = searchParams.toString();
  return requestJson<RankedTest[]>(`/tests${qs ? `?${qs}` : ""}`);
}

export function fetchTestDetail(testId: number): Promise<TestDetail> {
  return requestJson<TestDetail>(`/tests/${testId}`);
}

export function fetchComponentsGraph(): Promise<ComponentGraph> {
  return requestJson<ComponentGraph>("/components");
}

export function updateComponentChange(
  componentId: number,
  payload: {
    has_recent_change: boolean;
    change_severity: ChangeSeverity;
    simulate_only: boolean;
  }
): Promise<ComponentChangeResponse> {
  return requestJson<ComponentChangeResponse>(`/components/${componentId}/change`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function addComponentDependency(payload: {
  component_id: number;
  depends_on_component_id: number;
}): Promise<ComponentDependencyEdge> {
  return requestJson<ComponentDependencyEdge>("/components/dependencies", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function recordTestExecution(
  payload: ExecutionCreateItem
): Promise<ExecutionRecordResult> {
  return requestJson<ExecutionRecordResult>("/executions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function planTimeBoxedSuite(payload: TimeBoxRequest): Promise<TimeBoxPlan> {
  return requestJson<TimeBoxPlan>("/tests/time-box", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
