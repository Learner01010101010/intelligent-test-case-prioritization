"""Sliding-window failure trend and flakiness analyzer."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum


class TrendLabel(StrEnum):
    """Execution stability and direction classification."""

    DEGRADING = "DEGRADING"
    IMPROVING = "IMPROVING"
    FLAKY = "FLAKY"
    STABLE = "STABLE"


FAILURE_STATUSES = frozenset({"FAIL", "ERROR"})
DECISIVE_STATUSES = frozenset({"PASS", "FAIL", "ERROR"})


def ensure_utc_datetime(dt: datetime) -> datetime:
    """Normalize a naive or offset-aware datetime to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class ExecutionObservation:
    """Lightweight immutable view of a test execution record."""

    status: str
    duration_sec: float
    build_version: str
    executed_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "executed_at", ensure_utc_datetime(self.executed_at))


@dataclass(frozen=True)
class TestTrendResult:
    """Trend classification and rolling metrics for a single test case."""

    __test__ = False
    label: TrendLabel
    recent_failure_rate: float
    baseline_failure_rate: float
    failure_rate_delta: float
    flip_count: int
    recent_runs: int
    baseline_runs: int
    summary: str


@dataclass(frozen=True)
class SuiteTrendPoint:
    """Aggregated suite execution metrics for a single build or calendar date."""

    bucket: str
    total_runs: int
    passed: int
    failed: int
    errored: int
    skipped: int
    pass_rate: float
    failure_rate: float
    avg_duration_sec: float


def _count_status_flips(outcomes: Sequence[bool]) -> int:
    """Count adjacent PASS <-> FAIL transitions in a chronological boolean failure sequence."""
    if len(outcomes) < 2:
        return 0
    return sum(1 for i in range(1, len(outcomes)) if outcomes[i] != outcomes[i - 1])


def analyze_test_trend(
    executions: Sequence[ExecutionObservation],
    recent_window: int = 5,
    baseline_window: int = 10,
) -> TestTrendResult:
    """Classify a test's failure trend using sliding-window comparison and flip detection.

    Args:
        executions: Execution observations in any chronological order.
        recent_window: Number of most recent decisive runs in the active window.
        baseline_window: Number of preceding decisive runs in the baseline window.
    """
    ordered = sorted(executions, key=lambda obs: ensure_utc_datetime(obs.executed_at))
    decisive = [obs.status in FAILURE_STATUSES for obs in ordered if obs.status in DECISIVE_STATUSES]

    if not decisive:
        return TestTrendResult(
            label=TrendLabel.STABLE,
            recent_failure_rate=0.0,
            baseline_failure_rate=0.0,
            failure_rate_delta=0.0,
            flip_count=0,
            recent_runs=0,
            baseline_runs=0,
            summary="No decisive execution history yet",
        )

    recent = decisive[-recent_window:]
    baseline_end = max(0, len(decisive) - recent_window)
    baseline_start = max(0, baseline_end - baseline_window)
    baseline = decisive[baseline_start:baseline_end]

    recent_rate = sum(1 for failed in recent if failed) / len(recent)
    baseline_rate = (
        sum(1 for failed in baseline if failed) / len(baseline) if baseline else recent_rate
    )
    delta = round(recent_rate - baseline_rate, 4)

    # Evaluate flakiness over a recent bounded span so older instability does not mask recovery.
    flaky_span = decisive[-max(recent_window, 8) :]
    flips_in_span = _count_status_flips(flaky_span)
    flip_rate = flips_in_span / max(1, len(flaky_span) - 1)
    recent_has_mixed_outcomes = 0 < sum(1 for f in flaky_span if f) < len(flaky_span)

    if (
        len(flaky_span) >= 4
        and recent_has_mixed_outcomes
        and flips_in_span >= 3
        and flip_rate >= 0.35
    ):
        label = TrendLabel.FLAKY
        summary = f"Flaky behavior ({flips_in_span} status flips in last {len(flaky_span)} runs)"
    elif (len(baseline) >= 2 and delta >= 0.25) or (
        len(baseline) < 2 and len(recent) >= 2 and recent_rate >= 0.60 and recent[-1]
    ):
        label = TrendLabel.DEGRADING
        summary = (
            f"Failure rate climbed from {baseline_rate:.0%} to {recent_rate:.0%} in recent runs"
            if len(baseline) >= 2
            else f"Elevated recent failure rate ({recent_rate:.0%})"
        )
    elif len(baseline) >= 2 and delta <= -0.25:
        label = TrendLabel.IMPROVING
        summary = f"Failure rate improved from {baseline_rate:.0%} to {recent_rate:.0%}"
    else:
        label = TrendLabel.STABLE
        summary = (
            f"Consistent {recent_rate:.0%} failure rate across recent runs"
            if recent_rate > 0
            else "Consistently passing across recent runs"
        )

    return TestTrendResult(
        label=label,
        recent_failure_rate=round(recent_rate, 4),
        baseline_failure_rate=round(baseline_rate, 4),
        failure_rate_delta=delta,
        flip_count=flips_in_span,
        recent_runs=len(recent),
        baseline_runs=len(baseline),
        summary=summary,
    )


def aggregate_suite_trends(
    executions: Sequence[ExecutionObservation],
    group_by: str = "build",
) -> list[SuiteTrendPoint]:
    """Aggregate suite-wide pass/failure trends chronologically by build or date.

    Args:
        executions: All execution observations across the suite.
        group_by: 'build' (groups by build_version) or 'date' (YYYY-MM-DD UTC date).
    """
    if group_by not in {"build", "date"}:
        raise ValueError(f"Unsupported group_by mode: {group_by!r}; expected 'build' or 'date'")

    if not executions:
        return []

    buckets: dict[str, list[ExecutionObservation]] = defaultdict(list)
    earliest_seen: dict[str, datetime] = {}

    for obs in executions:
        executed_utc = ensure_utc_datetime(obs.executed_at)
        key = (
            obs.build_version
            if group_by == "build"
            else executed_utc.date().isoformat()
        )
        buckets[key].append(obs)
        if key not in earliest_seen or executed_utc < earliest_seen[key]:
            earliest_seen[key] = executed_utc

    ordered_keys = sorted(buckets.keys(), key=lambda k: (earliest_seen[k], k))
    points: list[SuiteTrendPoint] = []

    for key in ordered_keys:
        group = buckets[key]
        total = len(group)
        passed = sum(1 for o in group if o.status == "PASS")
        failed = sum(1 for o in group if o.status == "FAIL")
        errored = sum(1 for o in group if o.status == "ERROR")
        skipped = sum(1 for o in group if o.status == "SKIP")
        decisive_total = passed + failed + errored

        pass_rate = round(passed / decisive_total, 4) if decisive_total > 0 else 0.0
        failure_rate = round((failed + errored) / decisive_total, 4) if decisive_total > 0 else 0.0
        avg_duration = round(sum(o.duration_sec for o in group) / total, 2)

        points.append(
            SuiteTrendPoint(
                bucket=key,
                total_runs=total,
                passed=passed,
                failed=failed,
                errored=errored,
                skipped=skipped,
                pass_rate=pass_rate,
                failure_rate=failure_rate,
                avg_duration_sec=avg_duration,
            )
        )

    return points
