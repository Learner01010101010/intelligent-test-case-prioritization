"""Indexed Binary Max-Heap priority queue for test case ranking and dynamic updates."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PriorityItem:
    """Comparable priority entry stored in the IndexedMaxHeap.

    Tie-breaking order (highest priority first):
      1. priority_score (descending, rounded to 6 decimals to avoid float noise)
      2. criticality_rank (descending: CRITICAL=4 > HIGH=3 > MEDIUM=2 > LOW=1)
      3. recent_failure_count (descending)
      4. estimated_duration_sec (ascending: faster tests win ties)
      5. test_id (ascending: deterministic canonical tie-breaker)
    """

    test_id: int
    priority_score: float
    criticality_rank: int = 2
    recent_failure_count: int = 0
    estimated_duration_sec: float = 30.0
    payload: Any = None

    def comparison_key(self) -> tuple[float, int, int, float, int]:
        """Return a tuple ordered so Python tuple comparison yields Max-Heap priority."""
        return (
            round(self.priority_score, 6),
            self.criticality_rank,
            self.recent_failure_count,
            -self.estimated_duration_sec,
            -self.test_id,
        )


class IndexedMaxHeap:
    """Array-backed Binary Max-Heap with an index map for O(log N) priority updates."""

    def __init__(self, items: Iterable[PriorityItem] | None = None) -> None:
        self._heap: list[PriorityItem] = []
        self._index_map: dict[int, int] = {}
        if items is not None:
            self.heapify(items)

    def __len__(self) -> int:
        return len(self._heap)

    def __bool__(self) -> bool:
        return bool(self._heap)

    def __contains__(self, test_id: int) -> bool:
        return test_id in self._index_map

    def heapify(self, items: Iterable[PriorityItem]) -> None:
        """Build the heap in O(N) time using Floyd's bottom-up algorithm."""
        self._heap = []
        self._index_map = {}

        for item in items:
            if item.test_id in self._index_map:
                raise ValueError(f"Duplicate test_id {item.test_id} in heapify input")
            self._index_map[item.test_id] = len(self._heap)
            self._heap.append(item)

        if len(self._heap) <= 1:
            return

        last_parent = (len(self._heap) - 2) // 2
        for idx in range(last_parent, -1, -1):
            self._sift_down(idx)

    def push(self, item: PriorityItem) -> None:
        """Insert a new item in O(log N) time."""
        if item.test_id in self._index_map:
            raise ValueError(f"test_id {item.test_id} already exists in heap; use update_priority")
        idx = len(self._heap)
        self._heap.append(item)
        self._index_map[item.test_id] = idx
        self._sift_up(idx)

    def upsert(self, item: PriorityItem) -> None:
        """Insert or update an existing test_id in O(log N) time."""
        if item.test_id in self._index_map:
            self.update_priority(item)
        else:
            self.push(item)

    def peek(self) -> PriorityItem:
        """Return the highest-priority item in O(1) time without removing it."""
        if not self._heap:
            raise IndexError("peek from empty IndexedMaxHeap")
        return self._heap[0]

    def get(self, test_id: int) -> PriorityItem | None:
        """Return the current PriorityItem for test_id in O(1) time, or None."""
        idx = self._index_map.get(test_id)
        return self._heap[idx] if idx is not None else None

    def pop(self) -> PriorityItem:
        """Remove and return the highest-priority item in O(log N) time."""
        if not self._heap:
            raise IndexError("pop from empty IndexedMaxHeap")

        top = self._heap[0]
        last_idx = len(self._heap) - 1
        if last_idx == 0:
            self._heap.pop()
            del self._index_map[top.test_id]
            return top

        self._swap(0, last_idx)
        self._heap.pop()
        del self._index_map[top.test_id]
        self._sift_down(0)
        return top

    def update_priority(self, item: PriorityItem) -> None:
        """Update an existing item's priority and restore the heap property in O(log N) time."""
        if item.test_id not in self._index_map:
            raise KeyError(f"test_id {item.test_id} not found in heap")

        idx = self._index_map[item.test_id]
        old_key = self._heap[idx].comparison_key()
        new_key = item.comparison_key()
        self._heap[idx] = item

        if new_key > old_key:
            self._sift_up(idx)
        elif new_key < old_key:
            self._sift_down(idx)

    def remove(self, test_id: int) -> PriorityItem:
        """Remove an arbitrary test_id from the heap in O(log N) time."""
        if test_id not in self._index_map:
            raise KeyError(f"test_id {test_id} not found in heap")

        idx = self._index_map[test_id]
        last_idx = len(self._heap) - 1
        removed = self._heap[idx]

        if idx == last_idx:
            self._heap.pop()
            del self._index_map[test_id]
            return removed

        self._swap(idx, last_idx)
        self._heap.pop()
        del self._index_map[test_id]

        # Restored element at idx might violate parent or children invariant.
        self._sift_up(idx)
        self._sift_down(self._index_map[self._heap[idx].test_id])
        return removed

    def top_k(self, k: int) -> list[PriorityItem]:
        """Return up to k highest-priority items in order without mutating this heap."""
        if k <= 0 or not self._heap:
            return []
        clone = self._clone()
        count = min(k, len(clone))
        return [clone.pop() for _ in range(count)]

    def drain_ranked(self) -> list[PriorityItem]:
        """Return all items sorted from highest to lowest priority without mutating this heap."""
        clone = self._clone()
        return [clone.pop() for _ in range(len(clone))]

    def _clone(self) -> "IndexedMaxHeap":
        clone = IndexedMaxHeap()
        clone._heap = self._heap.copy()
        clone._index_map = self._index_map.copy()
        return clone

    def _swap(self, i: int, j: int) -> None:
        if i == j:
            return
        self._heap[i], self._heap[j] = self._heap[j], self._heap[i]
        self._index_map[self._heap[i].test_id] = i
        self._index_map[self._heap[j].test_id] = j

    def _sift_up(self, idx: int) -> None:
        while idx > 0:
            parent = (idx - 1) // 2
            if self._heap[idx].comparison_key() > self._heap[parent].comparison_key():
                self._swap(idx, parent)
                idx = parent
            else:
                break

    def _sift_down(self, idx: int) -> None:
        n = len(self._heap)
        while True:
            left = 2 * idx + 1
            right = 2 * idx + 2
            largest = idx

            if left < n and self._heap[left].comparison_key() > self._heap[largest].comparison_key():
                largest = left
            if (
                right < n
                and self._heap[right].comparison_key() > self._heap[largest].comparison_key()
            ):
                largest = right

            if largest == idx:
                break

            self._swap(idx, largest)
            idx = largest
