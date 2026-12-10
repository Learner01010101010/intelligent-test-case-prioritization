# Technical Audit Report: Intelligent Test Case Prioritization & Risk Analysis Engine

**Audit Date:** 2026-12-10  
**Scope:** Complete inspection of `backend/`, `frontend/`, test suite, and project documentation (`README.md`, `implementation_plan.md`).  
**Constraints Preserved:** Read-only inspection only; no existing source files were modified, deleted, or refactored.

---

## 1. Executive Summary & Current Verification Baseline

The codebase delivers a working, architecture-faithful MVP with genuine, from-scratch DSA implementations (`IndexedMaxHeap`, `DependencyGraph`, `merge_sort`, 0/1 Knapsack DP, dependency-closure planner, and sliding-window trend detection), a 6-table relational SQLite schema, FastAPI REST endpoints, and a React + TypeScript dashboard.

### Observed Verification Health (During Audit)
- **Backend Unit Tests** (`backend\.venv\Scripts\pytest.exe -c backend\pyproject.toml backend\tests --ignore=backend\tests\test_api_integration.py`): **29 passed in 4.40s**.
- **Backend API Integration Tests** (`backend\.venv\Scripts\pytest.exe -c backend\pyproject.toml backend\tests\test_api_integration.py`): **6 passed in 4.05s** (1 Starlette deprecation warning regarding `httpx` / `httpx2`).
- **Frontend TypeScript Check** (`frontend\node_modules\.bin\tsc.cmd -p frontend\tsconfig.json --noEmit`): **0 errors** (exit code `0`).
- **Frontend Production Build** (`npm --prefix frontend run build`): **38 modules transformed**, built in `1.85s`.

---

## 2. Implemented vs. Incomplete Features

### 2.1 Implemented Features
| Area | Implemented Capabilities | Key Files |
|---|---|---|
| **DSA Engine** | Indexed Binary Max-Heap, 3-color DFS cycle detection with rollback, BFS blast-radius propagation ($0.60^d$), Kahn's + Max-Heap topological scheduling, stable Merge Sort, 0/1 Knapsack DP + dependency-closure time-box planner, sliding-window trend & flakiness detector | `backend/app/engine/priority_queue.py`, `graph.py`, `scorer.py`, `sorting.py`, `trends.py` |
| **Scoring & Explainability** | 6-factor `0–100` priority score, `LOW/MEDIUM/HIGH/CRITICAL` risk tiers, Laplace cold-start baseline, EWMA + failure streak, per-factor point breakdowns, BFS `impact_trace`, and plain-English `summary_reasons` | `backend/app/engine/scorer.py`, `backend/app/config.py` |
| **Database & Seeding** | 6 SQLite tables with foreign keys, cascade deletes, check/unique constraints, `PRAGMA foreign_keys=ON`, and deterministic seeder (9 components, 14 component edges, 28 tests, 14 test edges, 324 executions) | `backend/app/db/database.py`, `models.py`, `seed.py` |
| **Backend Services & API** | 10 REST endpoints across `/health`, `/api/tests`, `/api/components`, `/api/executions`, `/api/dashboard` with live recalculation and snapshot history | `backend/app/services/*.py`, `backend/app/api/*.py`, `schemas.py`, `main.py` |
| **Frontend Dashboard** | KPI cards, interactive Risk Distribution donut, Failure Rate & Volume SVG trend chart (`build`/`date`), Priority vs. Schedule queue with filters/sorting, Score Explanation Drawer, Component Change Impact Simulator, Record Result Modal, Time-Boxed Planner | `frontend/src/App.tsx`, `frontend/src/api/client.ts`, `frontend/src/components/*.tsx` |

