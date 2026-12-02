"""End-to-end FastAPI TestClient integration tests for Day 3 REST endpoints."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import create_db_engine, get_db, init_db
from app.db.seed import seed_database
from app.main import app
from app.services.prioritization_service import ensure_snapshots


@pytest.fixture()
def api_client(tmp_path, monkeypatch) -> TestClient:
    """Provide a FastAPI TestClient backed by an isolated seeded SQLite file."""
    monkeypatch.setenv("AUTO_SEED_ON_STARTUP", "false")
    db_path = tmp_path / "integration_test.db"
    test_engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(test_engine)
    TestingSessionLocal = sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    with TestingSessionLocal() as seed_session:
        seed_database(seed_session, force=True)
        ensure_snapshots(seed_session)

    def override_get_db():
        db: Session = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_list_tests_priority_and_dependency_schedule_modes(api_client: TestClient) -> None:
    resp_prio = api_client.get("/api/tests", params={"mode": "priority"})
    assert resp_prio.status_code == 200
    prio_tests = resp_prio.json()
    assert len(prio_tests) == 28

    scores = [item["priority_score"] for item in prio_tests]
    assert scores == sorted(scores, reverse=True)
    assert [item["rank_position"] for item in prio_tests] == list(range(1, 29))

    resp_sched = api_client.get("/api/tests", params={"mode": "schedule"})
    assert resp_sched.status_code == 200
    sched_tests = resp_sched.json()
    pos_by_id = {item["test_id"]: idx for idx, item in enumerate(sched_tests)}
    for item in sched_tests:
        for prereq_id in item["prerequisite_ids"]:
            assert pos_by_id[prereq_id] < pos_by_id[item["test_id"]]

    # Filtering and custom Merge Sort criteria
    resp_flaky = api_client.get("/api/tests", params={"trend": "FLAKY", "sort_by": "efficiency"})
    assert resp_flaky.status_code == 200
    flaky_items = resp_flaky.json()
    assert len(flaky_items) >= 3
    assert all(item["trend_label"] == "FLAKY" for item in flaky_items)


def test_get_test_detail_explainability_and_404(api_client: TestClient) -> None:
    tests = api_client.get("/api/tests").json()
    top_id = tests[0]["test_id"]

    detail_resp = api_client.get(f"/api/tests/{top_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["factor_breakdown"]) == 6
    assert len(detail["summary_reasons"]) >= 1
    assert isinstance(detail["recent_executions"], list)

    missing_resp = api_client.get("/api/tests/999999")
    assert missing_resp.status_code == 404


def test_logging_failures_elevates_risk_and_updates_dashboard(api_client: TestClient) -> None:
    # Create a fresh LOW/MEDIUM test on an unchanged component (catalog-service)
    comps = api_client.get("/api/components").json()["components"]
    catalog_comp = next(c for c in comps if c["name"] == "catalog-service")

    create_resp = api_client.post(
        "/api/tests",
        json={
            "code": "TC-900",
            "title": "Catalog filter stability check",
            "component_id": catalog_comp["id"],
            "business_criticality": "HIGH",
            "estimated_duration_sec": 12.0,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["risk_level"] == "LOW"
    initial_score = created["priority_score"]
    initial_rank = created["rank_position"]

    dash_before = api_client.get("/api/dashboard").json()

    # Record 3 consecutive FAIL runs -> should elevate score & risk into HIGH or CRITICAL
    exec_resp = api_client.post(
        "/api/executions",
        json={
            "executions": [
                {
                    "test_case_id": created["test_id"],
                    "status": "FAIL",
                    "duration_sec": 11.5,
                    "build_version": "v2.4.12",
                    "notes": "Null pointer on category filter",
                },
                {
                    "test_case_id": created["test_id"],
                    "status": "FAIL",
                    "duration_sec": 11.8,
                    "build_version": "v2.4.13",
                },
                {
                    "test_case_id": created["test_id"],
                    "status": "ERROR",
                    "duration_sec": 12.1,
                    "build_version": "v2.4.14",
                },
            ]
        },
    )
    assert exec_resp.status_code == 201
    payload = exec_resp.json()
    assert len(payload["recorded"]) == 3
    updated = next(u for u in payload["updated_ranks"] if u["test_id"] == created["test_id"])

    assert updated["priority_score"] > initial_score
    assert updated["risk_level"] in {"HIGH", "CRITICAL"}
    assert updated["rank_position"] < initial_rank
    assert updated["rank_delta"] > 0

    history_resp = api_client.get("/api/executions", params={"test_case_id": created["test_id"]})
    assert history_resp.status_code == 200
    assert len(history_resp.json()) == 3

    dash_after = api_client.get("/api/dashboard").json()
    assert dash_after["kpis"]["total_executions"] == dash_before["kpis"]["total_executions"] + 3


def test_cycle_detection_returns_http_400_for_components_and_tests(api_client: TestClient) -> None:
    graph = api_client.get("/api/components").json()
    by_name = {c["name"]: c["id"] for c in graph["components"]}

    # Existing chain: auth-service -> payment-gateway. Adding auth-service depends on payment-gateway creates a cycle.
    comp_cycle_resp = api_client.post(
        "/api/components/dependencies",
        json={
            "component_id": by_name["auth-service"],
            "depends_on_component_id": by_name["payment-gateway"],
        },
    )
    assert comp_cycle_resp.status_code == 400
    assert "Cycle detected" in comp_cycle_resp.json()["detail"]

    tests_by_code = {t["code"]: t["test_id"] for t in api_client.get("/api/tests").json()}
    # Existing edge: TC-102 depends on TC-101. Reversing it creates a cycle.
    test_cycle_resp = api_client.post(
        f"/api/tests/{tests_by_code['TC-101']}/dependencies",
        json={"depends_on_test_id": tests_by_code["TC-102"]},
    )
    assert test_cycle_resp.status_code == 400
    assert "Cycle detected" in test_cycle_resp.json()["detail"]


def test_component_change_simulation_and_commit(api_client: TestClient) -> None:
    comps = api_client.get("/api/components").json()["components"]
    catalog = next(c for c in comps if c["name"] == "catalog-service")
    assert catalog["has_recent_change"] is False

    # Simulate MAJOR change without persisting
    sim_resp = api_client.patch(
        f"/api/components/{catalog['id']}/change",
        json={
            "has_recent_change": True,
            "change_severity": "MAJOR",
            "simulate_only": True,
        },
    )
    assert sim_resp.status_code == 200
    sim_data = sim_resp.json()
    assert sim_data["simulated"] is True
    assert len(sim_data["affected_tests"]) > 0
    assert all(item["score_delta"] != 0 or item["rank_delta"] != 0 for item in sim_data["affected_tests"])

    # Verify DB remained unchanged after simulate_only=True
    after_sim_comps = api_client.get("/api/components").json()["components"]
    catalog_after_sim = next(c for c in after_sim_comps if c["id"] == catalog["id"])
    assert catalog_after_sim["has_recent_change"] is False

    # Commit the change
    commit_resp = api_client.patch(
        f"/api/components/{catalog['id']}/change",
        json={
            "has_recent_change": True,
            "change_severity": "MAJOR",
            "simulate_only": False,
        },
    )
    assert commit_resp.status_code == 200
    assert commit_resp.json()["simulated"] is False

    committed_comps = api_client.get("/api/components").json()["components"]
    catalog_committed = next(c for c in committed_comps if c["id"] == catalog["id"])
    assert catalog_committed["has_recent_change"] is True
    assert catalog_committed["blast_impact_score"] == 1.0


def test_time_boxed_execution_and_dashboard_analytics(api_client: TestClient) -> None:
    plan_resp = api_client.post(
        "/api/tests/time-box",
        json={"budget_sec": 120.0, "respect_dependencies": True},
    )
    assert plan_resp.status_code == 200
    plan = plan_resp.json()
    assert plan["total_duration_sec"] <= 120.0
    assert len(plan["selected_items"]) > 0
    assert 0.0 < plan["suite_risk_coverage_pct"] <= 100.0

    selected_pos = {item["test_id"]: i for i, item in enumerate(plan["selected_items"])}
    for item in plan["selected_items"]:
        for prereq_id in item["prerequisite_ids"]:
            assert prereq_id in selected_pos
            assert selected_pos[prereq_id] < selected_pos[item["test_id"]]

    dash = api_client.get("/api/dashboard", params={"group_by": "build"}).json()
    assert dash["kpis"]["active_tests"] == 28
    assert dash["kpis"]["total_executions"] == 324
    assert sum(item["count"] for item in dash["risk_distribution"]) == 28
    assert len(dash["failure_trends"]) == 12
    assert len(dash["flaky_alerts"]) >= 3
    assert len(dash["component_hotspots"]) == 9

    dash_by_date = api_client.get("/api/dashboard", params={"group_by": "date"}).json()
    assert len(dash_by_date["failure_trends"]) == 12
