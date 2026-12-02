# Five-Day Implementation Plan: Intelligent Test Case Prioritization & Risk Analysis Engine

## 1. Executive Summary & MVP Goal

The **Intelligent Test Case Prioritization & Risk Analysis Engine** is a data-driven decision-support system for QA and engineering teams. Instead of running regression suites blindly or relying on static tags, the system scores (`0–100`), classifies (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), ranks, and schedules test cases using historical execution results, failure recency and streaks, business criticality, execution duration, component change blast radius, and test-to-test dependencies.

### MVP Design Principles
- **Real DSA at the Core:** Prioritization, impact analysis, and execution ordering are powered by explicit, from-scratch implementations of an **Indexed Binary Max-Heap**, **Directed Acyclic Graph (DAG) traversals (BFS, DFS cycle detection, Kahn's dependency-aware topological heap sort)**, **Merge Sort**, and **Sliding-Window Trend Analysis**—not thin database `ORDER BY` queries.
- **Full Explainability:** Every score includes an exact per-factor point breakdown, rank-change delta, blast-radius path, and plain-English rationale.
- **Closed-Loop Feedback:** Recording new test execution outcomes or simulating/submitting component changes immediately recalculates affected scores, updates the priority queue in $O(\log N)$ / $O(V+E)$ time, persists an audit snapshot, and refreshes dashboard analytics.

---

## 2. Technology Stack

| Layer | Choice | Rationale |
|---|---|---|
| **Backend Language & API** | Python 3.14 + **FastAPI** + Pydantic v2 | Clean typing, automatic OpenAPI docs, fast iteration, ideal for clean algorithmic modules. |
| **Core DSA & Scoring Engine** | Pure Python standard library (`engine/` package) | Ensures data structures (heap, graph, sorting) are transparent, dependency-free, and unit-testable. |
| **Persistence** | **SQLite** + SQLAlchemy 2.0 (or structured `sqlite3` repository layer) | Zero-setup local file database with relational integrity, migrations/schema init script, and fast resets/seeding. |
| **Frontend UI** | **React + TypeScript + Vite** | Fast component-based dashboard with strict types matching API schemas and interactive filtering/drill-downs. |
| **Charts & Graph Visuals** | Lightweight SVG / Recharts (or custom SVG charts + DAG view) | Crisp risk distribution donuts, failure trend lines, factor-breakdown bars, and component impact visualization without heavy bloat. |
| **Testing** | `pytest` (DSA, scoring, API integration) + `vitest` / TypeScript typecheck | High confidence in mathematical invariants, heap/graph correctness, and end-to-end workflows. |

---

## 3. System Architecture & Major Modules

```text
project-root/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint, CORS, lifecycle, seed hook
│   │   ├── config.py                # Scoring weights, risk thresholds, decay constants
│   │   ├── db/
│   │   │   ├── database.py          # SQLite connection & schema initialization
│   │   │   ├── models.py            # ORM / domain models
│   │   │   └── seed.py              # Realistic realistic sample dataset (components, deps, tests, runs)
│   │   ├── engine/                  # Core DSA & Analytics (no DB/HTTP coupling)
│   │   │   ├── priority_queue.py    # Indexed Binary Max-Heap (push, pop, update_priority, heapify)
│   │   │   ├── graph.py             # Component & Test DAGs, DFS cycle check, BFS blast radius, Kahn+Heap scheduler
│   │   │   ├── sorting.py           # Stable Merge Sort with multi-key comparators & Time-Boxed Knapsack selector
│   │   │   ├── scorer.py            # 0–100 weighted scoring model, risk classification & explainability generator
│   │   │   └── trends.py            # Sliding-window failure trend & flakiness detector
│   │   ├── services/
│   │   │   ├── prioritization_service.py  # Orchestrates DB state <-> Engine recalculation & snapshots
│   │   │   ├── execution_service.py       # Records test runs, triggers incremental score & heap updates
│   │   │   └── analytics_service.py       # Aggregates dashboard KPIs, risk counts, and trend series
│   │   └── api/
│   │       ├── routes_tests.py      # CRUD + ranked list + score explanation + time-boxed plan
│   │       ├── routes_components.py # Components, dependency edges, and change-impact simulation
│   │       ├── routes_executions.py # Record single/batch test runs & view execution history
│   │       └── routes_dashboard.py  # Summary stats, risk distribution, failure trends, top movers
│   └── tests/
│       ├── test_priority_queue.py
│       ├── test_graph.py
│       ├── test_sorting.py
│       ├── test_scorer.py
│       ├── test_trends.py
│       └── test_api_integration.py
├── frontend/
│   ├── src/
│   │   ├── api/client.ts            # Typed API client
│   │   ├── types/index.ts           # Shared TS interfaces (TestCase, ScoreBreakdown, Graph, Trends)
│   │   ├── components/
│   │   │   ├── KpiCards.tsx         # Total tests, Critical/High count, Avg Score, Pass Rate
│   │   │   ├── RiskDistributionChart.tsx
│   │   │   ├── FailureTrendChart.tsx
│   │   │   ├── PriorityTable.tsx    # Ranked table, schedule vs pure rank toggle, multi-sort
│   │   │   ├── ScoreExplanationDrawer.tsx # Factor breakdown bars, text rationale, dependency path
│   │   │   ├── ImpactSimulatorPanel.tsx   # Toggle changed components -> live BFS blast-radius & re-rank
│   │   │   └── RecordResultModal.tsx      # Log PASS/FAIL/SKIP/FLAKY & watch live priority shift
│   │   └── App.tsx
│   └── package.json
└── implementation_plan.md
```

---

## 4. Data Model & Relationships

### Core Entities & Relationships
1. **`components`**
   - `id` (PK), `name` (unique, e.g., `auth-service`, `payment-gateway`, `checkout-ui`), `owner_team`, `criticality_weight`, `has_recent_change` (bool), `change_severity` (`NONE | MINOR | MODERATE | MAJOR`), `last_changed_at`.
2. **`component_dependencies`** *(Directed Graph Edges)*
   - `id` (PK), `component_id` (FK -> `components.id`), `depends_on_component_id` (FK -> `components.id`).
   - *Semantics:* If `checkout-service` depends on `auth-service`, a change in `auth-service` propagates downstream to `checkout-service` via reverse-edge BFS.
3. **`test_cases`**
   - `id` (PK), `code` (unique, e.g., `TC-101`), `title`, `description`, `component_id` (FK -> `components.id`), `business_criticality` (`LOW | MEDIUM | HIGH | CRITICAL`), `estimated_duration_sec`, `is_active`, `created_at`.
4. **`test_dependencies`** *(DAG Prerequisite Edges)*
   - `id` (PK), `test_case_id` (FK -> `test_cases.id`), `depends_on_test_id` (FK -> `test_cases.id`).
   - *Semantics:* `test_case_id` requires `depends_on_test_id` to execute before it (e.g., `TC-105 Checkout Flow` depends on `TC-101 User Login`). Also increases `TC-101`'s structural centrality score.
5. **`test_executions`** *(Historical Audit Log)*
   - `id` (PK), `test_case_id` (FK -> `test_cases.id`), `status` (`PASS | FAIL | SKIP | ERROR`), `duration_sec`, `build_version`, `commit_sha`, `notes`, `executed_at`.
6. **`priority_snapshots`** *(Current & Historical Scoring Cache for Trend & Delta Explanations)*
   - `id` (PK), `test_case_id` (FK -> `test_cases.id`), `priority_score` (0–100 float), `risk_level` (`LOW | MEDIUM | HIGH | CRITICAL`), `rank_position`, `schedule_position`, `previous_rank_position`, `breakdown_json` (exact factor points + explanation strings), `calculated_at`.

### Relationship Diagram
```text
components (1) ──< (N) test_cases (1) ──< (N) test_executions
    │                     │            └──< (N) priority_snapshots
    │                     │
    ▼ (self M:N DAG)      ▼ (self M:N DAG)
component_dependencies  test_dependencies
```

---

## 5. Prioritization Logic, Risk Classification & DSA Design

### 5.1 Priority Score Formula (`0.00 – 100.00`)
Each test case $T$ is evaluated across six normalized sub-scores $S_i \in [0, 1]$ with transparent, configurable weights summing to `100`:

$$\text{PriorityScore}(T) = \sum_{i=1}^{6} w_i \cdot S_i(T)$$

| Factor | Weight ($w_i$) | Calculation Details |
|---|---:|---|
| **1. Historical Failure Frequency** | **25** | Laplace-smoothed failure ratio over the last $W=20$ runs: $\frac{\text{failures} + 0.5}{\text{total\_runs} + 2.0}$ (gives new/untested cases a fair `0.25` baseline rather than `0.0`). |
| **2. Recent Failures & Streak** | **25** | Exponentially weighted recency over the last $K=8$ runs ($\lambda = 0.65$): $0.75 \cdot \frac{\sum_{j=0}^{K-1} y_j \lambda^j}{\sum_{j=0}^{K-1} \lambda^j} + 0.25 \cdot \min\left(1, \frac{\text{consecutive\_failures}}{3}\right)$, where $y_0$ is the latest run ($1$ for FAIL/ERROR, $0$ for PASS). |
| **3. Business Criticality** | **20** | Tier mapping: `CRITICAL = 1.00`, `HIGH = 0.75`, `MEDIUM = 0.45`, `LOW = 0.20`. |
| **4. Component Change & Blast-Radius Impact** | **18** | Computed via **BFS** on the Component Dependency Graph from all changed components. At shortest hop distance $d$: $\text{impact} = \max_{c \in \text{Changed}} \left( \text{severity}(c) \cdot 0.60^d \right)$, where `MAJOR=1.0`, `MODERATE=0.75`, `MINOR=0.50`, `NONE=0.0`. Direct component change ($d=0$) receives full severity; 1-hop downstream gets $60\%$; 2-hop gets $36\%$. |
| **5. Execution Time Efficiency** | **7** | Rewards fast-feedback tests without letting slow critical tests drop excessively: $1 - \min\left(1, \frac{\ln(1 + t_{\text{sec}})}{\ln(1 + t_{\text{max}})}\right)$ where $t_{\text{max}}$ is the suite's 95th percentile or max duration. |
| **6. Dependency Centrality (Fan-Out)** | **5** | Number of downstream test cases reachable from $T$ in the Test Dependency DAG (computed via BFS/DFS) divided by $\max(1, \text{max\_downstream\_count})$. Gatekeeper tests score higher to fail fast. |

### 5.2 Risk Classification Thresholds
- **`CRITICAL`**: `75.00 – 100.00`
- **`HIGH`**: `50.00 – 74.99`
- **`MEDIUM`**: `25.00 – 49.99`
- **`LOW`**: `0.00 – 24.99`

### 5.3 DSA Implementations (Core Engine)
1. **Indexed Binary Max-Heap (`engine/priority_queue.py`)**
   - Array-backed heap + hash map `id_to_index` for $O(1)$ lookup and $O(\log N)$ `update_priority(test_id, new_score)`.
   - Composite deterministic comparator: `(priority_score, business_criticality_rank, recent_failure_count, -estimated_duration_sec, test_id)`.
   - Supports extracting top-$k$ urgent tests and incremental re-heapifying when a single test execution result arrives.
2. **DAG Engine (`engine/graph.py`)**
   - **Cycle Detection (DFS 3-Color):** Validates that adding a component or test dependency never introduces a cycle (returns the exact cycle path on rejection).
   - **Blast-Radius Propagation (Multi-Source BFS):** Starts simultaneously from all components marked as changed and propagates shortest-hop impact scores downstream.
   - **Dependency-Aware Priority Scheduler (Modified Kahn's Algorithm + Max-Heap):** Computes in-degrees on the Test Dependency DAG; initializes the custom Max-Heap with all zero-in-degree tests; repeatedly pops the highest-priority ready test, appends it to the **Executable Execution Plan**, and unlocks dependent tests in the heap.
3. **Sorting & Budget Optimization (`engine/sorting.py`)**
   - **Custom Stable Merge Sort:** Used for multi-criteria sorting (e.g., by `risk_level`, `priority_score`, `duration`, `trend`) and deterministic ranking verification.
   - **Time-Boxed Regression Selector (0/1 Knapsack / Value-Density Planner):** Given a time budget (e.g., `15 minutes`), selects the subset of tests (respecting prerequisites or maximizing total risk score per second) to maximize risk coverage within the deadline.
4. **Sliding-Window Trend & Flakiness Analysis (`engine/trends.py`)**
   - Compares the recent window (last 5 runs) against the prior baseline window (runs 6–15) and counts status flip frequency to classify each test & the overall suite as `DEGRADING`, `IMPROVING`, `FLAKY`, or `STABLE`.

### 5.4 Explainability Output
Each test case returns a structured explanation object:
- `factor_breakdown`: Array of 6 factors (`name`, `raw_metric`, `normalized_value`, `weight`, `points_earned`, `percentage_of_score`).
- `impact_trace`: e.g., `["auth-service (MAJOR change, d=0)", "checkout-api (propagated, d=1)"]`.
- `trend_label`: e.g., `DEGRADING` or `FLAKY` with flip count.
- `summary_reasons`: Human-readable bullet points (e.g., *"Failed 3 of last 4 runs (+21.8 pts)"*, *"Impacted by recent MAJOR change to auth-service (+18.0 pts)"*, *"Blocks 4 downstream tests (+3.3 pts)"*).
- `rank_delta`: Change vs. previous snapshot (`+4`, `-1`, `0`).

---

## 6. Five-Day Implementation Plan

### Day 1: Project Setup, Data Layer & Core DSA Primitives
**Goal:** Establish repository structure, SQLite schema, and build + unit-test the foundational DSA modules.
- **Tasks:**
  1. Initialize `backend/` (FastAPI, Pydantic, SQLite, pytest) and `frontend/` (Vite + React + TypeScript) skeletons.
  2. Implement `db/database.py` and `db/models.py` with all 6 tables, foreign keys, and constraints.
  3. Implement `engine/priority_queue.py`: `IndexedMaxHeap` with `heapify`, `push`, `pop`, `peek`, `update_priority`, and composite tie-breaking.
  4. Implement `engine/graph.py`: `DependencyGraph` supporting 3-color DFS cycle detection, multi-source BFS blast-radius traversal, downstream centrality count, and Kahn+MaxHeap dependency-aware scheduling.
  5. Write comprehensive unit tests in `test_priority_queue.py` and `test_graph.py` (empty inputs, ties, priority increases/decreases, diamond DAGs, cycle rejection, multi-hop decay).
- **Deliverable:** Working database schema + verified `IndexedMaxHeap` and `DependencyGraph` modules passing all Day 1 unit tests.

### Day 2: Scoring Model, Sorting, Trend Engine & Realistic Seed Data
**Goal:** Complete the algorithmic core (`scorer.py`, `sorting.py`, `trends.py`) and seed realistic software testing data.
- **Tasks:**
  1. Implement `engine/scorer.py` with the 6-factor 0–100 model, risk tier classifier, and structured explainability generator (`factor_breakdown` + `summary_reasons`).
  2. Implement `engine/sorting.py`: stable `merge_sort` with customizable multi-key comparators + `select_time_boxed_suite` (budget-constrained optimizer).
  3. Implement `engine/trends.py`: sliding-window trend detector (`IMPROVING`, `DEGRADING`, `FLAKY`, `STABLE`) and suite-level failure trend aggregation by build/date.
  4. Build `db/seed.py`: seed ~8–10 realistic components (e.g., `auth-service`, `payment-gateway`, `cart-api`, `checkout-ui`, `notification-worker`), component dependency edges, ~25–30 test cases with test dependencies, and ~200+ historical execution runs showing clear trends (flaky tests, recent regressions, stable smoke tests).
  5. Write unit tests in `test_scorer.py`, `test_sorting.py`, and `test_trends.py` verifying score bounds `[0, 100]`, monotonic response to failures/changes, and edge cases (0 runs, single test, zero duration).
- **Deliverable:** Full pure-Python prioritization & analytics engine + seeded SQLite database with verifiable test coverage.

### Day 3: Service Layer & FastAPI REST Endpoints
**Goal:** Connect the DSA engine to persistence and expose clean, documented REST endpoints with live recalculation.
- **Tasks:**
  1. Implement `services/prioritization_service.py`: loads active tests/components/runs, executes BFS impact propagation + scoring + `IndexedMaxHeap` + Kahn scheduler, and writes `priority_snapshots` (preserving `previous_rank_position` for rank deltas).
  2. Implement `services/execution_service.py`: records single or batch execution results (`POST /api/executions`), updates execution history, triggers incremental priority recalculation, and returns updated ranks/deltas.
  3. Implement `services/analytics_service.py`: computes dashboard metrics (risk distribution, pass/fail trend series, flaky test alerts, component impact hotspots).
  4. Build FastAPI routers:
     - `/api/tests` (GET ranked/scheduled list with filter/sort params, GET detail + explanation, POST create test, POST `/api/tests/time-box` execution plan)
     - `/api/components` (GET graph & nodes, POST dependency edge with cycle validation, PATCH component change status -> live impact simulation / commit)
     - `/api/executions` (POST new run result, GET execution history per test or globally)
     - `/api/dashboard` (GET KPIs, risk distribution, failure trends, top rank movers)
  5. Write FastAPI `TestClient` integration tests (`test_api_integration.py`) covering end-to-end workflows (e.g., logging a failure moves a test from `MEDIUM` to `HIGH`/`CRITICAL` and updates dashboard stats; adding a cyclic dependency returns HTTP `400`).
- **Deliverable:** Fully functional, Swagger-documented backend API passing unit and integration tests.

### Day 4: Interactive Frontend Dashboard & Explainability UI
**Goal:** Build a clean, data-rich React + TypeScript dashboard for QA engineers and team leads.
- **Tasks:**
  1. Set up typed API layer (`api/client.ts`) and TypeScript domain models (`types/index.ts`).
  2. Build **Overview Dashboard**:
     - `KpiCards`: Total Tests, Critical/High Risk Count, Suite Avg Priority Score, Recent Pass Rate.
     - `RiskDistributionChart`: Counts & percentages across `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`.
     - `FailureTrendChart`: Chronological failure rate & execution volume trend across recent builds/days.
  3. Build **Prioritized Execution Queue (`PriorityTable`)**:
     - Toggle between **Pure Priority Rank** (Heap order) and **Dependency-Safe Execution Order** (Kahn+Heap topological schedule).
     - Color-coded Risk badges, 0–100 score bar, rank-delta indicators (`▲ +3`, `▼ -2`), trend pill (`DEGRADING`, `FLAKY`), and filter/sort controls.
  4. Build **Score Explanation Drawer (`ScoreExplanationDrawer`)**:
     - Clicking any test opens a side drawer showing the 6-factor weighted breakdown chart, plain-English rationale, upstream component blast-radius trace, prerequisite/dependent tests, and recent execution timeline.
- **Deliverable:** Interactive dashboard displaying live rankings, charts, and full per-test explainability.

### Day 5: Live Simulation, Result Recording, Time-Boxed Planner & End-to-End Verification
**Goal:** Complete interactive closed-loop workflows, polish UX, verify all tests, and prepare project documentation.
- **Tasks:**
  1. Build **Component Change Impact Simulator (`ImpactSimulatorPanel`)**:
     - Interactive component selector (`MINOR / MODERATE / MAJOR` change toggle) + visual component dependency map showing BFS blast-radius hops and previewing which tests spike in priority before or after applying changes.
  2. Build **Record Execution Result Flow (`RecordResultModal`)**:
     - Submit a new `PASS`, `FAIL`, `ERROR`, or `SKIP` result for any test case (or quick-log directly from a row) and immediately observe updated priority score, risk classification, rank delta, and dashboard trend refresh.
  3. Build **Time-Boxed Suite Planner**:
     - Input a time budget (e.g., `5 min`, `15 min`, `30 min`) to generate an optimal subset of high-risk tests that fit the window with estimated risk coverage %.
  4. **Final Testing & QA Polish:**
     - Run full `pytest` suite (DSA, scoring invariants, API integration) and frontend build/typecheck (`npm run build`, `tsc --noEmit`).
     - Verify edge cases in the live browser UI (empty states, cycle error feedback, filter combinations, mobile/desktop layout).
     - Write a concise `README.md` with setup, run commands, architecture overview, and API reference.
- **Deliverable:** Complete, verified MVP ready for demonstration and team use.

---

## 7. Testing & Verification Strategy

| Test Level | Scope | Key Assertions |
|---|---|---|
| **DSA Unit Tests** | `IndexedMaxHeap`, `DependencyGraph`, `merge_sort`, `select_time_boxed_suite` | Heap property maintained after `push`/`pop`/`update_priority`; DFS detects 2-node and multi-node cycles; BFS hop distances match expected shortest paths; Kahn+Heap respects every prerequisite edge while picking highest-priority available node; Merge Sort preserves stability. |
| **Scoring & Trend Unit Tests** | `scorer.py`, `trends.py` | Scores always clamp within `[0, 100]`; weights sum to `100`; recent failures outweigh older ones; component changes increase downstream test scores monotonically with hop decay; flaky vs. degrading patterns classify accurately. |
| **API Integration Tests** | FastAPI endpoints + test SQLite DB | Recording a `FAIL` execution updates `test_executions`, recalculates `priority_snapshots`, increments failure count, and shifts dashboard risk counts; cyclic test/component dependencies are rejected with `400`; time-boxed planner never exceeds time budget. |
| **End-to-End UI Verification** | React SPA + FastAPI server | Dashboard charts match API totals; switching between Heap Rank and Dependency Schedule reorders dependent tests properly; clicking a test renders accurate 6-factor breakdown; simulating a component change highlights impacted tests live. |

---

## 8. Explicit MVP Scope Boundaries (To Keep 5-Day Delivery Realistic)
- **Included in MVP:** Weighted 6-factor scoring, `LOW–CRITICAL` risk tiers, custom Heap/Graph/MergeSort/Trend engine, SQLite persistence + seed data, interactive dashboard, score explainability drawer, component impact simulator, execution history logging, and time-boxed suite selector.
- **Deferred (Post-MVP):** GitHub/GitLab webhook ingestion for automatic git diff parsing, CI runner execution agents (Jenkins/GitHub Actions triggers), multi-project workspaces & RBAC authentication, and ML-based learned weights (logistic regression/XGBoost over historical defect correlation).
