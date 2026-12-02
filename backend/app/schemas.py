"""Pydantic v2 request and response schemas for the prioritization & risk API."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.db.models import BusinessCriticality, ChangeSeverity, ExecutionStatus


class FactorBreakdownItem(BaseModel):
    key: str
    name: str
    raw_metric: str
    normalized_value: float
    weight: float
    points_earned: float
    percentage_of_score: float


class DependencyRef(BaseModel):
    id: int
    code: str
    title: str
    priority_score: float
    risk_level: str


class TestExecutionOut(BaseModel):
    id: int
    test_case_id: int
    test_code: str
    test_title: str
    status: str
    duration_sec: float
    build_version: str
    commit_sha: str | None = None
    notes: str = ""
    executed_at: datetime


class RankedTestOut(BaseModel):
    test_id: int
    code: str
    title: str
    description: str
    component_id: int
    component_name: str
    business_criticality: str
    estimated_duration_sec: float
    is_active: bool
    priority_score: float
    risk_level: str
    rank_position: int
    schedule_position: int
    previous_rank_position: int | None = None
    rank_delta: int = 0
    trend_label: str
    trend_summary: str
    flip_count: int
    recent_failure_count: int
    consecutive_failures: int
    total_runs: int
    failure_rate: float
    impact_trace: list[str]
    summary_reasons: list[str]
    factor_breakdown: list[FactorBreakdownItem]
    prerequisite_ids: list[int]
    dependent_ids: list[int]
    calculated_at: datetime | None = None


class TestDetailOut(RankedTestOut):
    prerequisites: list[DependencyRef]
    dependents: list[DependencyRef]
    recent_executions: list[TestExecutionOut]


class TestCreateIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    title: str = Field(..., min_length=2, max_length=200)
    description: str = ""
    component_id: int
    business_criticality: BusinessCriticality = BusinessCriticality.MEDIUM
    estimated_duration_sec: float = Field(default=30.0, gt=0.0)
    prerequisite_ids: list[int] = Field(default_factory=list)


class TestDependencyCreateIn(BaseModel):
    depends_on_test_id: int


class TimeBoxRequestIn(BaseModel):
    budget_sec: float = Field(..., gt=0.0)
    respect_dependencies: bool = True
    risk_levels: list[str] | None = None
    component_id: int | None = None


class TimeBoxPlanOut(BaseModel):
    selected_items: list[RankedTestOut]
    total_duration_sec: float
    budget_sec: float
    budget_utilization_pct: float
    total_priority_score: float
    suite_risk_coverage_pct: float
    excluded_count: int


class ComponentOut(BaseModel):
    id: int
    name: str
    owner_team: str
    criticality_weight: float
    has_recent_change: bool
    change_severity: str
    last_changed_at: datetime | None = None
    depends_on_ids: list[int]
    dependent_ids: list[int]
    test_count: int
    blast_impact_score: float
    blast_hop_distance: int | None = None


class ComponentDependencyEdgeOut(BaseModel):
    id: int
    component_id: int
    component_name: str
    depends_on_component_id: int
    depends_on_component_name: str


class ComponentGraphOut(BaseModel):
    components: list[ComponentOut]
    edges: list[ComponentDependencyEdgeOut]


class ComponentDependencyCreateIn(BaseModel):
    component_id: int
    depends_on_component_id: int


class ComponentChangeIn(BaseModel):
    has_recent_change: bool
    change_severity: ChangeSeverity = ChangeSeverity.NONE
    simulate_only: bool = False


class SimulatedImpactTestOut(BaseModel):
    test_id: int
    code: str
    title: str
    component_name: str
    current_score: float
    simulated_score: float
    score_delta: float
    current_risk: str
    simulated_risk: str
    current_rank: int
    simulated_rank: int
    rank_delta: int
    impact_trace: list[str]


class ComponentChangeResponseOut(BaseModel):
    simulated: bool
    components: list[ComponentOut]
    affected_tests: list[SimulatedImpactTestOut]


class ExecutionCreateItemIn(BaseModel):
    test_case_id: int
    status: ExecutionStatus
    duration_sec: float = Field(default=0.0, ge=0.0)
    build_version: str = Field(default="local", min_length=1, max_length=64)
    commit_sha: str | None = Field(default=None, max_length=64)
    notes: str = ""
    executed_at: datetime | None = None


class BatchExecutionCreateIn(BaseModel):
    executions: list[ExecutionCreateItemIn] = Field(..., min_length=1)


class ExecutionRecordResultOut(BaseModel):
    recorded: list[TestExecutionOut]
    recalculated_tests: int
    updated_ranks: list[RankedTestOut]


class DashboardKpisOut(BaseModel):
    total_tests: int
    active_tests: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    avg_priority_score: float
    recent_pass_rate: float
    total_executions: int
    changed_components_count: int
    flaky_tests_count: int


class RiskDistributionItemOut(BaseModel):
    risk_level: str
    count: int
    percentage: float


class SuiteTrendPointOut(BaseModel):
    bucket: str
    total_runs: int
    passed: int
    failed: int
    errored: int
    skipped: int
    pass_rate: float
    failure_rate: float
    avg_duration_sec: float


class RankMoverOut(BaseModel):
    test_id: int
    code: str
    title: str
    component_name: str
    priority_score: float
    risk_level: str
    rank_position: int
    previous_rank_position: int | None = None
    rank_delta: int
    trend_label: str


class ComponentHotspotOut(BaseModel):
    component_id: int
    component_name: str
    owner_team: str
    has_recent_change: bool
    change_severity: str
    blast_impact_score: float
    test_count: int
    high_or_critical_tests: int
    avg_priority_score: float


class DashboardOut(BaseModel):
    kpis: DashboardKpisOut
    risk_distribution: list[RiskDistributionItemOut]
    failure_trends: list[SuiteTrendPointOut]
    flaky_alerts: list[RankedTestOut]
    top_movers: list[RankMoverOut]
    component_hotspots: list[ComponentHotspotOut]


SortField = Literal[
    "priority_score",
    "risk_level",
    "duration",
    "code",
    "efficiency",
    "schedule_position",
]
