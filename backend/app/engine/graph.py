"""Directed Acyclic Graph (DAG) algorithms for component impact and test scheduling."""

from collections import deque
from dataclasses import dataclass

from app.engine.priority_queue import IndexedMaxHeap, PriorityItem


class CycleDetectedError(ValueError):
    """Raised when a dependency edge creates a cycle in a DAG."""

    def __init__(self, cycle_path: list[int]) -> None:
        self.cycle_path = cycle_path
        formatted = " -> ".join(str(node) for node in cycle_path)
        super().__init__(f"Cycle detected in dependency graph: {formatted}")


@dataclass(frozen=True)
class BlastImpact:
    """Propagated component change impact computed via BFS."""

    node_id: int
    impact_score: float
    min_hop_distance: int
    source_id: int
    propagation_path: list[int]


class DependencyGraph:
    """Directed graph modeling dependency relationships and downstream propagation.

    Edge semantics:
      add_edge(node_id, depends_on_id) means `node_id` depends on `depends_on_id`.
      - prerequisites[node_id] contains `depends_on_id` (what node_id needs first).
      - dependents[depends_on_id] contains `node_id` (who is impacted when depends_on_id changes or passes).
    """

    def __init__(self) -> None:
        self._nodes: set[int] = set()
        self._prerequisites: dict[int, set[int]] = {}
        self._dependents: dict[int, set[int]] = {}

    @property
    def nodes(self) -> set[int]:
        """Return a copy of all registered node IDs."""
        return set(self._nodes)

    def add_node(self, node_id: int) -> None:
        """Ensure node_id exists in the graph."""
        if node_id not in self._nodes:
            self._nodes.add(node_id)
            self._prerequisites[node_id] = set()
            self._dependents[node_id] = set()

    def prerequisites_of(self, node_id: int) -> set[int]:
        """Return direct prerequisites of node_id."""
        return set(self._prerequisites.get(node_id, ()))

    def dependents_of(self, node_id: int) -> set[int]:
        """Return direct downstream dependents of node_id."""
        return set(self._dependents.get(node_id, ()))

    def add_edge(self, node_id: int, depends_on_id: int, validate_cycle: bool = True) -> None:
        """Add a directed dependency edge: node_id depends on depends_on_id."""
        if node_id == depends_on_id:
            raise CycleDetectedError([node_id, depends_on_id])

        self.add_node(node_id)
        self.add_node(depends_on_id)

        if depends_on_id in self._prerequisites[node_id]:
            return

        self._prerequisites[node_id].add(depends_on_id)
        self._dependents[depends_on_id].add(node_id)

        if validate_cycle:
            cycle = self.has_cycle()
            if cycle is not None:
                self._prerequisites[node_id].remove(depends_on_id)
                self._dependents[depends_on_id].remove(node_id)
                raise CycleDetectedError(cycle)

    def remove_edge(self, node_id: int, depends_on_id: int) -> None:
        """Remove an existing dependency edge if present."""
        if node_id in self._prerequisites:
            self._prerequisites[node_id].discard(depends_on_id)
        if depends_on_id in self._dependents:
            self._dependents[depends_on_id].discard(node_id)

    def has_cycle(self) -> list[int] | None:
        """Run 3-color DFS across dependents edges to detect any cycle and return its path."""
        white, gray, black = 0, 1, 2
        color: dict[int, int] = {node: white for node in self._nodes}
        stack: list[int] = []

        def dfs(curr: int) -> list[int] | None:
            color[curr] = gray
            stack.append(curr)

            for nxt in sorted(self._dependents[curr]):
                if color[nxt] == gray:
                    cycle_start = stack.index(nxt)
                    return stack[cycle_start:] + [nxt]
                if color[nxt] == white:
                    found = dfs(nxt)
                    if found is not None:
                        return found

            stack.pop()
            color[curr] = black
            return None

        for node in sorted(self._nodes):
            if color[node] == white:
                cycle = dfs(node)
                if cycle is not None:
                    return cycle
        return None

    def would_create_cycle(self, node_id: int, depends_on_id: int) -> list[int] | None:
        """Check whether adding (node_id depends on depends_on_id) introduces a cycle."""
        if node_id == depends_on_id:
            return [node_id, depends_on_id]
        if node_id not in self._nodes or depends_on_id not in self._nodes:
            return None

        # Adding depends_on_id -> node_id creates a cycle iff node_id can already reach depends_on_id.
        visited: set[int] = {node_id}
        parent: dict[int, int | None] = {node_id: None}
        queue: deque[int] = deque([node_id])

        while queue:
            curr = queue.popleft()
            if curr == depends_on_id:
                path: list[int] = []
                cursor: int | None = curr
                while cursor is not None:
                    path.append(cursor)
                    cursor = parent[cursor]
                path.reverse()
                return path + [node_id]

            for nxt in sorted(self._dependents[curr]):
                if nxt not in visited:
                    visited.add(nxt)
                    parent[nxt] = curr
                    queue.append(nxt)

        return None

    def compute_blast_radius(
        self,
        changed_sources: dict[int, float],
        hop_decay: float = 0.60,
    ) -> dict[int, BlastImpact]:
        """Compute downstream impact scores using BFS from changed source nodes.

        Args:
            changed_sources: mapping of source node_id -> base severity in [0.0, 1.0].
            hop_decay: multiplicative decay per downstream hop (0 < hop_decay <= 1).

        Returns:
            Mapping of impacted node_id -> BlastImpact choosing the maximum propagated
            impact across all changed sources (tie-breaking on smaller hop distance).
        """
        if not changed_sources:
            return {}

        best_impacts: dict[int, BlastImpact] = {}

        for source_id, base_severity in sorted(changed_sources.items()):
            if source_id not in self._nodes or base_severity <= 0.0:
                continue

            clamped_severity = min(1.0, max(0.0, base_severity))
            queue: deque[tuple[int, int, list[int]]] = deque([(source_id, 0, [source_id])])
            visited: set[int] = {source_id}

            while queue:
                curr, dist, path = queue.popleft()
                impact = round(clamped_severity * (hop_decay**dist), 6)

                existing = best_impacts.get(curr)
                if (
                    existing is None
                    or impact > existing.impact_score
                    or (impact == existing.impact_score and dist < existing.min_hop_distance)
                ):
                    best_impacts[curr] = BlastImpact(
                        node_id=curr,
                        impact_score=impact,
                        min_hop_distance=dist,
                        source_id=source_id,
                        propagation_path=path,
                    )

                for nxt in sorted(self._dependents[curr]):
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append((nxt, dist + 1, path + [nxt]))

        return best_impacts

    def downstream_reachable_count(self, node_id: int) -> int:
        """Count unique downstream nodes reachable from node_id via BFS."""
        if node_id not in self._nodes:
            return 0

        visited: set[int] = {node_id}
        queue: deque[int] = deque([node_id])
        count = 0

        while queue:
            curr = queue.popleft()
            for nxt in self._dependents[curr]:
                if nxt not in visited:
                    visited.add(nxt)
                    count += 1
                    queue.append(nxt)

        return count

    def all_downstream_counts(self) -> dict[int, int]:
        """Compute downstream reachable count for every node in the graph."""
        return {node_id: self.downstream_reachable_count(node_id) for node_id in self._nodes}

    def schedule_with_priority(
        self,
        items: dict[int, PriorityItem],
    ) -> tuple[list[PriorityItem], list[int]]:
        """Schedule nodes respecting prerequisites using Kahn's algorithm + IndexedMaxHeap.

        At every step, among all tests whose prerequisites have already been scheduled,
        the test with the highest PriorityItem comparison key is selected next.

        Returns:
            (scheduled_items, unscheduled_ids) where unscheduled_ids is empty for any valid DAG.
        """
        if not items:
            return [], []

        active_ids = set(items.keys())
        in_degree: dict[int, int] = {}
        for node_id in active_ids:
            prereqs = self._prerequisites.get(node_id, set()) & active_ids
            in_degree[node_id] = len(prereqs)

        ready_heap = IndexedMaxHeap(
            items[node_id] for node_id, deg in in_degree.items() if deg == 0
        )

        scheduled: list[PriorityItem] = []
        scheduled_ids: set[int] = set()

        while ready_heap:
            current = ready_heap.pop()
            scheduled.append(current)
            scheduled_ids.add(current.test_id)

            for dep_id in self._dependents.get(current.test_id, set()):
                if dep_id not in active_ids:
                    continue
                in_degree[dep_id] -= 1
                if in_degree[dep_id] == 0:
                    ready_heap.push(items[dep_id])

        unscheduled = sorted(active_ids - scheduled_ids)
        return scheduled, unscheduled
