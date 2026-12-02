"""Unit tests for DependencyGraph (cycle detection, BFS blast radius, Kahn+Heap scheduler)."""

import pytest

from app.engine.graph import CycleDetectedError, DependencyGraph
from app.engine.priority_queue import PriorityItem


def test_empty_graph_operations() -> None:
    graph = DependencyGraph()
    assert graph.has_cycle() is None
    assert graph.compute_blast_radius({}) == {}
    assert graph.downstream_reachable_count(1) == 0
    assert graph.schedule_with_priority({}) == ([], [])


def test_cycle_detection_rejects_and_rolls_back() -> None:
    graph = DependencyGraph()
    # Self-loop
    with pytest.raises(CycleDetectedError) as exc_self:
        graph.add_edge(1, 1)
    assert exc_self.value.cycle_path == [1, 1]

    # Build chain: 3 depends on 2, 2 depends on 1 (1 -> 2 -> 3)
    graph.add_edge(2, 1)
    graph.add_edge(3, 2)
    assert graph.has_cycle() is None

    # Adding 1 depends on 3 creates cycle 1 -> 2 -> 3 -> 1
    proposed_cycle = graph.would_create_cycle(1, 3)
    assert proposed_cycle == [1, 2, 3, 1]

    with pytest.raises(CycleDetectedError) as exc_cycle:
        graph.add_edge(1, 3)
    assert exc_cycle.value.cycle_path == [1, 2, 3, 1]

    # Graph state must remain clean after rollback
    assert graph.has_cycle() is None
    assert 3 not in graph.prerequisites_of(1)


def test_bfs_blast_radius_single_and_multi_source_decay() -> None:
    graph = DependencyGraph()
    # Component dependency chain: auth(1) -> session(2) -> checkout(3) -> receipt(4)
    # Plus side branch: auth(1) -> profile(5) -> checkout(3) (diamond DAG)
    graph.add_edge(2, 1)
    graph.add_edge(3, 2)
    graph.add_edge(4, 3)
    graph.add_edge(5, 1)
    graph.add_edge(3, 5)

    impacts = graph.compute_blast_radius({1: 1.0}, hop_decay=0.60)
    assert impacts[1].impact_score == 1.0
    assert impacts[1].min_hop_distance == 0
    assert impacts[2].impact_score == 0.60
    assert impacts[5].impact_score == 0.60
    assert impacts[3].impact_score == pytest.approx(0.36)
    assert impacts[3].min_hop_distance == 2
    assert impacts[4].impact_score == pytest.approx(0.216)
    assert impacts[4].min_hop_distance == 3

    # Multi-source with heterogeneous severities:
    # auth(1) MAJOR=1.0 propagates 0.60 to session(2), overriding session(2)'s direct MINOR=0.50
    multi = graph.compute_blast_radius({1: 1.0, 2: 0.5}, hop_decay=0.60)
    assert multi[2].impact_score == 0.60
    assert multi[2].source_id == 1
    assert multi[3].impact_score == pytest.approx(0.36)


def test_downstream_reachable_count_handles_diamond_without_double_counting() -> None:
    graph = DependencyGraph()
    # 1 -> 2, 1 -> 3, 2 -> 4, 3 -> 4
    graph.add_edge(2, 1)
    graph.add_edge(3, 1)
    graph.add_edge(4, 2)
    graph.add_edge(4, 3)

    counts = graph.all_downstream_counts()
    assert counts[1] == 3  # {2, 3, 4}
    assert counts[2] == 1  # {4}
    assert counts[3] == 1  # {4}
    assert counts[4] == 0


def test_dependency_aware_priority_scheduler_kahn_plus_max_heap() -> None:
    graph = DependencyGraph()
    # TC-2 (score 95) depends on TC-1 (score 20)
    # TC-3 (score 80) is independent
    # TC-4 (score 85) depends on TC-1 (score 20)
    graph.add_edge(2, 1)
    graph.add_edge(4, 1)
    graph.add_node(3)

    items = {
        1: PriorityItem(test_id=1, priority_score=20.0),
        2: PriorityItem(test_id=2, priority_score=95.0),
        3: PriorityItem(test_id=3, priority_score=80.0),
        4: PriorityItem(test_id=4, priority_score=85.0),
    }

    scheduled, unscheduled = graph.schedule_with_priority(items)
    assert unscheduled == []
    # Initially ready: {1 (20), 3 (80)} -> pops 3 first, then 1.
    # Unlocking 1 makes {2 (95), 4 (85)} ready -> pops 2, then 4.
    assert [item.test_id for item in scheduled] == [3, 1, 2, 4]


def test_scheduler_reports_cyclic_unscheduled_nodes() -> None:
    graph = DependencyGraph()
    graph.add_edge(1, 2, validate_cycle=False)
    graph.add_edge(2, 1, validate_cycle=False)
    graph.add_node(3)

    items = {
        1: PriorityItem(test_id=1, priority_score=90.0),
        2: PriorityItem(test_id=2, priority_score=80.0),
        3: PriorityItem(test_id=3, priority_score=40.0),
    }
    scheduled, unscheduled = graph.schedule_with_priority(items)
    assert [item.test_id for item in scheduled] == [3]
    assert unscheduled == [1, 2]
