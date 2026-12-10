"""Tests for SQLite schema initialization, foreign keys, cascades, and check constraints."""

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import create_db_engine, init_db
from app.db.models import (
    BusinessCriticality,
    ChangeSeverity,
    Component,
    ComponentDependency,
    ExecutionStatus,
    PrioritySnapshot,
    RiskLevel,
    TestCase,
    TestDependency,
    TestExecution,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    with Session(engine) as session:
        yield session


def test_all_six_tables_created(db_session: Session) -> None:
    inspector = inspect(db_session.get_bind())
    tables = set(inspector.get_table_names())
    assert tables == {
        "components",
        "component_dependencies",
        "test_cases",
        "test_dependencies",
        "test_executions",
        "priority_snapshots",
    }


def test_relationships_and_cascade_deletes(db_session: Session) -> None:
    comp_auth = Component(name="auth-service", owner_team="Identity")
    comp_checkout = Component(
        name="checkout-ui",
        owner_team="Payments",
        has_recent_change=True,
        change_severity=ChangeSeverity.MAJOR.value,
    )
    db_session.add_all([comp_auth, comp_checkout])
    db_session.flush()

    db_session.add(
        ComponentDependency(
            component_id=comp_checkout.id,
            depends_on_component_id=comp_auth.id,
        )
    )

    tc_login = TestCase(
        code="TC-101",
        title="User login succeeds",
        component_id=comp_auth.id,
        business_criticality=BusinessCriticality.CRITICAL.value,
        estimated_duration_sec=12.0,
    )
    tc_pay = TestCase(
        code="TC-102",
        title="Checkout payment completes",
        component_id=comp_checkout.id,
        business_criticality=BusinessCriticality.HIGH.value,
        estimated_duration_sec=35.0,
    )
    db_session.add_all([tc_login, tc_pay])
    db_session.flush()

    db_session.add(
        TestDependency(test_case_id=tc_pay.id, depends_on_test_id=tc_login.id)
    )
    db_session.add(
        TestExecution(
            test_case_id=tc_pay.id,
            status=ExecutionStatus.FAIL.value,
            duration_sec=34.5,
            build_version="build-12",
        )
    )
    db_session.add(
        PrioritySnapshot(
            test_case_id=tc_pay.id,
            priority_score=82.4,
            risk_level=RiskLevel.CRITICAL.value,
            rank_position=1,
            schedule_position=2,
            breakdown_json="{}",
        )
    )
    db_session.commit()

    # Deleting component should cascade cleanly through test_cases -> executions & snapshots
    db_session.delete(comp_checkout)
    db_session.commit()

    assert db_session.query(TestCase).count() == 1
    assert db_session.query(TestExecution).count() == 0
    assert db_session.query(PrioritySnapshot).count() == 0
    assert db_session.query(TestDependency).count() == 0


def test_check_constraints_reject_invalid_data(db_session: Session) -> None:
    comp = Component(name="billing-api")
    db_session.add(comp)
    db_session.commit()

    # Self-loop check constraint on component_dependencies
    db_session.add(ComponentDependency(component_id=comp.id, depends_on_component_id=comp.id))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Out-of-bounds priority_score on priority_snapshots
    tc = TestCase(code="TC-200", title="Invoice test", component_id=comp.id)
    db_session.add(tc)
    db_session.flush()

    db_session.add(
        PrioritySnapshot(
            test_case_id=tc.id,
            priority_score=105.0,
            risk_level=RiskLevel.CRITICAL.value,
            rank_position=1,
            schedule_position=1,
            breakdown_json="{}",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Foreign key check rejects non-existent component_id
    db_session.add(TestCase(code="TC-201", title="Orphan test", component_id=9999))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_fastapi_health_and_file_db_init(tmp_path) -> None:
    from sqlalchemy import inspect as sa_inspect

    from app.main import app, health_check

    db_file = tmp_path / "nested" / "test.db"
    file_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(file_engine)
    assert db_file.exists()
    assert len(sa_inspect(file_engine).get_table_names()) == 6
    file_engine.dispose()

    route_paths = {getattr(route, "path", None) for route in app.routes}
    assert "/health" in route_paths
    assert health_check() == {"status": "ok"}


def test_sqlite_loaded_datetimes_are_utc_aware(db_session: Session) -> None:
    from datetime import datetime, timedelta, timezone

    ist_tz = timezone(timedelta(hours=5, minutes=30))
    naive_dt = datetime(2026, 12, 1, 8, 0, 0)
    ist_dt = datetime(2026, 12, 1, 14, 0, 0, tzinfo=ist_tz)  # 08:30 UTC
    utc_dt = datetime(2026, 12, 1, 9, 0, 0, tzinfo=timezone.utc)

    comp = Component(name="utc-comp", has_recent_change=True, last_changed_at=naive_dt)
    db_session.add(comp)
    db_session.flush()

    tc = TestCase(code="TC-UTC", title="UTC check", component_id=comp.id, created_at=ist_dt)
    db_session.add(tc)
    db_session.flush()

    ex_naive = TestExecution(
        test_case_id=tc.id, status=ExecutionStatus.PASS.value, executed_at=naive_dt
    )
    ex_ist = TestExecution(
        test_case_id=tc.id, status=ExecutionStatus.FAIL.value, executed_at=ist_dt
    )
    snap = PrioritySnapshot(
        test_case_id=tc.id,
        priority_score=55.0,
        risk_level=RiskLevel.HIGH.value,
        rank_position=1,
        schedule_position=1,
        breakdown_json="{}",
        calculated_at=naive_dt,
    )
    db_session.add_all([ex_naive, ex_ist, snap])
    db_session.commit()
    db_session.expire_all()

    loaded_comp = db_session.get(Component, comp.id)
    loaded_tc = db_session.get(TestCase, tc.id)
    loaded_execs = (
        db_session.query(TestExecution)
        .filter(TestExecution.test_case_id == tc.id)
        .order_by(TestExecution.executed_at.asc())
        .all()
    )
    loaded_snap = db_session.get(PrioritySnapshot, snap.id)

    assert loaded_comp is not None and loaded_comp.last_changed_at is not None
    assert loaded_comp.last_changed_at.tzinfo == timezone.utc
    assert loaded_comp.last_changed_at == datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)

    assert loaded_tc is not None
    assert loaded_tc.created_at.tzinfo == timezone.utc
    assert loaded_tc.created_at == datetime(2026, 12, 1, 8, 30, 0, tzinfo=timezone.utc)

    assert [ex.status for ex in loaded_execs] == ["PASS", "FAIL"]
    assert all(ex.executed_at.tzinfo == timezone.utc for ex in loaded_execs)
    assert loaded_execs[1].executed_at < utc_dt

    assert loaded_snap is not None
    assert loaded_snap.calculated_at.tzinfo == timezone.utc
