"""Service computing dashboard KPIs, risk distribution, trends, movers, and component hotspots."""

from collections import defaultdict

from sqlalchemy.orm import Session

from app.db.models import Component, ComponentDependency, TestCase, TestExecution
from app.engine.sorting import merge_sort
from app.engine.trends import ExecutionObservation, TrendLabel, aggregate_suite_trends
from app.schemas import (
    ComponentDependencyEdgeOut,
    ComponentGraphOut,
    ComponentHotspotOut,
    ComponentOut,
    DashboardKpisOut,
    DashboardOut,
    RankMoverOut,
    RiskDistributionItemOut,
    SuiteTrendPointOut,
)
from app.services import prioritization_service

_RISK_TIERS = ("CRITICAL", "HIGH", "MEDIUM", "LOW")


def get_component_graph_summary(
    db: Session,
    component_overrides: dict[int, tuple[bool, str]] | None = None,
) -> ComponentGraphOut:
    """Build full component graph with BFS blast-impact scores and adjacency IDs."""
    ctx = prioritization_service.build_suite_graph_context(
        db, component_overrides=component_overrides
    )

    test_counts: dict[int, int] = defaultdict(int)
    for test in ctx.tests_by_id.values():
        test_counts[test.component_id] += 1

    comp_outs: list[ComponentOut] = []
    for cid, comp in ctx.components_by_id.items():
        if component_overrides and cid in component_overrides:
            has_chg, sev = component_overrides[cid]
        else:
            has_chg, sev = comp.has_recent_change, comp.change_severity

        blast = ctx.blast_impacts.get(cid)
        comp_outs.append(
            ComponentOut(
                id=comp.id,
                name=comp.name,
                owner_team=comp.owner_team,
                criticality_weight=comp.criticality_weight,
                has_recent_change=has_chg,
                change_severity=sev if has_chg else "NONE",
                last_changed_at=comp.last_changed_at,
                depends_on_ids=sorted(ctx.component_graph.prerequisites_of(cid)),
                dependent_ids=sorted(ctx.component_graph.dependents_of(cid)),
                test_count=test_counts.get(cid, 0),
                blast_impact_score=round(blast.impact_score, 4) if blast else 0.0,
                blast_hop_distance=blast.min_hop_distance if blast else None,
            )
        )

    edges = db.query(ComponentDependency).order_by(ComponentDependency.id.asc()).all()
    edge_outs = [
        ComponentDependencyEdgeOut(
            id=edge.id,
            component_id=edge.component_id,
            component_name=ctx.components_by_id[edge.component_id].name,
            depends_on_component_id=edge.depends_on_component_id,
            depends_on_component_name=ctx.components_by_id[edge.depends_on_component_id].name,
        )
        for edge in edges
        if edge.component_id in ctx.components_by_id
        and edge.depends_on_component_id in ctx.components_by_id
    ]

    return ComponentGraphOut(components=comp_outs, edges=edge_outs)


