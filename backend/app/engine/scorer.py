"""Six-factor 0-100 test priority scorer, risk classifier, and explainability builder."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math

from app.config import CONSTANTS, WEIGHTS, ScoringConstants, ScoringWeights
from app.db.models import BusinessCriticality, ChangeSeverity, RiskLevel
from app.engine.graph import BlastImpact
from app.engine.trends import (
    DECISIVE_STATUSES,
    FAILURE_STATUSES,
    ExecutionObservation,
    TestTrendResult,
    TrendLabel,
    analyze_test_trend,
    ensure_utc_datetime,
)

CRITICALITY_SCORE_MAP: dict[str, float] = {
    BusinessCriticality.CRITICAL.value: 1.00,
    BusinessCriticality.HIGH.value: 0.75,
    BusinessCriticality.MEDIUM.value: 0.45,
    BusinessCriticality.LOW.value: 0.20,
}

CRITICALITY_RANK_MAP: dict[str, int] = {
    BusinessCriticality.CRITICAL.value: 4,
    BusinessCriticality.HIGH.value: 3,
    BusinessCriticality.MEDIUM.value: 2,
    BusinessCriticality.LOW.value: 1,
}

CHANGE_SEVERITY_MAP: dict[str, float] = {
    ChangeSeverity.MAJOR.value: 1.00,
    ChangeSeverity.MODERATE.value: 0.75,
    ChangeSeverity.MINOR.value: 0.50,
    ChangeSeverity.NONE.value: 0.00,
}


@dataclass(frozen=True)
class TestScoringInput:
    """Normalized domain inputs required to score one test case."""

    __test__ = False
    test_id: int
    code: str
    title: str
    component_id: int
    component_name: str
    business_criticality: str
    estimated_duration_sec: float
    executions: Sequence[ExecutionObservation]
    blast_impact: BlastImpact | None = None
    component_names_by_id: Mapping[int, str] | None = None
    component_severities_by_id: Mapping[int, str] | None = None
    downstream_test_count: int = 0
    max_downstream_test_count: int = 0
    max_suite_duration_sec: float = 0.0


@dataclass(frozen=True)
class FactorContribution:
    """Single scoring factor breakdown for UI visualization and auditability."""

    key: str
    name: str
    raw_metric: str
    normalized_value: float
    weight: float
    points_earned: float
    percentage_of_score: float

    def to_dict(self) -> dict[str, str | float]:
        return {
            "key": self.key,
            "name": self.name,
            "raw_metric": self.raw_metric,
            "normalized_value": self.normalized_value,
            "weight": self.weight,
            "points_earned": self.points_earned,
            "percentage_of_score": self.percentage_of_score,
        }


@dataclass(frozen=True)
class ScoredTestCase:
    """Complete scoring, risk classification, and explainability output."""

    test_id: int
    code: str
    priority_score: float
    risk_level: RiskLevel
    criticality_rank: int
    recent_failure_count: int
    consecutive_failures: int
    total_runs: int
    failure_rate: float
    estimated_duration_sec: float
    trend: TestTrendResult
    factor_breakdown: list[FactorContribution]
    impact_trace: list[str]
    summary_reasons: list[str]

    def breakdown_to_dict(self) -> dict[str, object]:
        """Serialize explainability payload for snapshot persistence and API responses."""
        return {
            "priority_score": self.priority_score,
            "risk_level": self.risk_level.value,
            "trend_label": self.trend.label.value,
            "trend_summary": self.trend.summary,
            "flip_count": self.trend.flip_count,
            "recent_failure_count": self.recent_failure_count,
            "consecutive_failures": self.consecutive_failures,
            "total_runs": self.total_runs,
            "failure_rate": self.failure_rate,
            "factor_breakdown": [factor.to_dict() for factor in self.factor_breakdown],
            "impact_trace": list(self.impact_trace),
            "summary_reasons": list(self.summary_reasons),
        }


def classify_risk(
    priority_score: float,
    constants: ScoringConstants = CONSTANTS,
) -> RiskLevel:
    """Map a 0-100 priority score to its RiskLevel tier."""
    if priority_score >= constants.critical_threshold:
        return RiskLevel.CRITICAL
    if priority_score >= constants.high_threshold:
        return RiskLevel.HIGH
    if priority_score >= constants.medium_threshold:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def _build_impact_trace(
    blast_impact: BlastImpact | None,
    component_names: Mapping[int, str] | None,
    component_severities: Mapping[int, str] | None,
) -> list[str]:
    if blast_impact is None or blast_impact.impact_score <= 0.0:
        return []

    names = component_names or {}
    severities = component_severities or {}
    trace: list[str] = []

    for hop, comp_id in enumerate(blast_impact.propagation_path):
        comp_name = names.get(comp_id, f"component-{comp_id}")
        if hop == 0:
            severity = severities.get(comp_id, "CHANGED")
            trace.append(f"{comp_name} ({severity} change, d=0)")
        else:
            trace.append(f"{comp_name} (propagated, d={hop})")
    return trace


def score_test_case(
    data: TestScoringInput,
    weights: ScoringWeights = WEIGHTS,
    constants: ScoringConstants = CONSTANTS,
) -> ScoredTestCase:
    """Evaluate a test case across 6 normalized factors to produce a 0-100 priority score."""
    newest_first = sorted(
        data.executions,
        key=lambda obs: ensure_utc_datetime(obs.executed_at),
        reverse=True,
    )
    decisive_newest_first = [
        obs for obs in newest_first if obs.status in DECISIVE_STATUSES
    ]

    # 1. Historical Failure Frequency (Laplace-smoothed over last W=20 decisive runs)
    freq_window = decisive_newest_first[: constants.frequency_window]
    total_freq_runs = len(freq_window)
    freq_failures = sum(1 for obs in freq_window if obs.status in FAILURE_STATUSES)
    s_frequency = min(1.0, max(0.0, (freq_failures + 0.5) / (total_freq_runs + 2.0)))

    # 2. Recent Failures & Streak (EWMA lambda=0.65 over last K=8 decisive runs + streak)
    recency_slice = decisive_newest_first[: constants.recency_window]
    consecutive_failures = 0
    for obs in decisive_newest_first:
        if obs.status in FAILURE_STATUSES:
            consecutive_failures += 1
        else:
            break

    recent_failure_count = sum(1 for obs in recency_slice if obs.status in FAILURE_STATUSES)
    if recency_slice:
        lam = constants.recency_decay_lambda
        weighted_sum = 0.0
        weight_total = 0.0
        for idx, obs in enumerate(recency_slice):
            decay_w = lam**idx
            outcome = 1.0 if obs.status in FAILURE_STATUSES else 0.0
            weighted_sum += outcome * decay_w
            weight_total += decay_w
        ewma_score = weighted_sum / weight_total if weight_total > 0 else 0.0
        streak_score = min(1.0, consecutive_failures / max(1, constants.streak_cap))
        s_recency = min(1.0, max(0.0, 0.75 * ewma_score + 0.25 * streak_score))
    else:
        s_recency = 0.0

    # 3. Business Criticality
    criticality_key = data.business_criticality.upper()
    s_criticality = CRITICALITY_SCORE_MAP.get(criticality_key, 0.45)
    criticality_rank = CRITICALITY_RANK_MAP.get(criticality_key, 2)

    # 4. Component Change & Blast-Radius Impact
    if data.blast_impact is not None and data.blast_impact.impact_score > 0.0:
        s_impact = min(1.0, max(0.0, data.blast_impact.impact_score))
    else:
        s_impact = 0.0

    # 5. Execution Time Efficiency (inverse log scale)
    duration = max(0.0, data.estimated_duration_sec)
    max_duration = max(0.0, data.max_suite_duration_sec)
    if duration == 0.0 or max_duration == 0.0:
        s_efficiency = 1.0 if duration == 0.0 else 0.5
    else:
        ratio = math.log1p(duration) / math.log1p(max_duration)
        s_efficiency = min(1.0, max(0.0, 1.0 - min(1.0, ratio)))

    # 6. Dependency Centrality (downstream test fan-out)
    if data.downstream_test_count <= 0:
        s_centrality = 0.0
    else:
        denom = max(1, data.max_downstream_test_count)
        s_centrality = min(1.0, max(0.0, data.downstream_test_count / denom))

    raw_factors = [
        (
            "failure_frequency",
            "Historical Failure Frequency",
            (
                f"{freq_failures}/{total_freq_runs} failures (Laplace baseline)"
                if total_freq_runs > 0
                else "0 runs (0.25 cold-start baseline)"
            ),
            s_frequency,
            weights.failure_frequency,
        ),
        (
            "recent_failures",
            "Recent Failures & Streak",
            (
                f"{recent_failure_count}/{len(recency_slice)} recent fails, streak={consecutive_failures}"
                if recency_slice
                else "No recent runs"
            ),
            s_recency,
            weights.recent_failures_and_streak,
        ),
        (
            "business_criticality",
            "Business Criticality",
            criticality_key,
            s_criticality,
            weights.business_criticality,
        ),
        (
            "component_impact",
            "Component Change Blast Radius",
            (
                f"impact={s_impact:.2f} at d={data.blast_impact.min_hop_distance}"
                if data.blast_impact is not None and s_impact > 0
                else "No upstream component changes"
            ),
            s_impact,
            weights.component_change_impact,
        ),
        (
            "execution_efficiency",
            "Execution Time Efficiency",
            f"{duration:.1f}s est. duration",
            s_efficiency,
            weights.execution_efficiency,
        ),
        (
            "dependency_centrality",
            "Dependency Centrality",
            f"Blocks {data.downstream_test_count} downstream test(s)",
            s_centrality,
            weights.dependency_centrality,
        ),
    ]

    raw_points = [norm * weight for (_, _, _, norm, weight) in raw_factors]
    total_score = round(min(100.0, max(0.0, sum(raw_points))), 2)
    risk_level = classify_risk(total_score, constants)

    factor_breakdown: list[FactorContribution] = []
    for (key, name, raw_metric, norm, weight), pts in zip(raw_factors, raw_points):
        pts_rounded = round(pts, 2)
        pct = round((pts_rounded / total_score) * 100.0, 1) if total_score > 0 else 0.0
        factor_breakdown.append(
            FactorContribution(
                key=key,
                name=name,
                raw_metric=raw_metric,
                normalized_value=round(norm, 4),
                weight=weight,
                points_earned=pts_rounded,
                percentage_of_score=pct,
            )
        )

    impact_trace = _build_impact_trace(
        data.blast_impact,
        data.component_names_by_id,
        data.component_severities_by_id,
    )
    trend = analyze_test_trend(newest_first)

    summary_reasons = _build_summary_reasons(
        data=data,
        trend=trend,
        factor_breakdown=factor_breakdown,
        freq_failures=freq_failures,
        total_freq_runs=total_freq_runs,
        recent_failure_count=recent_failure_count,
        recency_count=len(recency_slice),
        consecutive_failures=consecutive_failures,
    )

    total_all_decisive = len(decisive_newest_first)
    overall_failure_rate = (
        round(
            sum(1 for obs in decisive_newest_first if obs.status in FAILURE_STATUSES)
            / total_all_decisive,
            4,
        )
        if total_all_decisive > 0
        else 0.0
    )

    return ScoredTestCase(
        test_id=data.test_id,
        code=data.code,
        priority_score=total_score,
        risk_level=risk_level,
        criticality_rank=criticality_rank,
        recent_failure_count=recent_failure_count,
        consecutive_failures=consecutive_failures,
        total_runs=len(newest_first),
        failure_rate=overall_failure_rate,
        estimated_duration_sec=duration,
        trend=trend,
        factor_breakdown=factor_breakdown,
        impact_trace=impact_trace,
        summary_reasons=summary_reasons,
    )


def _build_summary_reasons(
    data: TestScoringInput,
    trend: TestTrendResult,
    factor_breakdown: list[FactorContribution],
    freq_failures: int,
    total_freq_runs: int,
    recent_failure_count: int,
    recency_count: int,
    consecutive_failures: int,
) -> list[str]:
    """Generate concise human-readable explanations ordered by factor significance."""
    by_key = {item.key: item for item in factor_breakdown}
    reasons: list[tuple[float, str]] = []

    rec = by_key["recent_failures"]
    if recent_failure_count > 0:
        streak_note = (
            f" (active {consecutive_failures}-run failure streak)"
            if consecutive_failures >= 2
            else ""
        )
        reasons.append(
            (
                rec.points_earned,
                f"Failed {recent_failure_count} of last {recency_count} runs{streak_note} (+{rec.points_earned:.1f} pts)",
            )
        )

    freq = by_key["failure_frequency"]
    if total_freq_runs == 0:
        reasons.append(
            (freq.points_earned, f"Untested case uses cold-start baseline (+{freq.points_earned:.1f} pts)")
        )
    elif freq_failures > 0:
        reasons.append(
            (
                freq.points_earned,
                f"Historical failure rate {freq_failures}/{total_freq_runs} (+{freq.points_earned:.1f} pts)",
            )
        )

    imp = by_key["component_impact"]
    if data.blast_impact is not None and imp.points_earned > 0:
        src_id = data.blast_impact.source_id
        src_name = (data.component_names_by_id or {}).get(src_id, f"component-{src_id}")
        severity = (data.component_severities_by_id or {}).get(src_id, "RECENT")
        hop = data.blast_impact.min_hop_distance
        hop_text = "direct change" if hop == 0 else f"{hop} hop(s) downstream"
        reasons.append(
            (
                imp.points_earned,
                f"Impacted by {severity} change to '{src_name}' ({hop_text}, +{imp.points_earned:.1f} pts)",
            )
        )

    crit = by_key["business_criticality"]
    reasons.append(
        (
            crit.points_earned,
            f"{data.business_criticality.upper()} business criticality on '{data.component_name}' (+{crit.points_earned:.1f} pts)",
        )
    )

    cent = by_key["dependency_centrality"]
    if data.downstream_test_count > 0:
        reasons.append(
            (
                cent.points_earned,
                f"Gatekeeper test blocking {data.downstream_test_count} downstream test(s) (+{cent.points_earned:.1f} pts)",
            )
        )

    eff = by_key["execution_efficiency"]
    if eff.points_earned >= 3.5:
        reasons.append(
            (
                eff.points_earned,
                f"Fast feedback duration ({data.estimated_duration_sec:.0f}s, +{eff.points_earned:.1f} pts)",
            )
        )

    reasons.sort(key=lambda pair: pair[0], reverse=True)
    text_reasons = [text for _, text in reasons]
    if trend.label in {TrendLabel.DEGRADING, TrendLabel.FLAKY, TrendLabel.IMPROVING}:
        text_reasons.append(f"Trend: {trend.label.value} — {trend.summary}")
    return text_reasons
