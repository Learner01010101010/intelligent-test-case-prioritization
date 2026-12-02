"""FastAPI routes for test case ranking, scheduling, explainability, and time-boxing."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import Component, TestCase, TestDependency
from app.engine.graph import CycleDetectedError, DependencyGraph
from app.schemas import (
    RankedTestOut,
    SortField,
    TestCreateIn,
    TestDependencyCreateIn,
    TestDetailOut,
    TimeBoxPlanOut,
    TimeBoxRequestIn,
)
from app.services import prioritization_service

router = APIRouter(prefix="/api/tests", tags=["Tests & Prioritization"])


@router.get("", response_model=list[RankedTestOut])
def list_tests(
    mode: Literal["priority", "schedule"] = Query(
        default="priority",
        description="Ranking mode: 'priority' (IndexedMaxHeap) or 'schedule' (Kahn+Heap DAG order).",
    ),
    risk_level: str | None = Query(default=None, description="Filter by LOW, MEDIUM, HIGH, or CRITICAL."),
    component_id: int | None = Query(default=None, description="Filter by owning component ID."),
    trend: str | None = Query(default=None, description="Filter by DEGRADING, IMPROVING, FLAKY, or STABLE."),
    search: str | None = Query(default=None, description="Search by code, title, or component name."),
    sort_by: SortField | None = Query(default=None, description="Optional Merge Sort field override."),
    descending: bool = Query(default=True, description="Sort direction when sort_by is provided."),
    db: Session = Depends(get_db),
) -> list[RankedTestOut]:
    """Return prioritized or dependency-scheduled test cases with explainability summaries."""
    return prioritization_service.get_ranked_tests(
        db=db,
        mode=mode,
        risk_level=risk_level,
        component_id=component_id,
        trend=trend,
        search=search,
        sort_by=sort_by,
        descending=descending,
    )


@router.post("/time-box", response_model=TimeBoxPlanOut)
def build_time_boxed_plan(
    payload: TimeBoxRequestIn,
    db: Session = Depends(get_db),
) -> TimeBoxPlanOut:
    """Select the highest-risk subset of tests that fit within a time budget."""
    return prioritization_service.plan_time_boxed_execution(db, payload)


@router.get("/{test_id}", response_model=TestDetailOut)
def get_test_detail(
    test_id: int,
    db: Session = Depends(get_db),
) -> TestDetailOut:
    """Return detailed 6-factor score breakdown, dependency graph links, and execution history."""
    detail = prioritization_service.get_test_detail(db, test_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Test case {test_id} not found",
        )
    return detail


@router.post("", response_model=TestDetailOut, status_code=status.HTTP_201_CREATED)
def create_test_case(
    payload: TestCreateIn,
    db: Session = Depends(get_db),
) -> TestDetailOut:
    """Create a new test case, validate prerequisites, and recalculate suite priorities."""
    component = db.get(Component, payload.component_id)
    if component is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Component {payload.component_id} not found",
        )

    existing_code = db.query(TestCase).filter(TestCase.code == payload.code).first()
    if existing_code is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Test code '{payload.code}' already exists",
        )

    unique_prereqs = list(dict.fromkeys(payload.prerequisite_ids))
    if unique_prereqs:
        found_prereqs = db.query(TestCase.id).filter(TestCase.id.in_(unique_prereqs)).all()
        found_ids = {row[0] for row in found_prereqs}
        missing = sorted(set(unique_prereqs) - found_ids)
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Prerequisite test ID(s) not found: {missing}",
            )

    tc = TestCase(
        code=payload.code,
        title=payload.title,
        description=payload.description,
        component_id=payload.component_id,
        business_criticality=payload.business_criticality.value,
        estimated_duration_sec=payload.estimated_duration_sec,
        is_active=True,
    )
    db.add(tc)
    db.flush()

    for prereq_id in unique_prereqs:
        db.add(TestDependency(test_case_id=tc.id, depends_on_test_id=prereq_id))

    db.commit()
    prioritization_service.recalculate_all(db)
    detail = prioritization_service.get_test_detail(db, tc.id)
    assert detail is not None
    return detail


@router.post("/{test_id}/dependencies", response_model=TestDetailOut, status_code=status.HTTP_201_CREATED)
def add_test_dependency(
    test_id: int,
    payload: TestDependencyCreateIn,
    db: Session = Depends(get_db),
) -> TestDetailOut:
    """Add a prerequisite edge (test_id depends on depends_on_test_id) after DAG cycle check."""
    tc = db.get(TestCase, test_id)
    prereq = db.get(TestCase, payload.depends_on_test_id)
    if tc is None or prereq is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Both test_id and depends_on_test_id must exist",
        )

    existing = (
        db.query(TestDependency)
        .filter(
            TestDependency.test_case_id == test_id,
            TestDependency.depends_on_test_id == payload.depends_on_test_id,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Test dependency edge already exists",
        )

    graph = DependencyGraph()
    for row in db.query(TestCase.id).all():
        graph.add_node(row[0])
    for edge in db.query(TestDependency).all():
        graph.add_edge(edge.test_case_id, edge.depends_on_test_id, validate_cycle=False)

    try:
        graph.add_edge(test_id, payload.depends_on_test_id, validate_cycle=True)
    except CycleDetectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    db.add(
        TestDependency(
            test_case_id=test_id,
            depends_on_test_id=payload.depends_on_test_id,
        )
    )
    db.commit()
    prioritization_service.recalculate_all(db)

    detail = prioritization_service.get_test_detail(db, test_id)
    assert detail is not None
    return detail
