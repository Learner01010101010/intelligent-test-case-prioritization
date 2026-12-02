"""Custom stable Merge Sort and time-boxed regression suite optimizer."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from app.engine.graph import DependencyGraph
from app.engine.priority_queue import PriorityItem

T = TypeVar("T")

RISK_ORDER: dict[str, int] = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}


def merge_sort(
    items: Sequence[T],
    key: Callable[[T], Any] | None = None,
    reverse: bool = False,
) -> list[T]:
    """Stable O(N log N) Merge Sort preserving input relative order on ties."""
    n = len(items)
    if n <= 1:
        return list(items)

    key_fn = key if key is not None else (lambda x: x)
    decorated = [(key_fn(item), item) for item in items]
    sorted_decorated = _merge_sort_pairs(decorated, reverse=reverse)
    return [item for _, item in sorted_decorated]


def _merge_sort_pairs(
    pairs: list[tuple[Any, T]],
    reverse: bool,
) -> list[tuple[Any, T]]:
    n = len(pairs)
    if n <= 1:
        return pairs

    mid = n // 2
    left = _merge_sort_pairs(pairs[:mid], reverse=reverse)
    right = _merge_sort_pairs(pairs[mid:], reverse=reverse)
    return _merge_pairs(left, right, reverse=reverse)


def _merge_pairs(
    left: list[tuple[Any, T]],
    right: list[tuple[Any, T]],
    reverse: bool,
) -> list[tuple[Any, T]]:
    merged: list[tuple[Any, T]] = []
    i = 0
    j = 0
    len_l = len(left)
    len_r = len(right)

    while i < len_l and j < len_r:
        left_key = left[i][0]
        right_key = right[j][0]

        # On equal keys, always pick from left to guarantee strict stability.
        if (not reverse and left_key <= right_key) or (reverse and left_key >= right_key):
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1

    if i < len_l:
        merged.extend(left[i:])
    if j < len_r:
        merged.extend(right[j:])
    return merged


@dataclass(frozen=True)
class TimeBoxCandidate:
    """Candidate test case evaluated for time-budgeted regression execution."""

    test_id: int
    code: str
    title: str
    priority_score: float
    risk_level: str
    estimated_duration_sec: float
    prerequisite_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class TimeBoxPlan:
    """Selected subset of tests maximizing risk coverage within a time budget."""

    selected_items: list[TimeBoxCandidate]
    total_duration_sec: float
    budget_sec: float
    budget_utilization_pct: float
    total_priority_score: float
    suite_risk_coverage_pct: float
    excluded_count: int


def sort_candidates_by_criteria(
    candidates: Sequence[TimeBoxCandidate],
    sort_by: str = "priority_score",
    descending: bool = True,
) -> list[TimeBoxCandidate]:
    """Sort candidates via stable merge_sort across supported analytics columns."""
    extractors: dict[str, Callable[[TimeBoxCandidate], Any]] = {
        "priority_score": lambda c: (c.priority_score, -c.estimated_duration_sec, -c.test_id),
        "risk_level": lambda c: (RISK_ORDER.get(c.risk_level, 0), c.priority_score, -c.test_id),
        "duration": lambda c: (c.estimated_duration_sec, -c.priority_score, c.test_id),
        "code": lambda c: c.code,
        "efficiency": lambda c: (
            c.priority_score / max(0.5, c.estimated_duration_sec),
            c.priority_score,
        ),
    }
    if sort_by not in extractors:
        raise ValueError(f"Unsupported sort_by field: {sort_by!r}")

    return merge_sort(candidates, key=extractors[sort_by], reverse=descending)


def select_time_boxed_suite(
    candidates: Sequence[TimeBoxCandidate],
    budget_sec: float,
    respect_dependencies: bool = True,
) -> TimeBoxPlan:
    """Select an optimal subset of tests that fits within budget_sec.

    - When respect_dependencies=False: solves 0/1 Knapsack DP (integer-second resolution,
      automatically quantizing if budget_sec > 7200) to maximize total priority_score.
    - When respect_dependencies=True: evaluates prerequisite closures greedily by
      risk-score-per-second density, then orders the selected subset topologically
      via DependencyGraph.schedule_with_priority.
    """
    if budget_sec <= 0.0 or not candidates:
        return TimeBoxPlan(
            selected_items=[],
            total_duration_sec=0.0,
            budget_sec=max(0.0, budget_sec),
            budget_utilization_pct=0.0,
            total_priority_score=0.0,
            suite_risk_coverage_pct=0.0,
            excluded_count=len(candidates),
        )

    total_suite_score = sum(max(0.0, c.priority_score) for c in candidates)
    by_id = {c.test_id: c for c in candidates}

    if not respect_dependencies:
        chosen = _knapsack_select(candidates, budget_sec)
        chosen = merge_sort(chosen, key=lambda c: (c.priority_score, -c.estimated_duration_sec), reverse=True)
    else:
        chosen = _dependency_aware_select(by_id, budget_sec)

    total_dur = round(sum(c.estimated_duration_sec for c in chosen), 2)
    total_score = round(sum(c.priority_score for c in chosen), 2)
    util_pct = round((total_dur / budget_sec) * 100.0, 1) if budget_sec > 0 else 0.0
    coverage_pct = (
        round((total_score / total_suite_score) * 100.0, 1) if total_suite_score > 0 else 0.0
    )

    return TimeBoxPlan(
        selected_items=chosen,
        total_duration_sec=total_dur,
        budget_sec=round(budget_sec, 2),
        budget_utilization_pct=min(100.0, util_pct),
        total_priority_score=total_score,
        suite_risk_coverage_pct=min(100.0, coverage_pct),
        excluded_count=len(candidates) - len(chosen),
    )


def _knapsack_select(
    candidates: Sequence[TimeBoxCandidate],
    budget_sec: float,
) -> list[TimeBoxCandidate]:
    """0/1 Knapsack dynamic programming over quantized time slots."""
    eligible = [c for c in candidates if 0.0 < c.estimated_duration_sec <= budget_sec]
    if not eligible:
        return []

    step = 1.0 if budget_sec <= 3600 else max(1.0, budget_sec / 3600.0)
    capacity = int(budget_sec // step)
    if capacity <= 0:
        return []

    # Scale durations up (ceil) so selected duration never exceeds real budget_sec.
    weights = [max(1, int((c.estimated_duration_sec + step - 1e-9) // step)) for c in eligible]
    values = [c.priority_score for c in eligible]

    n = len(eligible)
    dp: list[list[float]] = [[0.0] * (capacity + 1) for _ in range(n + 1)]

    for i in range(1, n + 1):
        w = weights[i - 1]
        v = values[i - 1]
        prev_row = dp[i - 1]
        curr_row = dp[i]
        for cap in range(capacity + 1):
            best = prev_row[cap]
            if w <= cap:
                candidate_val = prev_row[cap - w] + v
                if candidate_val > best:
                    best = candidate_val
            curr_row[cap] = best

    chosen: list[TimeBoxCandidate] = []
    cap = capacity
    for i in range(n, 0, -1):
        if dp[i][cap] != dp[i - 1][cap]:
            chosen.append(eligible[i - 1])
            cap -= weights[i - 1]
    chosen.reverse()
    return chosen


def _collect_prerequisite_closure(
    target_id: int,
    by_id: dict[int, TimeBoxCandidate],
    already_selected: set[int],
) -> set[int] | None:
    """Return target_id and all unselected transitive prerequisites, or None if missing."""
    needed: set[int] = set()
    stack = [target_id]
    while stack:
        curr = stack.pop()
        if curr in already_selected or curr in needed:
            continue
        candidate = by_id.get(curr)
        if candidate is None:
            return None
        needed.add(curr)
        for prereq_id in candidate.prerequisite_ids:
            if prereq_id not in already_selected and prereq_id not in needed:
                stack.append(prereq_id)
    return needed


def _dependency_aware_select(
    by_id: dict[int, TimeBoxCandidate],
    budget_sec: float,
) -> list[TimeBoxCandidate]:
    """Greedily pick highest score-density dependency closures within budget_sec."""
    selected_ids: set[int] = set()
    remaining_budget = budget_sec

    while True:
        best_closure: set[int] | None = None
        best_rank_key: tuple[float, float, int] = (-1.0, -1.0, 0)

        for test_id in sorted(by_id.keys()):
            if test_id in selected_ids:
                continue
            closure = _collect_prerequisite_closure(test_id, by_id, selected_ids)
            if not closure:
                continue
            closure_cost = sum(by_id[cid].estimated_duration_sec for cid in closure)
            if closure_cost > remaining_budget + 1e-9:
                continue

            closure_score = sum(by_id[cid].priority_score for cid in closure)
            density = closure_score / max(0.5, closure_cost)
            rank_key = (density, closure_score, -test_id)
            if rank_key > best_rank_key:
                best_rank_key = rank_key
                best_closure = closure

        if best_closure is None:
            break

        selected_ids.update(best_closure)
        remaining_budget -= sum(by_id[cid].estimated_duration_sec for cid in best_closure)

    if not selected_ids:
        return []

    graph = DependencyGraph()
    items: dict[int, PriorityItem] = {}
    for tid in selected_ids:
        cand = by_id[tid]
        graph.add_node(tid)
        items[tid] = PriorityItem(
            test_id=tid,
            priority_score=cand.priority_score,
            estimated_duration_sec=cand.estimated_duration_sec,
        )
    for tid in selected_ids:
        for prereq_id in by_id[tid].prerequisite_ids:
            if prereq_id in selected_ids:
                graph.add_edge(tid, prereq_id, validate_cycle=False)

    scheduled, _ = graph.schedule_with_priority(items)
    return [by_id[item.test_id] for item in scheduled]
