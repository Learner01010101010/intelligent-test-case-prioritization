"""Service orchestrating DSA scoring, heap ranking, dependency scheduling, and snapshots."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import json

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.config import CONSTANTS
from app.db.models import (
    ChangeSeverity,
    Component,
    ComponentDependency,
    PrioritySnapshot,
    TestCase,
    TestDependency,
    TestExecution,
)
from app.engine.graph import BlastImpact, DependencyGraph
from app.engine.priority_queue import IndexedMaxHeap, PriorityItem
from app.engine.scorer import CHANGE_SEVERITY_MAP, ScoredTestCase, TestScoringInput, score_test_case
from app.engine.sorting import RISK_ORDER, TimeBoxCandidate, merge_sort, select_time_boxed_suite
from app.engine.trends import ExecutionObservation
from app.schemas import (
    DependencyRef,
    FactorBreakdownItem,
    RankedTestOut,
    SimulatedImpactTestOut,
    TestDetailOut,
    TestExecutionOut,
    TimeBoxPlanOut,
    TimeBoxRequestIn,
)


@dataclass
class SuiteGraphContext:
    """Loaded component and test DAGs plus blast-radius results."""

    components_by_id: dict[int, Component]
    component_graph: DependencyGraph
    blast_impacts: dict[int, BlastImpact]
    test_graph: DependencyGraph
    downstream_counts: dict[int, int]
    tests_by_id: dict[int, TestCase]
    executions_by_test: dict[int, list[ExecutionObservation]]
    prereq_ids_by_test: dict[int, list[int]]
    dependent_ids_by_test: dict[int, list[int]]


def build_suite_graph_context(
    db: Session,
    component_overrides: dict[int, tuple[bool, str]] | None = None,
) -> SuiteGraphContext:
    """Load components, active tests, dependency DAGs, and run BFS blast-radius analysis."""
    components = db.query(Component).order_by(Component.id.asc()).all()
    components_by_id = {c.id: c for c in components}

    comp_graph = DependencyGraph()
    for c in components:
        comp_graph.add_node(c.id)
    for edge in db.query(ComponentDependency).all():
        comp_graph.add_edge(edge.component_id, edge.depends_on_component_id, validate_cycle=False)

    changed_sources: dict[int, float] = {}
    for comp in components:
        if component_overrides and comp.id in component_overrides:
            has_change, severity = component_overrides[comp.id]
        else:
            has_change, severity = comp.has_recent_change, comp.change_severity
        if has_change:
            weight = CHANGE_SEVERITY_MAP.get(severity.upper(), 0.0)
            if weight > 0.0:
                changed_sources[comp.id] = weight

    blast_impacts = comp_graph.compute_blast_radius(
        changed_sources, hop_decay=CONSTANTS.blast_radius_hop_decay
    )

    active_tests = (
        db.query(TestCase)
        .options(joinedload(TestCase.component))
        .filter(TestCase.is_active.is_(True))
        .order_by(TestCase.id.asc())
        .all()
    )
    tests_by_id = {t.id: t for t in active_tests}

    test_graph = DependencyGraph()
    for t in active_tests:
        test_graph.add_node(t.id)

    prereq_ids_by_test: dict[int, list[int]] = defaultdict(list)
    dependent_ids_by_test: dict[int, list[int]] = defaultdict(list)
    for edge in db.query(TestDependency).all():
        if edge.test_case_id in tests_by_id and edge.depends_on_test_id in tests_by_id:
            test_graph.add_edge(edge.test_case_id, edge.depends_on_test_id, validate_cycle=False)
            prereq_ids_by_test[edge.test_case_id].append(edge.depends_on_test_id)
            dependent_ids_by_test[edge.depends_on_test_id].append(edge.test_case_id)

    downstream_counts = test_graph.all_downstream_counts()

    executions_by_test: dict[int, list[ExecutionObservation]] = defaultdict(list)
    if tests_by_id:
        all_execs = (
            db.query(TestExecution)
            .filter(TestExecution.test_case_id.in_(list(tests_by_id.keys())))
            .order_by(TestExecution.executed_at.desc())
            .all()
        )
        for ex in all_execs:
            executions_by_test[ex.test_case_id].append(
                ExecutionObservation(
                    status=ex.status,
                    duration_sec=ex.duration_sec,
                    build_version=ex.build_version,
                    executed_at=ex.executed_at,
                )
            )

    return SuiteGraphContext(
        components_by_id=components_by_id,
        component_graph=comp_graph,
        blast_impacts=blast_impacts,
        test_graph=test_graph,
        downstream_counts=downstream_counts,
        tests_by_id=tests_by_id,
        executions_by_test=executions_by_test,
        prereq_ids_by_test=prereq_ids_by_test,
        dependent_ids_by_test=dependent_ids_by_test,
    )


def _score_and_rank_context(
    ctx: SuiteGraphContext,
    component_overrides: dict[int, tuple[bool, str]] | None = None,
) -> tuple[list[ScoredTestCase], dict[int, int], dict[int, int], dict[int, ScoredTestCase]]:
    """Score all tests in ctx, rank via IndexedMaxHeap, and schedule via Kahn+Heap."""
    if not ctx.tests_by_id:
        return [], {}, {}, {}

    comp_names = {cid: c.name for cid, c in ctx.components_by_id.items()}
    comp_severities: dict[int, str] = {}
    for cid, c in ctx.components_by_id.items():
        if component_overrides and cid in component_overrides:
            has_chg, sev = component_overrides[cid]
            comp_severities[cid] = sev if has_chg else ChangeSeverity.NONE.value
        else:
            comp_severities[cid] = (
                c.change_severity if c.has_recent_change else ChangeSeverity.NONE.value
            )

    max_duration = max(
        (t.estimated_duration_sec for t in ctx.tests_by_id.values()), default=0.0
    )
    max_downstream = max(ctx.downstream_counts.values(), default=0)

    scored_by_id: dict[int, ScoredTestCase] = {}
    priority_items: dict[int, PriorityItem] = {}

    for test_id, test in ctx.tests_by_id.items():
        scoring_input = TestScoringInput(
            test_id=test.id,
            code=test.code,
            title=test.title,
            component_id=test.component_id,
            component_name=comp_names.get(test.component_id, "unknown"),
            business_criticality=test.business_criticality,
            estimated_duration_sec=test.estimated_duration_sec,
            executions=ctx.executions_by_test.get(test.id, ()),
            blast_impact=ctx.blast_impacts.get(test.component_id),
            component_names_by_id=comp_names,
            component_severities_by_id=comp_severities,
            downstream_test_count=ctx.downstream_counts.get(test.id, 0),
            max_downstream_test_count=max_downstream,
            max_suite_duration_sec=max_duration,
        )
        scored = score_test_case(scoring_input)
        scored_by_id[test_id] = scored
        priority_items[test_id] = PriorityItem(
            test_id=test_id,
            priority_score=scored.priority_score,
            criticality_rank=scored.criticality_rank,
            recent_failure_count=scored.recent_failure_count,
            estimated_duration_sec=scored.estimated_duration_sec,
        )

    heap = IndexedMaxHeap(priority_items.values())
    heap_ranked = heap.drain_ranked()
    rank_positions = {item.test_id: pos for pos, item in enumerate(heap_ranked, start=1)}

    scheduled_items, unscheduled_ids = ctx.test_graph.schedule_with_priority(priority_items)
    schedule_positions: dict[int, int] = {
        item.test_id: pos for pos, item in enumerate(scheduled_items, start=1)
    }
    next_pos = len(scheduled_items) + 1
    for uid in unscheduled_ids:
        schedule_positions[uid] = next_pos
        next_pos += 1

    ordered_scored = [scored_by_id[item.test_id] for item in heap_ranked]
    return ordered_scored, rank_positions, schedule_positions, scored_by_id


def _latest_snapshots_map(db: Session, test_ids: Sequence[int]) -> dict[int, PrioritySnapshot]:
    """Fetch the most recent PrioritySnapshot per test_case_id."""
    if not test_ids:
        return {}
    subq = (
        db.query(
            PrioritySnapshot.test_case_id,
            func.max(PrioritySnapshot.id).label("max_id"),
        )
        .filter(PrioritySnapshot.test_case_id.in_(list(test_ids)))
        .group_by(PrioritySnapshot.test_case_id)
        .subquery()
    )
    rows = (
        db.query(PrioritySnapshot)
        .join(subq, PrioritySnapshot.id == subq.c.max_id)
        .all()
    )
    return {row.test_case_id: row for row in rows}


def _to_ranked_out(
    test: TestCase,
    snapshot: PrioritySnapshot,
    prereq_ids: list[int],
    dependent_ids: list[int],
) -> RankedTestOut:
    payload = json.loads(snapshot.breakdown_json)
    rank_delta = (
        snapshot.previous_rank_position - snapshot.rank_position
        if snapshot.previous_rank_position is not None
        else 0
    )
    return RankedTestOut(
        test_id=test.id,
        code=test.code,
        title=test.title,
        description=test.description,
        component_id=test.component_id,
        component_name=test.component.name if test.component else "unknown",
        business_criticality=test.business_criticality,
        estimated_duration_sec=test.estimated_duration_sec,
        is_active=test.is_active,
        priority_score=snapshot.priority_score,
        risk_level=snapshot.risk_level,
        rank_position=snapshot.rank_position,
        schedule_position=snapshot.schedule_position,
        previous_rank_position=snapshot.previous_rank_position,
        rank_delta=rank_delta,
        trend_label=payload.get("trend_label", "STABLE"),
        trend_summary=payload.get("trend_summary", ""),
        flip_count=int(payload.get("flip_count", 0)),
        recent_failure_count=int(payload.get("recent_failure_count", 0)),
        consecutive_failures=int(payload.get("consecutive_failures", 0)),
        total_runs=int(payload.get("total_runs", 0)),
        failure_rate=float(payload.get("failure_rate", 0.0)),
        impact_trace=list(payload.get("impact_trace", [])),
        summary_reasons=list(payload.get("summary_reasons", [])),
        factor_breakdown=[
            FactorBreakdownItem(**factor) for factor in payload.get("factor_breakdown", [])
        ],
        prerequisite_ids=sorted(prereq_ids),
        dependent_ids=sorted(dependent_ids),
        calculated_at=snapshot.calculated_at,
    )


def recalculate_all(db: Session) -> list[RankedTestOut]:
    """Recalculate priority scores, heap ranks, and dependency schedule for all active tests."""
    ctx = build_suite_graph_context(db)
    if not ctx.tests_by_id:
        return []

    previous_snaps = _latest_snapshots_map(db, list(ctx.tests_by_id.keys()))
    ordered_scored, rank_positions, schedule_positions, _ = _score_and_rank_context(ctx)
    now = datetime.now(timezone.utc)

    new_snaps: dict[int, PrioritySnapshot] = {}
    for scored in ordered_scored:
        prev = previous_snaps.get(scored.test_id)
        prev_rank = prev.rank_position if prev is not None else None
        snap = PrioritySnapshot(
            test_case_id=scored.test_id,
            priority_score=scored.priority_score,
            risk_level=scored.risk_level.value,
            rank_position=rank_positions[scored.test_id],
            schedule_position=schedule_positions[scored.test_id],
            previous_rank_position=prev_rank,
            breakdown_json=json.dumps(scored.breakdown_to_dict()),
            calculated_at=now,
        )
        db.add(snap)
        new_snaps[scored.test_id] = snap

    db.commit()

    return [
        _to_ranked_out(
            test=ctx.tests_by_id[scored.test_id],
            snapshot=new_snaps[scored.test_id],
            prereq_ids=ctx.prereq_ids_by_test.get(scored.test_id, []),
            dependent_ids=ctx.dependent_ids_by_test.get(scored.test_id, []),
        )
        for scored in ordered_scored
    ]


def update_for_test_executions(
    db: Session,
    affected_test_ids: Sequence[int],
) -> list[RankedTestOut]:
    """Incrementally re-score affected tests, update IndexedMaxHeap in O(log N), and persist."""
    ctx = build_suite_graph_context(db)
    if not ctx.tests_by_id:
        return []

    latest_snaps = _latest_snapshots_map(db, list(ctx.tests_by_id.keys()))
    # Fall back to full recalculation if any active test lacks an initial snapshot.
    if len(latest_snaps) < len(ctx.tests_by_id):
        all_ranked = recalculate_all(db)
        target_set = set(affected_test_ids)
        return [item for item in all_ranked if item.test_id in target_set]

    comp_names = {cid: c.name for cid, c in ctx.components_by_id.items()}
    comp_severities = {
        cid: (c.change_severity if c.has_recent_change else ChangeSeverity.NONE.value)
        for cid, c in ctx.components_by_id.items()
    }
    max_duration = max((t.estimated_duration_sec for t in ctx.tests_by_id.values()), default=0.0)
    max_downstream = max(ctx.downstream_counts.values(), default=0)

    # Seed IndexedMaxHeap from existing latest snapshots.
    heap_items: dict[int, PriorityItem] = {}
    for test_id, test in ctx.tests_by_id.items():
        snap = latest_snaps[test_id]
        payload = json.loads(snap.breakdown_json)
        crit_rank = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}.get(
            test.business_criticality.upper(), 2
        )
        heap_items[test_id] = PriorityItem(
            test_id=test_id,
            priority_score=snap.priority_score,
            criticality_rank=crit_rank,
            recent_failure_count=int(payload.get("recent_failure_count", 0)),
            estimated_duration_sec=test.estimated_duration_sec,
        )

    heap = IndexedMaxHeap(heap_items.values())
    updated_scored: dict[int, ScoredTestCase] = {}
    target_set = set(affected_test_ids) & set(ctx.tests_by_id.keys())

    for test_id in target_set:
        test = ctx.tests_by_id[test_id]
        scored = score_test_case(
            TestScoringInput(
                test_id=test.id,
                code=test.code,
                title=test.title,
                component_id=test.component_id,
                component_name=comp_names.get(test.component_id, "unknown"),
                business_criticality=test.business_criticality,
                estimated_duration_sec=test.estimated_duration_sec,
                executions=ctx.executions_by_test.get(test.id, ()),
                blast_impact=ctx.blast_impacts.get(test.component_id),
                component_names_by_id=comp_names,
                component_severities_by_id=comp_severities,
                downstream_test_count=ctx.downstream_counts.get(test.id, 0),
                max_downstream_test_count=max_downstream,
                max_suite_duration_sec=max_duration,
            )
        )
        updated_scored[test_id] = scored
        new_item = PriorityItem(
            test_id=test_id,
            priority_score=scored.priority_score,
            criticality_rank=scored.criticality_rank,
            recent_failure_count=scored.recent_failure_count,
            estimated_duration_sec=scored.estimated_duration_sec,
        )
        heap_items[test_id] = new_item
        heap.update_priority(new_item)

    ranked_items = heap.drain_ranked()
    new_ranks = {item.test_id: pos for pos, item in enumerate(ranked_items, start=1)}

    scheduled_items, unscheduled_ids = ctx.test_graph.schedule_with_priority(heap_items)
    new_schedules = {item.test_id: pos for pos, item in enumerate(scheduled_items, start=1)}
    next_pos = len(scheduled_items) + 1
    for uid in unscheduled_ids:
        new_schedules[uid] = next_pos
        next_pos += 1

    now = datetime.now(timezone.utc)
    persisted_snaps: dict[int, PrioritySnapshot] = {}
    for item in ranked_items:
        tid = item.test_id
        prev_snap = latest_snaps[tid]
        new_rank = new_ranks[tid]
        new_sched = new_schedules[tid]

        # Persist a snapshot for directly updated tests or any test whose rank/schedule shifted.
        if tid in updated_scored or prev_snap.rank_position != new_rank or prev_snap.schedule_position != new_sched:
            if tid in updated_scored:
                scored = updated_scored[tid]
                score_val = scored.priority_score
                risk_val = scored.risk_level.value
                breakdown_str = json.dumps(scored.breakdown_to_dict())
            else:
                score_val = prev_snap.priority_score
                risk_val = prev_snap.risk_level
                breakdown_str = prev_snap.breakdown_json

            snap = PrioritySnapshot(
                test_case_id=tid,
                priority_score=score_val,
                risk_level=risk_val,
                rank_position=new_rank,
                schedule_position=new_sched,
                previous_rank_position=prev_snap.rank_position,
                breakdown_json=breakdown_str,
                calculated_at=now,
            )
            db.add(snap)
            persisted_snaps[tid] = snap
        else:
            persisted_snaps[tid] = prev_snap

    db.commit()

    return [
        _to_ranked_out(
            test=ctx.tests_by_id[tid],
            snapshot=persisted_snaps[tid],
            prereq_ids=ctx.prereq_ids_by_test.get(tid, []),
            dependent_ids=ctx.dependent_ids_by_test.get(tid, []),
        )
        for tid in [item.test_id for item in ranked_items]
        if tid in target_set
    ]


def ensure_snapshots(db: Session) -> list[RankedTestOut]:
    """Return current ranked tests, computing initial snapshots if missing."""
    active_tests = (
        db.query(TestCase)
        .options(joinedload(TestCase.component))
        .filter(TestCase.is_active.is_(True))
        .all()
    )
    if not active_tests:
        return []

    test_ids = [t.id for t in active_tests]
    latest_snaps = _latest_snapshots_map(db, test_ids)
    if len(latest_snaps) < len(active_tests):
        return recalculate_all(db)

    prereqs: dict[int, list[int]] = defaultdict(list)
    dependents: dict[int, list[int]] = defaultdict(list)
    active_set = set(test_ids)
    for edge in db.query(TestDependency).all():
        if edge.test_case_id in active_set and edge.depends_on_test_id in active_set:
            prereqs[edge.test_case_id].append(edge.depends_on_test_id)
            dependents[edge.depends_on_test_id].append(edge.test_case_id)

    items = [
        _to_ranked_out(
            test=test,
            snapshot=latest_snaps[test.id],
            prereq_ids=prereqs.get(test.id, []),
            dependent_ids=dependents.get(test.id, []),
        )
        for test in active_tests
    ]
    return merge_sort(items, key=lambda x: x.rank_position, reverse=False)


def get_ranked_tests(
    db: Session,
    mode: str = "priority",
    risk_level: str | None = None,
    component_id: int | None = None,
    trend: str | None = None,
    search: str | None = None,
    sort_by: str | None = None,
    descending: bool = True,
) -> list[RankedTestOut]:
    """Query ranked or dependency-scheduled test cases with optional filters & Merge Sort."""
    items = ensure_snapshots(db)

    if risk_level:
        target_risk = risk_level.upper()
        items = [t for t in items if t.risk_level == target_risk]
    if component_id is not None:
        items = [t for t in items if t.component_id == component_id]
    if trend:
        target_trend = trend.upper()
        items = [t for t in items if t.trend_label == target_trend]
    if search:
        q = search.strip().lower()
        items = [
            t
            for t in items
            if q in t.code.lower() or q in t.title.lower() or q in t.component_name.lower()
        ]

    if sort_by:
        extractors = {
            "priority_score": lambda t: (t.priority_score, -t.rank_position),
            "risk_level": lambda t: (RISK_ORDER.get(t.risk_level, 0), t.priority_score),
            "duration": lambda t: (t.estimated_duration_sec, -t.priority_score),
            "code": lambda t: t.code,
            "efficiency": lambda t: (
                t.priority_score / max(0.5, t.estimated_duration_sec),
                t.priority_score,
            ),
            "schedule_position": lambda t: t.schedule_position,
        }
        if sort_by not in extractors:
            raise ValueError(f"Unsupported sort_by field: {sort_by!r}")
        return merge_sort(items, key=extractors[sort_by], reverse=descending)

    if mode == "schedule":
        return merge_sort(items, key=lambda t: t.schedule_position, reverse=False)
    return merge_sort(items, key=lambda t: t.rank_position, reverse=False)


def get_test_detail(db: Session, test_id: int) -> TestDetailOut | None:
    """Return full score breakdown, dependency refs, and execution history for one test."""
    all_ranked = ensure_snapshots(db)
    by_id = {item.test_id: item for item in all_ranked}
    target = by_id.get(test_id)
    if target is None:
        return None

    prereq_refs = [
        DependencyRef(
            id=by_id[pid].test_id,
            code=by_id[pid].code,
            title=by_id[pid].title,
            priority_score=by_id[pid].priority_score,
            risk_level=by_id[pid].risk_level,
        )
        for pid in target.prerequisite_ids
        if pid in by_id
    ]
    dep_refs = [
        DependencyRef(
            id=by_id[did].test_id,
            code=by_id[did].code,
            title=by_id[did].title,
            priority_score=by_id[did].priority_score,
            risk_level=by_id[did].risk_level,
        )
        for did in target.dependent_ids
        if did in by_id
    ]

    recent_execs = (
        db.query(TestExecution)
        .filter(TestExecution.test_case_id == test_id)
        .order_by(TestExecution.executed_at.desc())
        .limit(25)
        .all()
    )
    exec_outs = [
        TestExecutionOut(
            id=ex.id,
            test_case_id=ex.test_case_id,
            test_code=target.code,
            test_title=target.title,
            status=ex.status,
            duration_sec=ex.duration_sec,
            build_version=ex.build_version,
            commit_sha=ex.commit_sha,
            notes=ex.notes,
            executed_at=ex.executed_at,
        )
        for ex in recent_execs
    ]

    return TestDetailOut(
        **target.model_dump(),
        prerequisites=prereq_refs,
        dependents=dep_refs,
        recent_executions=exec_outs,
    )


def plan_time_boxed_execution(db: Session, req: TimeBoxRequestIn) -> TimeBoxPlanOut:
    """Compute an optimal subset of tests that fit within req.budget_sec."""
    ranked = ensure_snapshots(db)
    filtered = ranked
    if req.risk_levels:
        allowed = {r.upper() for r in req.risk_levels}
        filtered = [t for t in filtered if t.risk_level in allowed]
    if req.component_id is not None:
        filtered = [t for t in filtered if t.component_id == req.component_id]

    ranked_by_id = {t.test_id: t for t in ranked}
    candidate_ids = {t.test_id for t in filtered}

    # Include transitive prerequisites if dependency-respecting mode is enabled with filters.
    if req.respect_dependencies and len(candidate_ids) < len(ranked):
        stack = list(candidate_ids)
        while stack:
            curr = stack.pop()
            for pid in ranked_by_id[curr].prerequisite_ids:
                if pid in ranked_by_id and pid not in candidate_ids:
                    candidate_ids.add(pid)
                    stack.append(pid)

    candidates = [
        TimeBoxCandidate(
            test_id=ranked_by_id[tid].test_id,
            code=ranked_by_id[tid].code,
            title=ranked_by_id[tid].title,
            priority_score=ranked_by_id[tid].priority_score,
            risk_level=ranked_by_id[tid].risk_level,
            estimated_duration_sec=ranked_by_id[tid].estimated_duration_sec,
            prerequisite_ids=tuple(ranked_by_id[tid].prerequisite_ids),
        )
        for tid in sorted(candidate_ids)
    ]

    plan = select_time_boxed_suite(
        candidates,
        budget_sec=req.budget_sec,
        respect_dependencies=req.respect_dependencies,
    )
    selected_outs = [ranked_by_id[item.test_id] for item in plan.selected_items]
    return TimeBoxPlanOut(
        selected_items=selected_outs,
        total_duration_sec=plan.total_duration_sec,
        budget_sec=plan.budget_sec,
        budget_utilization_pct=plan.budget_utilization_pct,
        total_priority_score=plan.total_priority_score,
        suite_risk_coverage_pct=plan.suite_risk_coverage_pct,
        excluded_count=plan.excluded_count,
    )


def simulate_component_change_impact(
    db: Session,
    component_overrides: dict[int, tuple[bool, str]],
) -> list[SimulatedImpactTestOut]:
    """Preview priority & rank shifts under simulated component change states without saving."""
    baseline = {t.test_id: t for t in ensure_snapshots(db)}
    ctx = build_suite_graph_context(db, component_overrides=component_overrides)
    ordered_scored, sim_ranks, _, _ = _score_and_rank_context(
        ctx, component_overrides=component_overrides
    )

    affected: list[SimulatedImpactTestOut] = []
    for scored in ordered_scored:
        base = baseline.get(scored.test_id)
        if base is None:
            continue
        sim_rank = sim_ranks[scored.test_id]
        score_delta = round(scored.priority_score - base.priority_score, 2)
        rank_delta = base.rank_position - sim_rank

        if score_delta != 0.0 or rank_delta != 0 or scored.risk_level.value != base.risk_level:
            affected.append(
                SimulatedImpactTestOut(
                    test_id=scored.test_id,
                    code=scored.code,
                    title=base.title,
                    component_name=base.component_name,
                    current_score=base.priority_score,
                    simulated_score=scored.priority_score,
                    score_delta=score_delta,
                    current_risk=base.risk_level,
                    simulated_risk=scored.risk_level.value,
                    current_rank=base.rank_position,
                    simulated_rank=sim_rank,
                    rank_delta=rank_delta,
                    impact_trace=scored.impact_trace,
                )
            )

    return merge_sort(affected, key=lambda x: (abs(x.score_delta), abs(x.rank_delta)), reverse=True)