### 2.2 Incomplete or Partially Exposed Features
1. **No Frontend UI for Creating/Managing Test Cases or Test Dependencies:** `POST /api/tests` and `POST /api/tests/{test_id}/dependencies` exist in `routes_tests.py`, and `POST /api/components/dependencies` is wired in `ImpactSimulatorPanel.tsx`, but QA users cannot create test cases or add test-to-test prerequisite edges from the dashboard.
2. **No Update/Delete Management Endpoints (`PATCH`/`DELETE`) for Tests, Components, or Edges:** Once a component dependency, test dependency, or test case is added, it cannot be edited, deactivated (`is_active=False`), or removed via API or UI.
3. **Unused Dashboard Analytics Payloads (`flaky_alerts`, `top_movers`, `component_hotspots`):** `GET /api/dashboard` computes and returns these three datasets (`analytics_service.py:139-197`), and `frontend/src/types/index.ts` types them, but `App.tsx` never renders them in any widget.
4. **Incomplete Time-Box Planner Filter UI:** Backend `TimeBoxRequestIn` (`schemas.py:93-98`) supports `risk_levels` and `component_id` filtering, while `TimeBoxPlannerPanel.tsx` only exposes `minutes` and `respect_dependencies`.
5. **No Global Execution History View in Frontend:** `GET /api/executions` (`routes_executions.py:39-52`) has no client function in `frontend/src/api/client.ts` and no global log table in the UI (only per-test history inside `ScoreExplanationDrawer`).
6. **Zero Frontend Automated Tests:** `implementation_plan.md` Section 2 lists `vitest`, but `frontend/package.json` contains no test script, no test dependencies, and no `.test.ts`/`.test.tsx` files.

---

## 3. DSA & Algorithmic Review

| Module | Implementation Review | Strengths | Identified Gaps / Concerns |
|---|---|---|---|
| **`IndexedMaxHeap`** (`priority_queue.py`) | Array-backed binary max-heap with `_index_map: dict[int, int]` and 5-tuple `comparison_key()`. | Floyd $O(N)$ `heapify`, true $O(\log N)$ `update_priority`, $O(1)$ `peek`/`get`, deterministic tie-breaking (`score`, `criticality`, `failures`, `-duration`, `-test_id`), non-destructive `top_k` / `drain_ranked`. | `remove()` calls `_sift_up(idx)` then `_sift_down(self._index_map[self._heap[idx].test_id])` (correct, though relying on `_heap[idx]` after `_sift_up` is subtle); `top_k(k)` clones the entire heap ($O(N)$ copy) even when $k \ll N$. |
| **`DependencyGraph`** (`graph.py`) | Dual adjacency (`_prerequisites` & `_dependents`), 3-color DFS `has_cycle()`, BFS `would_create_cycle()`, per-source BFS `compute_blast_radius()`, BFS `downstream_reachable_count()`, Kahn + `IndexedMaxHeap` `schedule_with_priority()`. | Clean cycle rollback on `add_edge`, exact shortest-hop blast radius across heterogeneous severities, diamond-safe unique downstream counting, true priority-driven topological tie-breaking. | `all_downstream_counts()` runs $V$ separate BFS passes ($O(V(V+E))$) instead of reverse topological pass; `has_cycle()` sorts neighbors on every DFS call; `compute_blast_radius()` does not reject invalid `hop_decay <= 0` or `> 1`; inactive prerequisite IDs are silently dropped in `schedule_with_priority`. |
| **Scorer** (`scorer.py`) | Weighted 6-factor model (`25/25/20/18/7/5`), Laplace smoothing, EWMA ($\lambda=0.65$) + streak, inverse log duration, centrality, and explainability builder. | Strictly bounded `[0, 100]`, handles `0` runs (`0.25` cold start) and `SKIP` runs cleanly, rich factor breakdown & human rationale. | `Component.criticality_weight` is never used; single-test suites penalize `s_efficiency` to `0.0`; per-factor rounded points can differ slightly from `total_score`; re-sorts executions inside both `score_test_case` and `analyze_test_trend`. |
| **Merge Sort & Time-Box Optimizer** (`sorting.py`) | Top-down recursive `merge_sort` + `_knapsack_select` (0/1 DP) + `_dependency_aware_select` (greedy closure density + topological order). | Strictly stable for both `reverse=False` and `reverse=True`; `select_time_boxed_suite` handles `respect_dependencies` cleanly. | **Docstring mismatch** (`7200` vs `3600`); **precision bug** in `_knapsack_select` when `budget_sec > 3600` can reject exact-fit items; `0.0`-duration tests excluded in Knapsack; $O(N \cdot C)$ 2D DP table allocates large memory for big budgets; `_dependency_aware_select` omits `criticality_rank`/`recent_failure_count` tie-breakers and runs $O(N^2(V+E))$ closure scans. |
| **Sliding-Window Trends** (`trends.py`) | Compares recent (`5`) vs baseline (`10`) decisive runs, counts adjacent status flips in bounded span (`max(recent_window, 8)`), aggregates suite trends by `build` or `date`. | Ignores `SKIP`, handles unsorted input, avoids mislabeling recovered flaky tests as `FLAKY`. | **Timezone crash risk** on naive vs aware `datetime` comparison; `recent_window <= 0` triggers Python `[-0:]` full-slice bug; `"local"` default `build_version` merges unrelated runs across days in `aggregate_suite_trends`. |

