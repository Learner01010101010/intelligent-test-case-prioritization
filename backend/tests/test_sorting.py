"""Unit tests for stable Merge Sort, multi-criteria sorting, and time-boxed selection."""

import pytest

from app.engine.sorting import (
    TimeBoxCandidate,
    merge_sort,
    select_time_boxed_suite,
    sort_candidates_by_criteria,
)


def test_merge_sort_edge_cases_and_stability() -> None:
    assert merge_sort([]) == []
    assert merge_sort([42]) == [42]
    assert merge_sort([5, 1, 4, 2, 8, 5]) == [1, 2, 4, 5, 5, 8]
    assert merge_sort([5, 1, 4, 2, 8], reverse=True) == [8, 5, 4, 2, 1]

    # Verify strict stability in both ascending and descending modes
    records = [
        (70, "first"),
        (90, "top-a"),
        (70, "second"),
        (90, "top-b"),
        (70, "third"),
    ]
    asc = merge_sort(records, key=lambda r: r[0], reverse=False)
    assert [tag for _, tag in asc] == ["first", "second", "third", "top-a", "top-b"]

    desc = merge_sort(records, key=lambda r: r[0], reverse=True)
    assert [tag for _, tag in desc] == ["top-a", "top-b", "first", "second", "third"]


def test_multi_criteria_candidate_sorting() -> None:
    cands = [
        TimeBoxCandidate(1, "TC-02", "Slow critical", 80.0, "CRITICAL", 60.0),
        TimeBoxCandidate(2, "TC-01", "Fast high", 70.0, "HIGH", 10.0),
        TimeBoxCandidate(3, "TC-03", "Medium", 40.0, "MEDIUM", 20.0),
    ]
    by_eff = sort_candidates_by_criteria(cands, sort_by="efficiency", descending=True)
    assert [c.code for c in by_eff] == ["TC-01", "TC-03", "TC-02"]

    by_code = sort_candidates_by_criteria(cands, sort_by="code", descending=False)
    assert [c.code for c in by_code] == ["TC-01", "TC-02", "TC-03"]

    with pytest.raises(ValueError, match="Unsupported sort_by"):
        sort_candidates_by_criteria(cands, sort_by="unknown")


def test_time_boxed_knapsack_maximizes_score_within_budget() -> None:
    # Budget = 10s: picking (5s, 45) + (5s, 45) = 90 beats picking (9s, 75)
    cands = [
        TimeBoxCandidate(1, "TC-1", "Big", 75.0, "CRITICAL", 9.0),
        TimeBoxCandidate(2, "TC-2", "Fast A", 45.0, "MEDIUM", 5.0),
        TimeBoxCandidate(3, "TC-3", "Fast B", 45.0, "MEDIUM", 5.0),
        TimeBoxCandidate(4, "TC-4", "Too slow", 99.0, "CRITICAL", 25.0),
    ]
    plan = select_time_boxed_suite(cands, budget_sec=10.0, respect_dependencies=False)
    assert plan.total_duration_sec <= 10.0
    assert plan.total_priority_score == pytest.approx(90.0)
    assert {c.test_id for c in plan.selected_items} == {2, 3}
    assert plan.excluded_count == 2


def test_time_boxed_dependency_aware_selection_respects_prereqs_and_budget() -> None:
    # TC-2 (score 90, 10s) depends on TC-1 (score 20, 10s) -> total closure 20s
    # TC-3 (score 60, 12s) is independent
    cands = [
        TimeBoxCandidate(1, "TC-1", "Login", 20.0, "LOW", 10.0, prerequisite_ids=()),
        TimeBoxCandidate(2, "TC-2", "Checkout", 90.0, "CRITICAL", 10.0, prerequisite_ids=(1,)),
        TimeBoxCandidate(3, "TC-3", "Search", 60.0, "HIGH", 12.0, prerequisite_ids=()),
    ]
    # With budget=22s, TC-2 closure (1+2, 20s, density=5.5/s) wins over TC-3 (12s, density=5.0/s)
    plan = select_time_boxed_suite(cands, budget_sec=22.0, respect_dependencies=True)
    assert plan.total_duration_sec <= 22.0
    # Prerequisite TC-1 must precede TC-2 in topological order
    assert [c.test_id for c in plan.selected_items] == [1, 2]

    # With budget=0 or empty list
    empty_plan = select_time_boxed_suite(cands, budget_sec=0.0)
    assert empty_plan.selected_items == []
    assert empty_plan.excluded_count == 3
