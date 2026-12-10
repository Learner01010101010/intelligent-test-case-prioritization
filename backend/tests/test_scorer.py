"""Unit tests for the 6-factor 0-100 scoring engine, risk tiers, and explainability."""

from datetime import datetime, timedelta, timezone
import pytest

from app.db.models import BusinessCriticality, RiskLevel
from app.engine.graph import BlastImpact
from app.engine.scorer import TestScoringInput, classify_risk, score_test_case
from app.engine.trends import ExecutionObservation


def _obs(status: str, days_ago: int, duration: float = 10.0) -> ExecutionObservation:
    base = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    return ExecutionObservation(
        status=status,
        duration_sec=duration,
        build_version=f"b-{20 - days_ago}",
        executed_at=base - timedelta(days=days_ago),
    )


def test_risk_classification_thresholds() -> None:
    assert classify_risk(0.0) == RiskLevel.LOW
    assert classify_risk(24.99) == RiskLevel.LOW
    assert classify_risk(25.0) == RiskLevel.MEDIUM
    assert classify_risk(49.99) == RiskLevel.MEDIUM
    assert classify_risk(50.0) == RiskLevel.HIGH
    assert classify_risk(74.99) == RiskLevel.HIGH
    assert classify_risk(75.0) == RiskLevel.CRITICAL
    assert classify_risk(100.0) == RiskLevel.CRITICAL


def test_score_bounds_extreme_high_and_low() -> None:
    max_runs = [_obs("FAIL", days_ago=i) for i in range(20)]
    high_input = TestScoringInput(
        test_id=1,
        code="TC-MAX",
        title="Extreme high risk",
        component_id=1,
        component_name="auth-service",
        business_criticality=BusinessCriticality.CRITICAL.value,
        estimated_duration_sec=0.0,
        executions=max_runs,
        blast_impact=BlastImpact(
            node_id=1,
            impact_score=1.0,
            min_hop_distance=0,
            source_id=1,
            propagation_path=[1],
        ),
        component_names_by_id={1: "auth-service"},
        component_severities_by_id={1: "MAJOR"},
        downstream_test_count=10,
        max_downstream_test_count=10,
        max_suite_duration_sec=120.0,
    )
    high_result = score_test_case(high_input)
    assert 90.0 <= high_result.priority_score <= 100.0
    assert high_result.risk_level == RiskLevel.CRITICAL
    assert len(high_result.factor_breakdown) == 6
    assert high_result.impact_trace == ["auth-service (MAJOR change, d=0)"]

    min_runs = [_obs("PASS", days_ago=i) for i in range(20)]
    low_input = TestScoringInput(
        test_id=2,
        code="TC-MIN",
        title="Extreme low risk",
        component_id=2,
        component_name="docs-ui",
        business_criticality=BusinessCriticality.LOW.value,
        estimated_duration_sec=120.0,
        executions=min_runs,
        blast_impact=None,
        downstream_test_count=0,
        max_downstream_test_count=10,
        max_suite_duration_sec=120.0,
    )
    low_result = score_test_case(low_input)
    assert 0.0 <= low_result.priority_score < 25.0
    assert low_result.risk_level == RiskLevel.LOW
    assert low_result.recent_failure_count == 0


def test_edge_cases_zero_runs_single_test_zero_duration_and_skips() -> None:
    untested = TestScoringInput(
        test_id=3,
        code="TC-NEW",
        title="New untested feature",
        component_id=1,
        component_name="auth-service",
        business_criticality=BusinessCriticality.MEDIUM.value,
        estimated_duration_sec=0.0,
        executions=[_obs("SKIP", days_ago=0)],
        max_suite_duration_sec=0.0,
    )
    res = score_test_case(untested)
    assert 0.0 <= res.priority_score <= 100.0
    freq_factor = next(f for f in res.factor_breakdown if f.key == "failure_frequency")
    assert freq_factor.normalized_value == pytest.approx(0.25)
    assert any("cold-start baseline" in reason for reason in res.summary_reasons)


def test_monotonic_response_to_recency_and_component_hops() -> None:
    base_kwargs = dict(
        test_id=10,
        code="TC-MONO",
        title="Monotonic test",
        component_id=3,
        component_name="checkout-ui",
        business_criticality=BusinessCriticality.HIGH.value,
        estimated_duration_sec=20.0,
        max_suite_duration_sec=100.0,
    )

    all_pass = score_test_case(
        TestScoringInput(**base_kwargs, executions=[_obs("PASS", i) for i in range(6)])
    )
    older_fail = score_test_case(
        TestScoringInput(
            **base_kwargs,
            executions=[_obs("FAIL" if i == 4 else "PASS", i) for i in range(6)],
        )
    )
    latest_fail = score_test_case(
        TestScoringInput(
            **base_kwargs,
            executions=[_obs("FAIL" if i == 0 else "PASS", i) for i in range(6)],
        )
    )
    assert latest_fail.priority_score > older_fail.priority_score > all_pass.priority_score

    hop_2 = score_test_case(
        TestScoringInput(
            **base_kwargs,
            executions=[_obs("PASS", i) for i in range(6)],
            blast_impact=BlastImpact(3, 0.36, 2, 1, [1, 2, 3]),
            component_names_by_id={1: "auth", 2: "cart", 3: "checkout-ui"},
            component_severities_by_id={1: "MAJOR"},
        )
    )
    hop_1 = score_test_case(
        TestScoringInput(
            **base_kwargs,
            executions=[_obs("PASS", i) for i in range(6)],
            blast_impact=BlastImpact(3, 0.60, 1, 1, [1, 3]),
            component_names_by_id={1: "auth", 3: "checkout-ui"},
            component_severities_by_id={1: "MAJOR"},
        )
    )
    hop_0 = score_test_case(
        TestScoringInput(
            **base_kwargs,
            executions=[_obs("PASS", i) for i in range(6)],
            blast_impact=BlastImpact(3, 1.00, 0, 3, [3]),
            component_names_by_id={3: "checkout-ui"},
            component_severities_by_id={3: "MAJOR"},
        )
    )
    assert hop_0.priority_score > hop_1.priority_score > hop_2.priority_score > all_pass.priority_score
    assert hop_2.impact_trace == [
        "auth (MAJOR change, d=0)",
        "cart (propagated, d=1)",
        "checkout-ui (propagated, d=2)",
    ]


def test_scorer_handles_mixed_naive_and_aware_execution_timestamps() -> None:
    plus_2 = timezone(timedelta(hours=2))
    # Unordered mix of naive, UTC-aware, and +02:00 offset timestamps; newest run is FAIL.
    executions = [
        ExecutionObservation("PASS", 10.0, "b1", datetime(2026, 11, 10, 12, 0)),
        ExecutionObservation("FAIL", 10.0, "b3", datetime(2026, 11, 12, 14, 0, tzinfo=plus_2)),
        ExecutionObservation("PASS", 10.0, "b2", datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)),
    ]
    result = score_test_case(
        TestScoringInput(
            test_id=99,
            code="TC-TZ",
            title="Mixed timezone ordering",
            component_id=1,
            component_name="auth-service",
            business_criticality=BusinessCriticality.MEDIUM.value,
            estimated_duration_sec=10.0,
            executions=executions,
            max_suite_duration_sec=60.0,
        )
    )
    assert result.consecutive_failures == 1
    assert result.recent_failure_count == 1
    assert 0.0 <= result.priority_score <= 100.0
