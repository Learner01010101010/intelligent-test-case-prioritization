"""Service for recording test executions and triggering incremental priority updates."""

from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy.orm import Session, joinedload

from app.db.models import TestCase, TestExecution
from app.schemas import ExecutionCreateItemIn, ExecutionRecordResultOut, TestExecutionOut
from app.services import prioritization_service


def record_executions(
    db: Session,
    items: Sequence[ExecutionCreateItemIn],
) -> ExecutionRecordResultOut:
    """Persist one or more test execution outcomes and incrementally re-rank via IndexedMaxHeap."""
    if not items:
        raise ValueError("At least one execution item is required")

    requested_ids = {item.test_case_id for item in items}
    tests = (
        db.query(TestCase)
        .filter(TestCase.id.in_(list(requested_ids)))
        .all()
    )
    tests_by_id = {t.id: t for t in tests}
    missing = sorted(requested_ids - set(tests_by_id.keys()))
    if missing:
        raise LookupError(f"TestCase ID(s) not found: {missing}")

    now = datetime.now(timezone.utc)
    created_rows: list[TestExecution] = []
    for item in items:
        row = TestExecution(
            test_case_id=item.test_case_id,
            status=item.status.value,
            duration_sec=item.duration_sec,
            build_version=item.build_version,
            commit_sha=item.commit_sha,
            notes=item.notes,
            executed_at=item.executed_at or now,
        )
        db.add(row)
        created_rows.append(row)

    db.commit()
    for row in created_rows:
        db.refresh(row)

    affected_ids = sorted(requested_ids)
    updated_ranks = prioritization_service.update_for_test_executions(db, affected_ids)

    recorded_out = [
        TestExecutionOut(
            id=row.id,
            test_case_id=row.test_case_id,
            test_code=tests_by_id[row.test_case_id].code,
            test_title=tests_by_id[row.test_case_id].title,
            status=row.status,
            duration_sec=row.duration_sec,
            build_version=row.build_version,
            commit_sha=row.commit_sha,
            notes=row.notes,
            executed_at=row.executed_at,
        )
        for row in created_rows
    ]

    total_active = db.query(TestCase).filter(TestCase.is_active.is_(True)).count()
    return ExecutionRecordResultOut(
        recorded=recorded_out,
        recalculated_tests=total_active,
        updated_ranks=updated_ranks,
    )


def list_executions(
    db: Session,
    test_case_id: int | None = None,
    status: str | None = None,
    limit: int = 100,
) -> list[TestExecutionOut]:
    """Return recent execution history globally or filtered by test case / status."""
    query = (
        db.query(TestExecution)
        .options(joinedload(TestExecution.test_case))
        .order_by(TestExecution.executed_at.desc(), TestExecution.id.desc())
    )
    if test_case_id is not None:
        query = query.filter(TestExecution.test_case_id == test_case_id)
    if status:
        query = query.filter(TestExecution.status == status.upper())

    rows = query.limit(max(1, min(limit, 500))).all()
    return [
        TestExecutionOut(
            id=row.id,
            test_case_id=row.test_case_id,
            test_code=row.test_case.code if row.test_case else f"TC-{row.test_case_id}",
            test_title=row.test_case.title if row.test_case else "Unknown",
            status=row.status,
            duration_sec=row.duration_sec,
            build_version=row.build_version,
            commit_sha=row.commit_sha,
            notes=row.notes,
            executed_at=row.executed_at,
        )
        for row in rows
    ]