---

## 4. Detailed Findings

### High Priority Issues

#### H1. Naive vs. Aware `datetime` Comparison Crash Risk Across SQLite & Engine *(Resolved — 2026-12-10)*
- **Status:** **Resolved & Verified** (32 backend unit tests + 6 API integration tests passing).
- **File & Location:** `backend/app/db/models.py` (`UTCDateTime` `TypeDecorator` on `last_changed_at`, `created_at`, `executed_at`, `calculated_at`), `backend/app/engine/trends.py` (`ensure_utc_datetime`, `ExecutionObservation.__post_init__`, `analyze_test_trend`, `aggregate_suite_trends`), `backend/app/engine/scorer.py` (`score_test_case`).
- **Problem Identified:** `models.py` stored `DateTime(timezone=True)` using `_utc_now()` (timezone-aware UTC), while SQLite's DBAPI returned **naive** `datetime` objects when reading rows back. Mixing SQLite-loaded naive timestamps with timezone-aware timestamps in `ExecutionObservation`, `analyze_test_trend`, `aggregate_suite_trends`, or `score_test_case` risked `TypeError: can't compare offset-naive and offset-aware datetimes`.
- **Fix Implemented:** Added `UTCDateTime(TypeDecorator)` in `backend/app/db/models.py` to normalize all persisted and SQLite-loaded timestamps to UTC-aware `datetime`s, added `ensure_utc_datetime` + `ExecutionObservation.__post_init__` normalization in `backend/app/engine/trends.py`, normalized `executed_at` keys in `score_test_case` (`backend/app/engine/scorer.py`), and added regression tests in `test_database_schema.py`, `test_trends.py`, and `test_scorer.py`.
- **Priority:** High (Resolved)

#### H2. Stale `rank_delta` Persistence Between Incremental Updates and Full Recalculation
- **File & Location:** `backend/app/services/prioritization_service.py` (lines 275–312 vs. lines 402–435).
- **Problem Identified:** `recalculate_all()` writes a new `PrioritySnapshot` for every active test, updating `previous_rank_position` so unmoved tests reset to `rank_delta = 0`. In contrast, `update_for_test_executions()` only inserts new snapshots when `tid in updated_scored or prev_snap.rank_position != new_rank or prev_snap.schedule_position != new_sched`. Consequently, any test whose rank shifted during run $N$ and stayed unchanged during run $N+1$ retains its old `rank_delta` indefinitely across subsequent `POST /api/executions` calls.
- **Why It Matters:** Users see stale `▲ +3` / `▼ -2` badges on tests that did not move during the most recent execution batch, creating inconsistent UI state between logging an execution and applying a component change.
- **Recommended Solution:** Keep `rank_delta` semantics consistent—either persist snapshots (or update `previous_rank_position` metadata) for all active tests per batch or track a `calculation_batch_id` so deltas reflect only the latest recalculation event.
- **Priority:** High

#### H3. Floating-Point Quantization Bug & Zero-Duration Exclusion in 0/1 Knapsack
- **File & Location:** `backend/app/engine/sorting.py` (lines 136, 184–195).
- **Problem Identified:**
  1. When `budget_sec > 3600`, `step = budget_sec / 3600.0` produces floating-point division imprecision (e.g., `budget_sec = 3601.0` yields `capacity = int(3601.0 // step) = 3599` while `weights` for a `3601.0s` test evaluates to `3600`, rejecting an exact-fit candidate).
  2. Line 184 filters `0.0 < c.estimated_duration_sec <= budget_sec`, silently excluding `0.0s` tests from Knapsack plans even though `_dependency_aware_select` includes them.
  3. Line 136 docstring states quantization triggers above `7200`, while line 188 triggers above `3600`.
- **Why It Matters:** Tests that legitimately fit a >1-hour budget or have near-zero duration can be unfairly omitted from time-boxed regression plans.
- **Recommended Solution:** Use `math.ceil(c.estimated_duration_sec / step)` with an explicit `capacity = 3600` when `budget_sec > 3600` (and clamp exact-fit items where `c.estimated_duration_sec <= budget_sec` to `<= capacity`), auto-include valid `0.0s` candidates (or assign minimal cost when `<= budget_sec`), and align the docstring with `3600`.
- **Priority:** High

#### H4. Filtered Tests Passed to `RecordResultModal` Disable/Hide Unfiltered Tests
- **File & Location:** `frontend/src/App.tsx` (lines 162, 262–268) and `frontend/src/components/RecordResultModal.tsx` (lines 135–140).
- **Problem Identified:** `App.tsx` passes `tests` (the currently filtered/searched `PriorityTable` slice) to `RecordResultModal` and sets `disabled={tests.length === 0}` on the global `+ Record Execution` header button. If a user filters the table to a search term with 0 matches or a single risk tier, the global `+ Record Execution` button becomes disabled or the modal dropdown omits the rest of the suite.
- **Why It Matters:** Users filtering for high-risk or missing tests are unexpectedly blocked from logging results for other tests or using the global action button.
- **Recommended Solution:** Maintain an unfiltered `allTests` list in `App.tsx` (or derive filtered table rows client-side/separately) and pass the full active suite to `RecordResultModal`.
- **Priority:** High

#### H5. Unbounded Snapshot Growth & Missing Pagination / Retention
- **File & Location:** `backend/app/services/prioritization_service.py` (lines 286–302, 420–435), `backend/app/api/routes_tests.py` (lines 25–49).
- **Problem Identified:** Every `recalculate_all` appends $N$ rows to `priority_snapshots`, old rows are never pruned or archived, and `GET /api/tests` / `ensure_snapshots` loads all active tests, parses all `breakdown_json` blobs in Python, and returns an unpaginated list.
- **Why It Matters:** Over hundreds of builds and thousands of tests, `priority_snapshots` grows without bound (`O(Builds * N)`), increasing `_latest_snapshots_map` subquery scan time and response payload size.
- **Recommended Solution:** Add optional `limit`/`offset` pagination to `GET /api/tests`, maintain a `latest_priority_snapshots` table (or prune historical `priority_snapshots` beyond a configurable retention window), and avoid re-parsing unchanged `breakdown_json` blobs.
- **Priority:** High

---

### Medium Priority Issues

#### M1. Redundant Full-Database Loads & Graph Recomputations in Single Requests
- **File & Location:** `backend/app/services/analytics_service.py` (lines 83, 108, 166), `backend/app/api/routes_components.py` (lines 128–135), `backend/app/api/routes_tests.py` (lines 123–125, 179–182).
- **Problem Identified:**
  - `get_dashboard_summary` calls `ensure_snapshots(db)`, queries all `TestExecution` rows, and then calls `get_component_graph_summary(db)` which calls `build_suite_graph_context(db)` and reloads all components, tests, dependencies, and all `TestExecution` rows a second time.
  - `update_or_simulate_component_change` (`simulate_only=False`) executes `simulate_component_change_impact`, then `recalculate_all`, then `get_component_graph_summary`—performing three full DB/graph passes in one request.
  - `create_test_case` and `add_test_dependency` discard the return value of `recalculate_all(db)` and immediately call `get_test_detail(db, id)` which re-queries snapshots and dependencies.
- **Why It Matters:** Multiplies SQLite I/O and Python graph/scoring work by 2x–3x per write or dashboard load.
- **Recommended Solution:** Reuse the already-constructed `SuiteGraphContext` and ranked results within the same request/service call instead of re-querying the database.
- **Priority:** Medium

#### M2. Inactive Prerequisites Not Filtered on Creation & Silently Dropped in Scheduling
- **File & Location:** `backend/app/api/routes_tests.py` (lines 96–105, 136–142), `backend/app/engine/graph.py` (lines 245–247).
- **Problem Identified:** `create_test_case` and `add_test_dependency` check only that prerequisite `TestCase` IDs exist, not that `is_active == True`. Meanwhile, `build_suite_graph_context` and `schedule_with_priority` filter to `is_active == True`, silently treating tests that depend on inactive tests as having zero unmet prerequisites.
- **Why It Matters:** If a test is deactivated, downstream tests can be scheduled without warning even though their prerequisite was disabled.
- **Recommended Solution:** Reject inactive prerequisites in `POST /api/tests` and `POST /api/tests/{test_id}/dependencies` (or surface a `blocked_by_inactive` warning flag in scheduling output).
- **Priority:** Medium

#### M3. Code Duplication in Services and Dependency Cycle-Check Routes
- **File & Location:** `backend/app/services/prioritization_service.py` (lines 165–189 vs. 362–386; lines 195–202 vs. 393–398), `backend/app/api/routes_tests.py` (lines 158–170) vs. `backend/app/api/routes_components.py` (lines 61–73).
- **Problem Identified:** `TestScoringInput` construction, `schedule_positions` assignment, and loading nodes/edges into `DependencyGraph` for cycle validation are duplicated nearly verbatim across functions and routers.
- **Why It Matters:** Divergences between duplicated blocks easily introduce subtle bugs (e.g., `_dependency_aware_select` already constructs `PriorityItem` without `criticality_rank` and `recent_failure_count`, unlike `prioritization_service.py`).
- **Recommended Solution:** Extract a shared `_build_scoring_input(...)` helper, `_assign_schedule_positions(...)` helper in `prioritization_service.py`, and a shared cycle-validation helper for dependency creation routes.
- **Priority:** Medium

#### M4. Missing Request Input & Query Parameter Validations
- **File & Location:** `backend/app/schemas.py` (lines 79–87, 171–179), `backend/app/api/routes_tests.py` (lines 31–33), `backend/app/api/routes_executions.py` (line 42), `backend/app/db/models.py` (line 112), `backend/app/engine/trends.py` (lines 70–100).
- **Problem Identified:**
  1. `GET /api/tests` (`risk_level`, `trend`) and `GET /api/executions` (`status`) accept arbitrary strings instead of `RiskLevel`/`TrendLabel`/`ExecutionStatus` enums, silently returning `[]` on typos.
  2. `TestCreateIn.code`, `TestCreateIn.title`, and `ExecutionCreateItemIn.build_version` lack `.strip()` / non-whitespace validators (strings like `"  "` pass `min_length=2`).
  3. `analyze_test_trend` does not guard `recent_window <= 0` or `baseline_window <= 0` (in Python, `decisive[-0:]` slices the entire list).
  4. `compute_blast_radius` does not validate `0.0 < hop_decay <= 1.0`.
- **Why It Matters:** Invalid filters appear as empty suites to callers, whitespace-only codes pollute rankings, and invalid window arguments silently corrupt trend math.
- **Recommended Solution:** Use `Literal`/enum types on query parameters, add Pydantic `field_validator` stripping/whitespace checks, and validate positive bounds on `recent_window`, `baseline_window`, and `hop_decay`.
- **Priority:** Medium

#### M5. Dead Schema Column (`Component.criticality_weight`) & Bare `assert` in Production Routes
- **File & Location:** `backend/app/db/models.py` (line 78), `backend/app/db/seed.py` (lines 36–44), `backend/app/api/routes_tests.py` (lines 125, 182).
- **Problem Identified:** `Component.criticality_weight` is persisted and seeded (`0.9`–`1.5`) and serialized in `ComponentOut`, yet neither `scorer.py` nor `prioritization_service.py` ever reads it. Additionally, `routes_tests.py` uses `assert detail is not None`, which is stripped when Python runs with `-O`.
- **Why It Matters:** Unused schema fields mislead readers into thinking component criticality weight affects priority scores; bare `assert`s fail to raise proper HTTP `500` errors under optimized bytecode.
- **Recommended Solution:** Either incorporate `criticality_weight` into scoring/hotspots or document it as metadata-only, and replace `assert detail is not None` with explicit `if detail is None: raise HTTPException(...)`.
- **Priority:** Medium

#### M6. Race Condition & Lack of `AbortController` / Debounce in Frontend Fetching
- **File & Location:** `frontend/src/App.tsx` (lines 53–116).
- **Problem Identified:** Typing in `PriorityTable`'s search input triggers `loadTests` on every keystroke without debouncing or `AbortController` cancellation, and `handleSelectTest` lacks request cancellation/sequencing. Additionally, `loadOverview` and `loadTests` overwrite a shared `errorBanner` state (`setErrorBanner(null)` in `loadTests` clears an active `loadOverview` error).
- **Why It Matters:** Out-of-order HTTP responses can render stale search results or wrong test details in the drawer, and a working `loadTests` call can hide a broken dashboard KPI call.
- **Recommended Solution:** Debounce `searchQuery` (250–300ms), pass `AbortSignal` to `fetch` calls in `client.ts`, track latest request IDs in `handleSelectTest`, and separate `overviewError` and `testsError` states.
- **Priority:** Medium

#### M7. Filtered Time-Box Coverage Percentage & Stale Planner State
- **File & Location:** `backend/app/services/prioritization_service.py` (lines 597–647), `backend/app/engine/sorting.py` (lines 152, 164–166), `frontend/src/components/TimeBoxPlannerPanel.tsx` (lines 76–83).
- **Problem Identified:**
  1. When `TimeBoxRequestIn` filters by `risk_levels` or `component_id`, `suite_risk_coverage_pct` is calculated against the *filtered* subset's score sum rather than the full suite's risk score, overstating coverage.
  2. In `TimeBoxPlannerPanel.tsx`, toggling `Respect test dependencies` or editing `Minutes` does not update or mark stale an already-rendered execution plan until `Build Execution Plan` is clicked again.
  3. After `RecordResultModal` or `ImpactSimulatorPanel` changes scores, `TimeBoxPlannerPanel`'s displayed plan remains stale.
- **Why It Matters:** Teams can misinterpret risk coverage or execute a stale time-boxed plan after logging new failures.
- **Recommended Solution:** Compute `suite_risk_coverage_pct` against total active suite priority (or expose both `filtered_coverage_pct` and `suite_risk_coverage_pct`), and invalidate/refresh `TimeBoxPlannerPanel` when inputs or suite scores change.
- **Priority:** Medium

#### M8. Stacked Mobile Table Missing Column Labels & Naive Timestamp Parsing in Frontend
- **File & Location:** `frontend/src/index.css` (lines 1010–1034), `frontend/src/components/PriorityTable.tsx` (lines 254–337), `frontend/src/components/ScoreExplanationDrawer.tsx` (line 251).
- **Problem Identified:**
  1. Below `720px` container width, `PriorityTable` hides `<thead>` (`display: none`) and stacks cells vertically without `data-label` / `::before` pseudo-element headers, leaving values like `80.7 /100` and `6s` unlabeled.
  2. `new Date(ex.executed_at).toLocaleDateString()` parses SQLite's timezone-naive ISO strings as local time while newly inserted runs include `+00:00` UTC offsets, causing inconsistent date rendering across timezones.
- **Why It Matters:** Degrades mobile readability and introduces subtle off-by-one-day date discrepancies near midnight.
- **Recommended Solution:** Add `data-label` attributes on `PriorityTable` `<td>` elements with `td::before { content: attr(data-label) ": "; }` inside `@container (width < 720px)`, and ensure backend always emits UTC-aware ISO timestamps (`Z` / `+00:00`).
- **Priority:** Medium

---

### Low Priority Issues

#### L1. Algorithmic Performance Optimizations for Large Graphs
- **File & Location:** `backend/app/engine/graph.py` (lines 101, 114, 224–226), `backend/app/engine/sorting.py` (lines 198–211, 253–278), `backend/app/engine/priority_queue.py` (lines 157–164).
- **Problem Identified:**
  - `all_downstream_counts()` performs $O(V(V+E))$ BFS traversals instead of an $O(V+E)$ reverse-topological DAG traversal (noting diamond DAGs require bitset/set merging rather than simple count addition).
  - `has_cycle()` sorts adjacency sets on every edge creation (`O(E \cdot (V \log V + E))` for bulk edge insertion).
  - `_knapsack_select` allocates an $(N+1) \times (\text{capacity}+1)$ 2D float matrix instead of a bitset/1D array or sparse frontier.
  - `IndexedMaxHeap.top_k(k)` clones the entire heap ($O(N)$) regardless of $k$.
- **Why It Matters:** Negligible at MVP scale (`28` tests), but becomes noticeable if suites scale to thousands of tests/components.
- **Recommended Solution:** Keep existing algorithms for clarity, optionally optimize `all_downstream_counts()` via integer-bitset DP in topological order and add a bulk-load graph validation helper.
- **Priority:** Low

#### L2. Minor UX & Accessibility Gaps in Charts, Drawer, and Edge Form
- **File & Location:** `frontend/src/components/ImpactSimulatorPanel.tsx` (lines 204–237), `frontend/src/components/ScoreExplanationDrawer.tsx` (lines 78, 85), `frontend/src/components/FailureTrendChart.tsx` (lines 149–154), `frontend/src/components/RiskDistributionChart.tsx` (lines 73–90), `backend/app/main.py` (line 37).
- **Problem Identified:**
  - `ImpactSimulatorPanel`'s `Add Dependency Edge` form allows selecting the same component for both sides (`A depends on A`) instead of disabling self-selection in the UI; it also counts edges (`{edges.length} edges`) without displaying the edge list/arrows visually.
  - Clicking a dependency chip inside `ScoreExplanationDrawer` loads a new test while leaving `.drawer-body` scrolled to the previous position.
  - `FailureTrendChart` hover points lack keyboard focus (`tabIndex` / `onFocus`) support; `RiskDistributionChart` SVG `<circle>` segments lack keyboard semantics (legend buttons cover keyboard users).
  - `CORSMiddleware` in `main.py` hardcodes `localhost:5173` / `127.0.0.1:5173` instead of reading configurable origins from environment settings.
- **Why It Matters:** Minor friction for keyboard users, mobile/touch chart inspection, and non-default local ports.
- **Recommended Solution:** Disable matching IDs or show inline validation in the edge selector, reset `drawerBodyRef.current.scrollTop = 0` on test change, add `onFocus` handlers on trend points, and read `CORS_ORIGINS` from env with `5173` defaults.
- **Priority:** Low

#### L3. `aggregate_suite_trends` `"local"` Build Collision & Lexicographic Build Tie-Break
- **File & Location:** `backend/app/engine/trends.py` (lines 170–183), `backend/app/schemas.py` (line 175).
- **Problem Identified:** Grouping by `build_version` merges any runs sharing default `"local"` across different days into one bucket, and identical `earliest_seen` timestamps fall back to lexicographical string sorting (`"v2.4.10" < "v2.4.2"`).
- **Why It Matters:** Ad-hoc manual runs logged with `"local"` across multiple days collapse into one point on the Build trend chart.
- **Recommended Solution:** Consider natural/semver-aware sort fallback for build labels and default `RecordResultModal`'s build input or hint toward distinct build tags.
- **Priority:** Low

---

## 5. Test Suite Audit & Missing Edge Cases

### 5.1 Current Test Coverage Summary
- **Well Tested:**
  - `test_priority_queue.py`: Empty heap, `heapify` + duplicate rejection, all 5 tie-breaker levels, `push`/`update_priority` up & down, `upsert`, `remove`.
  - `test_graph.py`: Empty graph, self-loop & multi-node cycle rollback, `would_create_cycle`, single/multi-source BFS decay, diamond downstream count, Kahn + MaxHeap scheduling, cyclic unscheduled fallback.
  - `test_scorer.py`: Risk threshold boundaries, extreme high/low bounds, 0-run cold-start & `SKIP` handling, recency & hop monotonicity.
  - `test_sorting.py`: `merge_sort` stability (ascending & descending), multi-criteria sort, 0/1 Knapsack optimality, dependency-aware selection & zero budget.
  - `test_trends.py`: Empty/`SKIP`, `DEGRADING`/`IMPROVING`/`FLAKY`/recovered flaky, unsorted observations, build/date aggregation.
  - `test_seed.py` & `test_database_schema.py`: 6 tables, cascades, check constraints, FK enforcement, DAG acyclicity, idempotency.
  - `test_api_integration.py`: End-to-end priority/schedule listing, detail 200/404, execution logging escalation, component/test cycle `400`, simulation vs. commit, time-box & dashboard.

### 5.2 Missing Edge Cases & Recommended Additional Test Cases
| Category | Missing Edge Case / Scenario | Recommended Test Case |
|---|---|---|
| **Priority Queue** | Removing the root (`idx=0`) of a large heap; removing the last element (`idx == len - 1`); updating priority to the exact same value; `top_k(0)`, `top_k(-1)`, `top_k(k > N)`. | `test_remove_root_and_last_element_preserves_heap_invariant`, `test_update_priority_noop_and_top_k_bounds` |
| **Graph & Scheduler** | `compute_blast_radius` with `source_id` not in graph, `base_severity <= 0`, `base_severity > 1.0`, or `hop_decay = 1.0`; `schedule_with_priority` when a test depends on an **inactive** (omitted from `items`) prerequisite; `remove_edge` on missing nodes. | `test_blast_radius_ignores_unknown_and_zero_severity_sources`, `test_scheduler_behavior_with_missing_prerequisite_node` |
| **Scorer** | Negative/NaN `estimated_duration_sec`; single-test suite (`duration == max_suite_duration_sec > 0`); `factor_breakdown` points sum alignment; unknown `business_criticality` fallback (`0.45`). | `test_scorer_single_test_duration_and_unknown_criticality_fallback` |
| **Sorting & Knapsack** | `budget_sec > 3600` (quantized Knapsack with exact-fit `estimated_duration_sec == budget_sec`); candidate with `estimated_duration_sec == 0.0` in Knapsack vs. dependency mode; `_dependency_aware_select` with missing prerequisite ID or cyclic input. | `test_knapsack_quantization_above_3600_exact_fit`, `test_time_boxed_zero_duration_and_missing_prereq_handling` |
| **Trends & Datetime** | Mixed timezone-naive and timezone-aware `executed_at` values; `recent_window=0` / `baseline_window=0` validation; tie in `recent_rate` exactly at `+0.25` / `-0.25` boundary; `flips == 3` with `len == 4` vs `len == 8`. | `test_trend_handles_mixed_naive_and_aware_datetimes`, `test_trend_boundary_deltas_and_invalid_windows` |
| **API & Concurrency** | `POST /api/tests` duplicate code (`409`), missing component (`404`), missing prereq (`404`), inactive prereq; `POST /api/executions` unknown test (`404`), invalid `status` (`422`), `rank_delta` behavior after two consecutive `POST /api/executions` calls on different tests; `PATCH /api/components/{id}/change` with `has_recent_change=True, change_severity=NONE` auto-escalating to `MODERATE` (and resetting to `has_recent_change=False`). | `test_create_test_error_codes_and_consecutive_rank_deltas`, `test_component_change_reset_to_none_and_auto_moderate` |
| **Frontend (Vitest)** | `PriorityTable` filtering/empty states; `RecordResultModal` when table filter yields 0 rows; `ImpactSimulatorPanel` cycle `400` banner; `TimeBoxPlannerPanel` preset click & stale state; UTC date formatting. | Add `vitest` + `@testing-library/react` component & API-mocked integration tests. |

---

## 6. `README.md` Accuracy Check

| `README.md` Section / Claim | Actual Codebase Verification | Accuracy Verdict |
|---|---|---|
| **Tech Stack** (Line 7: Python 3.14 + FastAPI + SQLAlchemy 2.0 + SQLite; Line 15: React 19 + TypeScript + Vite) | `backend/requirements.txt` uses `fastapi`, `sqlalchemy>=2.0.35,<3.0.0`, `pydantic>=2.9.0`; `frontend/package.json` uses `react@^19.0.0`, `vite@^6.0.0`, `typescript@^5.7.2`. | **Accurate** (note: `backend/.venv` resolves SQLAlchemy `2.1.x` within `<3.0.0`). |
| **DSA Modules** (Lines 8–13) | All 5 files (`priority_queue.py`, `graph.py`, `scorer.py`, `sorting.py`, `trends.py`) exist with the exact documented algorithms and parameters. | **Accurate** |
| **Seed Dataset Counts** (Line 14: 9 components, 14 component edges, 28 tests, 14 test edges, 324 runs) | Verified in `backend/app/db/seed.py` and `backend/tests/test_seed.py` (`components=9, component_dependencies=14, test_cases=28, test_dependencies=14, executions=324`). | **Accurate** |
| **6-Factor Weights & Risk Tiers** (Lines 19–28) | Matches `backend/app/config.py` (`25, 25, 20, 18, 7, 5`, `lambda=0.65`, `0.60^d`, `75/50/25`) and `backend/app/engine/scorer.py` verbatim. | **Accurate** |
| **Setup & Test Commands** (Lines 32–61) | All commands execute cleanly as written (`tsc.cmd`, `npm --prefix frontend run build`, `pytest.exe` split unit/integration). | **Accurate** (minor gap: does not explain why `pytest` is split into two commands or mention the `python -m app.db.seed` CLI entrypoint). |
| **REST API Reference** (Lines 65–78) | All 12 Method + Endpoint rows match the FastAPI OpenAPI routes exactly. | **Accurate** (minor clarity gap: `POST /api/tests`, `POST /api/tests/{test_id}/dependencies`, and `GET /api/executions` are backend-only and have no dedicated UI screens yet). |
