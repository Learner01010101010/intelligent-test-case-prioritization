"""Unit tests for sliding-window test trend detection and suite aggregation."""

from datetime import datetime, timedelta, timezone
import pytest

from app.engine.trends import (
    ExecutionObservation,
    TrendLabel,
    aggregate_suite_trends,
    analyze_test_trend,
)


def _seq(statuses: list[str], build_prefix: str = "v1") -> list[ExecutionObservation]:
    base = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    return [
        ExecutionObservation(
            status=st,
            duration_sec=10.0 + i,
            build_version=f"{build_prefix}.{i}",
            executed_at=base + timedelta(days=i),
        )
        for i, st in enumerate(statuses)
    ]


def test_empty_and_skip_only_history_is_stable() -> None:
    res_empty = analyze_test_trend([])
    assert res_empty.label == TrendLabel.STABLE
    assert res_empty.recent_runs == 0

    res_skip = analyze_test_trend(_seq(["SKIP", "SKIP", "SKIP"]))
    assert res_skip.label == TrendLabel.STABLE
    assert res_skip.recent_runs == 0


def test_degrading_improving_flaky_and_recovered_patterns() -> None:
    degrading = analyze_test_trend(
        _seq(["PASS", "PASS", "PASS", "PASS", "PASS", "PASS", "FAIL", "FAIL", "ERROR", "FAIL"])
    )
    assert degrading.label == TrendLabel.DEGRADING
    assert degrading.failure_rate_delta > 0.25

    improving = analyze_test_trend(
        _seq(["FAIL", "ERROR", "FAIL", "FAIL", "FAIL", "PASS", "PASS", "PASS", "PASS", "PASS"])
    )
    assert improving.label == TrendLabel.IMPROVING
    assert improving.failure_rate_delta < -0.25

    flaky = analyze_test_trend(
        _seq(["PASS", "FAIL", "PASS", "ERROR", "PASS", "FAIL", "PASS", "FAIL"])
    )
    assert flaky.label == TrendLabel.FLAKY
    assert flaky.flip_count >= 3

    # Previously flaky, now 8 consecutive passes -> should NOT be flagged as FLAKY
    recovered = analyze_test_trend(
        _seq(["PASS", "FAIL", "PASS", "FAIL"] + ["PASS"] * 8)
    )
    assert recovered.label in {TrendLabel.STABLE, TrendLabel.IMPROVING}


def test_unsorted_observations_produce_same_trend() -> None:
    chronological = _seq(["PASS", "PASS", "PASS", "PASS", "PASS", "FAIL", "FAIL", "FAIL"])
    reversed_input = list(reversed(chronological))
    assert analyze_test_trend(chronological) == analyze_test_trend(reversed_input)


def test_aggregate_suite_trends_by_build_and_date() -> None:
    obs = _seq(["PASS", "FAIL", "ERROR", "SKIP"])
    # Make first two share build v1.0 & same date
    obs[1] = ExecutionObservation(
        status="FAIL",
        duration_sec=20.0,
        build_version=obs[0].build_version,
        executed_at=obs[0].executed_at + timedelta(hours=1),
    )

    by_build = aggregate_suite_trends(obs, group_by="build")
    assert len(by_build) == 3
    assert by_build[0].bucket == "v1.0"
    assert by_build[0].passed == 1
    assert by_build[0].failed == 1
    assert by_build[0].pass_rate == pytest.approx(0.5)
    assert by_build[0].failure_rate == pytest.approx(0.5)

    by_date = aggregate_suite_trends(obs, group_by="date")
    assert len(by_date) == 3
    assert by_date[0].bucket == "2026-11-01"

    with pytest.raises(ValueError, match="Unsupported group_by"):
        aggregate_suite_trends(obs, group_by="week")
