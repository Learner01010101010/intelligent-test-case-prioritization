"""Unit tests for IndexedMaxHeap priority queue implementation."""

import pytest

from app.engine.priority_queue import IndexedMaxHeap, PriorityItem


def test_empty_heap_behavior() -> None:
    heap = IndexedMaxHeap()
    assert len(heap) == 0
    assert not heap
    assert 1 not in heap
    assert heap.get(1) is None
    assert heap.top_k(3) == []
    assert heap.drain_ranked() == []

    with pytest.raises(IndexError):
        heap.peek()
    with pytest.raises(IndexError):
        heap.pop()


def test_heapify_and_drain_order() -> None:
    items = [
        PriorityItem(test_id=1, priority_score=42.5),
        PriorityItem(test_id=2, priority_score=88.0),
        PriorityItem(test_id=3, priority_score=15.0),
        PriorityItem(test_id=4, priority_score=91.25),
        PriorityItem(test_id=5, priority_score=67.0),
    ]
    heap = IndexedMaxHeap(items)

    assert len(heap) == 5
    assert heap.peek().test_id == 4
    ranked_ids = [item.test_id for item in heap.drain_ranked()]
    assert ranked_ids == [4, 2, 5, 1, 3]
    # drain_ranked must be non-destructive
    assert len(heap) == 5
    assert [item.test_id for item in heap.top_k(2)] == [4, 2]


def test_heapify_rejects_duplicate_ids() -> None:
    items = [
        PriorityItem(test_id=10, priority_score=50.0),
        PriorityItem(test_id=10, priority_score=70.0),
    ]
    with pytest.raises(ValueError, match="Duplicate test_id"):
        IndexedMaxHeap(items)


def test_deterministic_composite_tie_breaking() -> None:
    items = [
        # Same score, lower criticality
        PriorityItem(
            test_id=1,
            priority_score=70.0,
            criticality_rank=2,
            recent_failure_count=5,
            estimated_duration_sec=5.0,
        ),
        # Same score & criticality, fewer failures
        PriorityItem(
            test_id=2,
            priority_score=70.0,
            criticality_rank=4,
            recent_failure_count=1,
            estimated_duration_sec=5.0,
        ),
        # Same score, criticality & failures, slower duration
        PriorityItem(
            test_id=3,
            priority_score=70.0,
            criticality_rank=4,
            recent_failure_count=3,
            estimated_duration_sec=40.0,
        ),
        # Exact tie with test_id=5, but lower test_id wins
        PriorityItem(
            test_id=4,
            priority_score=70.0,
            criticality_rank=4,
            recent_failure_count=3,
            estimated_duration_sec=10.0,
        ),
        PriorityItem(
            test_id=5,
            priority_score=70.0,
            criticality_rank=4,
            recent_failure_count=3,
            estimated_duration_sec=10.0,
        ),
    ]
    heap = IndexedMaxHeap(items)
    ordered_ids = [heap.pop().test_id for _ in range(len(items))]
    assert ordered_ids == [4, 5, 3, 2, 1]


def test_push_update_priority_increase_and_decrease() -> None:
    heap = IndexedMaxHeap()
    heap.push(PriorityItem(test_id=1, priority_score=30.0))
    heap.push(PriorityItem(test_id=2, priority_score=60.0))
    heap.push(PriorityItem(test_id=3, priority_score=45.0))
    assert heap.peek().test_id == 2

    # Increase test 1 above all others
    heap.update_priority(PriorityItem(test_id=1, priority_score=95.0))
    assert heap.peek().test_id == 1
    assert heap.get(1) is not None and heap.get(1).priority_score == 95.0

    # Decrease test 1 below all others
    heap.update_priority(PriorityItem(test_id=1, priority_score=10.0))
    assert heap.peek().test_id == 2
    assert [item.test_id for item in heap.drain_ranked()] == [2, 3, 1]

    with pytest.raises(ValueError):
        heap.push(PriorityItem(test_id=2, priority_score=10.0))
    with pytest.raises(KeyError):
        heap.update_priority(PriorityItem(test_id=999, priority_score=50.0))


def test_upsert_and_remove_middle_node() -> None:
    heap = IndexedMaxHeap(
        [
            PriorityItem(test_id=i, priority_score=float(i * 10))
            for i in range(1, 8)
        ]
    )
    heap.upsert(PriorityItem(test_id=8, priority_score=55.0))
    heap.upsert(PriorityItem(test_id=3, priority_score=85.0))
    assert heap.peek().test_id == 3

    removed = heap.remove(5)
    assert removed.test_id == 5
    assert 5 not in heap
    assert heap.get(5) is None

    # Verify remaining drain order is strictly non-increasing
    drained = heap.drain_ranked()
    assert [item.test_id for item in drained] == [3, 7, 6, 8, 4, 2, 1]

    with pytest.raises(KeyError):
        heap.remove(5)
