export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type BusinessCriticality = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type ChangeSeverity = "NONE" | "MINOR" | "MODERATE" | "MAJOR";
export type ExecutionStatus = "PASS" | "FAIL" | "SKIP" | "ERROR";
export type TrendLabel = "DEGRADING" | "IMPROVING" | "FLAKY" | "STABLE";
export type RankingMode = "priority" | "schedule";
export type SortField =
  | "priority_score"
  | "risk_level"
  | "duration"
  | "code"
  | "efficiency"
  | "schedule_position";

export interface FactorBreakdownItem {
  key: string;
  name: string;
  raw_metric: string;
  normalized_value: number;
  weight: number;
  points_earned: number;
  percentage_of_score: number;
}

export interface DependencyRef {
  id: number;
  code: string;
  title: string;
  priority_score: number;
  risk_level: RiskLevel;
}

export interface TestExecution {
  id: number;
  test_case_id: number;
  test_code: string;
  test_title: string;
  status: ExecutionStatus;
  duration_sec: number;
  build_version: string;
  commit_sha: string | null;
  notes: string;
  executed_at: string;
}

export interface RankedTest {
  test_id: number;
  code: string;
  title: string;
  description: string;
  component_id: number;
  component_name: string;
  business_criticality: BusinessCriticality;
  estimated_duration_sec: number;
  is_active: boolean;
  priority_score: number;
  risk_level: RiskLevel;
  rank_position: number;
  schedule_position: number;
  previous_rank_position: number | null;
  rank_delta: number;
  trend_label: TrendLabel;
  trend_summary: string;
  flip_count: number;
  recent_failure_count: number;
  consecutive_failures: number;
  total_runs: number;
  failure_rate: number;
  impact_trace: string[];
  summary_reasons: string[];
  factor_breakdown: FactorBreakdownItem[];
  prerequisite_ids: number[];
  dependent_ids: number[];
  calculated_at: string | null;
}

export interface TestDetail extends RankedTest {
  prerequisites: DependencyRef[];
  dependents: DependencyRef[];
  recent_executions: TestExecution[];
}

export interface DashboardKpis {
  total_tests: number;
  active_tests: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  avg_priority_score: number;
  recent_pass_rate: number;
  total_executions: number;
  changed_components_count: number;
  flaky_tests_count: number;
}

export interface RiskDistributionItem {
  risk_level: RiskLevel;
  count: number;
  percentage: number;
}

export interface SuiteTrendPoint {
  bucket: string;
  total_runs: number;
  passed: number;
  failed: number;
  errored: number;
  skipped: number;
  pass_rate: number;
  failure_rate: number;
  avg_duration_sec: number;
}

export interface RankMover {
  test_id: number;
  code: string;
  title: string;
  component_name: string;
  priority_score: number;
  risk_level: RiskLevel;
  rank_position: number;
  previous_rank_position: number | null;
  rank_delta: number;
  trend_label: TrendLabel;
}

export interface ComponentHotspot {
  component_id: number;
  component_name: string;
  owner_team: string;
  has_recent_change: boolean;
  change_severity: ChangeSeverity;
  blast_impact_score: number;
  test_count: number;
  high_or_critical_tests: number;
  avg_priority_score: number;
}

export interface DashboardData {
  kpis: DashboardKpis;
  risk_distribution: RiskDistributionItem[];
  failure_trends: SuiteTrendPoint[];
  flaky_alerts: RankedTest[];
  top_movers: RankMover[];
  component_hotspots: ComponentHotspot[];
}

export interface ComponentNode {
  id: number;
  name: string;
  owner_team: string;
  criticality_weight: number;
  has_recent_change: boolean;
  change_severity: ChangeSeverity;
  last_changed_at: string | null;
  depends_on_ids: number[];
  dependent_ids: number[];
  test_count: number;
  blast_impact_score: number;
  blast_hop_distance: number | null;
}

export interface ComponentDependencyEdge {
  id: number;
  component_id: number;
  component_name: string;
  depends_on_component_id: number;
  depends_on_component_name: string;
}

export interface ComponentGraph {
  components: ComponentNode[];
  edges: ComponentDependencyEdge[];
}

export interface SimulatedImpactTest {
  test_id: number;
  code: string;
  title: string;
  component_name: string;
  current_score: number;
  simulated_score: number;
  score_delta: number;
  current_risk: RiskLevel;
  simulated_risk: RiskLevel;
  current_rank: number;
  simulated_rank: number;
  rank_delta: number;
  impact_trace: string[];
}

export interface ComponentChangeResponse {
  simulated: boolean;
  components: ComponentNode[];
  affected_tests: SimulatedImpactTest[];
}

export interface ExecutionCreateItem {
  test_case_id: number;
  status: ExecutionStatus;
  duration_sec: number;
  build_version: string;
  commit_sha?: string | null;
  notes?: string;
}

export interface ExecutionRecordResult {
  recorded: TestExecution[];
  recalculated_tests: number;
  updated_ranks: RankedTest[];
}

export interface TimeBoxRequest {
  budget_sec: number;
  respect_dependencies: boolean;
  risk_levels?: string[];
  component_id?: number;
}

export interface TimeBoxPlan {
  selected_items: RankedTest[];
  total_duration_sec: number;
  budget_sec: number;
  budget_utilization_pct: number;
  total_priority_score: number;
  suite_risk_coverage_pct: number;
  excluded_count: number;
}
