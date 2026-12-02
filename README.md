# Intelligent Test Case Prioritization & Risk Analysis Engine

A data-driven QA decision-support system that scores (`0–100`), classifies (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), ranks, and dependency-schedules software test cases using custom data structures and graph algorithms rather than static tags or CRUD-only database sorting.

## Architecture Overview

- **Backend (`backend/`)**: Python 3.14 + FastAPI + SQLAlchemy 2.0 + SQLite.
  - **Core DSA & Analytics Engine (`backend/app/engine/`)**:
    - `priority_queue.py`: From-scratch `IndexedMaxHeap` with $O(N)$ Floyd `heapify`, $O(\log N)$ `push`/`pop`/`update_priority`, and composite deterministic tie-breaking.
    - `graph.py`: `DependencyGraph` implementing 3-color DFS cycle detection (with rollback), multi-source BFS blast-radius propagation ($0.60^d$ hop decay), downstream centrality counting, and Kahn's topological sort backed by `IndexedMaxHeap`.
    - `scorer.py`: Six-factor `0–100` scoring model with Laplace cold-start smoothing, EWMA failure recency & streaks, risk classification, and human-readable explainability payloads.
    - `sorting.py`: Stable `merge_sort` for multi-criteria sorting plus `select_time_boxed_suite` (0/1 Knapsack DP and dependency-aware closure density planner).
    - `trends.py`: Sliding-window trend & flakiness classifier (`DEGRADING`, `IMPROVING`, `FLAKY`, `STABLE`) and suite trend aggregation by build or date.
  - **Persistence & Seeding (`backend/app/db/`)**: 6-table relational SQLite schema (`components`, `component_dependencies`, `test_cases`, `test_dependencies`, `test_executions`, `priority_snapshots`) with a deterministic sample dataset (`9` components, `14` component edges, `28` test cases, `14` test dependency edges, `324` execution runs).
- **Frontend (`frontend/`)**: React 19 + TypeScript + Vite dashboard featuring KPI cards, interactive Risk Distribution & Failure Trend SVG charts, Priority/Schedule Queue table, Score Explanation Drawer, Component Change Impact Simulator, Time-Boxed Regression Planner, and Record Execution modal.

## Six-Factor Scoring Model (`0–100`)

| Factor | Weight | Summary |
|---|---:|---|
| Historical Failure Frequency | 25 | Laplace-smoothed failure ratio over last 20 decisive runs (`0.25` baseline when untested) |
| Recent Failures & Streak | 25 | Exponentially decayed recency (`lambda = 0.65`, last 8 runs) + consecutive failure streak bonus |
| Business Criticality | 20 | `CRITICAL=1.00`, `HIGH=0.75`, `MEDIUM=0.45`, `LOW=0.20` |
| Component Change Blast Radius | 18 | BFS shortest-hop propagation from changed components (`severity * 0.60^d`) |
| Execution Time Efficiency | 7 | Inverse log-scaled duration favoring faster feedback |
| Dependency Centrality | 5 | Downstream reachable test count in the test dependency DAG |

**Risk Tiers:** `CRITICAL` (`75–100`), `HIGH` (`50–74.99`), `MEDIUM` (`25–49.99`), `LOW` (`0–24.99`).

## Quick Start

### 1. Backend Setup & Run
```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
On startup, the backend automatically initializes SQLite (`backend/data/prioritization.db`), seeds sample data if empty, and computes initial `priority_snapshots`. Interactive Swagger docs are available at `http://127.0.0.1:8000/docs`.

### 2. Frontend Setup & Run
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` (Vite proxies `/api/*` requests to `http://127.0.0.1:8000`).

## Running Tests & Type Checks

```powershell
# Backend unit tests
backend\.venv\Scripts\pytest.exe -c backend\pyproject.toml backend\tests --ignore=backend\tests\test_api_integration.py

# Backend API integration tests
backend\.venv\Scripts\pytest.exe -c backend\pyproject.toml backend\tests\test_api_integration.py

# Frontend TypeScript check & production build
frontend\node_modules\.bin\tsc.cmd -p frontend\tsconfig.json --noEmit
npm --prefix frontend run build
```

## REST API Reference

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Service health check |
| `GET` | `/api/dashboard?group_by=build\|date` | KPIs, risk distribution, failure trends, flaky alerts, rank movers, component hotspots |
| `GET` | `/api/tests` | Ranked (`mode=priority`) or dependency-scheduled (`mode=schedule`) test list with filters & sorting |
| `GET` | `/api/tests/{test_id}` | Full 6-factor breakdown, rationale, dependency refs, and recent executions |
| `POST` | `/api/tests` | Create a test case with prerequisite validation |
| `POST` | `/api/tests/{test_id}/dependencies` | Add prerequisite test edge (DAG cycle checked) |
| `POST` | `/api/tests/time-box` | Optimal test subset fitting within `budget_sec` |
| `GET` | `/api/components` | Component dependency graph & BFS blast-radius scores |
| `POST` | `/api/components/dependencies` | Add component dependency edge (returns HTTP `400` on cycle) |
| `PATCH` | `/api/components/{component_id}/change` | Preview (`simulate_only=true`) or commit component change impact |
| `POST` | `/api/executions` | Record single or batch execution results and incrementally re-rank via `IndexedMaxHeap` |
| `GET` | `/api/executions` | Query global or per-test execution history |