def get_dashboard_summary(db: Session, group_by: str = "build") -> DashboardOut:
    """Aggregate KPIs, risk distribution, failure trends, flaky alerts, movers, and hotspots."""
    ranked = prioritization_service.ensure_snapshots(db)
    total_tests_count = db.query(TestCase).count()
    active_tests_count = len(ranked)

    counts_by_risk: dict[str, int] = {tier: 0 for tier in _RISK_TIERS}
    for test in ranked:
        counts_by_risk[test.risk_level] = counts_by_risk.get(test.risk_level, 0) + 1

    risk_distribution = [
        RiskDistributionItemOut(
            risk_level=tier,
            count=counts_by_risk[tier],
            percentage=round((counts_by_risk[tier] / active_tests_count) * 100.0, 1)
            if active_tests_count > 0
            else 0.0,
        )
        for tier in _RISK_TIERS
    ]

    avg_score = (
        round(sum(t.priority_score for t in ranked) / active_tests_count, 2)
        if active_tests_count > 0
        else 0.0
    )

    all_execs = db.query(TestExecution).order_by(TestExecution.executed_at.asc()).all()
    observations = [
        ExecutionObservation(
            status=ex.status,
            duration_sec=ex.duration_sec,
            build_version=ex.build_version,
            executed_at=ex.executed_at,
        )
        for ex in all_execs
    ]
    suite_trends = aggregate_suite_trends(observations, group_by=group_by)
    trend_outs = [
        SuiteTrendPointOut(
            bucket=pt.bucket,
            total_runs=pt.total_runs,
            passed=pt.passed,
            failed=pt.failed,
            errored=pt.errored,
            skipped=pt.skipped,
            pass_rate=pt.pass_rate,
            failure_rate=pt.failure_rate,
            avg_duration_sec=pt.avg_duration_sec,
        )
        for pt in suite_trends
    ]

    # Recent pass rate from the latest bucket (or overall if empty).
    recent_pass_rate = (
        round(suite_trends[-1].pass_rate * 100.0, 1) if suite_trends else 0.0
    )

    flaky_tests = merge_sort(
        [t for t in ranked if t.trend_label == TrendLabel.FLAKY.value],
        key=lambda t: (t.flip_count, t.priority_score),
        reverse=True,
    )

    movers_candidates = [
        RankMoverOut(
            test_id=t.test_id,
            code=t.code,
            title=t.title,
            component_name=t.component_name,
            priority_score=t.priority_score,
            risk_level=t.risk_level,
            rank_position=t.rank_position,
            previous_rank_position=t.previous_rank_position,
            rank_delta=t.rank_delta,
            trend_label=t.trend_label,
        )
        for t in ranked
    ]
    top_movers = merge_sort(
        movers_candidates,
        key=lambda m: (abs(m.rank_delta), m.priority_score),
        reverse=True,
    )[:8]

    comp_graph_out = get_component_graph_summary(db)
    tests_by_comp: dict[int, list] = defaultdict(list)
    for t in ranked:
        tests_by_comp[t.component_id].append(t)

    hotspots: list[ComponentHotspotOut] = []
    for comp in comp_graph_out.components:
        comp_tests = tests_by_comp.get(comp.id, [])
        high_crit = sum(1 for t in comp_tests if t.risk_level in {"HIGH", "CRITICAL"})
        comp_avg = (
            round(sum(t.priority_score for t in comp_tests) / len(comp_tests), 2)
            if comp_tests
            else 0.0
        )
        hotspots.append(
            ComponentHotspotOut(
                component_id=comp.id,
                component_name=comp.name,
                owner_team=comp.owner_team,
                has_recent_change=comp.has_recent_change,
                change_severity=comp.change_severity,
                blast_impact_score=comp.blast_impact_score,
                test_count=len(comp_tests),
                high_or_critical_tests=high_crit,
                avg_priority_score=comp_avg,
            )
        )
    hotspots = merge_sort(
        hotspots,
        key=lambda h: (h.blast_impact_score, h.avg_priority_score),
        reverse=True,
    )

    changed_components_count = (
        db.query(Component).filter(Component.has_recent_change.is_(True)).count()
    )

    kpis = DashboardKpisOut(
        total_tests=total_tests_count,
        active_tests=active_tests_count,
        critical_count=counts_by_risk["CRITICAL"],
        high_count=counts_by_risk["HIGH"],
        medium_count=counts_by_risk["MEDIUM"],
        low_count=counts_by_risk["LOW"],
        avg_priority_score=avg_score,
        recent_pass_rate=recent_pass_rate,
        total_executions=len(all_execs),
        changed_components_count=changed_components_count,
        flaky_tests_count=len(flaky_tests),
    )

    return DashboardOut(
        kpis=kpis,
        risk_distribution=risk_distribution,
        failure_trends=trend_outs,
        flaky_alerts=flaky_tests,
        top_movers=top_movers,
        component_hotspots=hotspots,
    )
