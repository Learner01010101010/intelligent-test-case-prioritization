"""FastAPI routes for recording test execution outcomes and querying run history."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas import (
    BatchExecutionCreateIn,
    ExecutionCreateItemIn,
    ExecutionRecordResultOut,
    TestExecutionOut,
)
from app.services import execution_service

router = APIRouter(prefix="/api/executions", tags=["Executions"])


@router.post("", response_model=ExecutionRecordResultOut, status_code=status.HTTP_201_CREATED)
def record_execution_results(
    payload: BatchExecutionCreateIn | ExecutionCreateItemIn,
    db: Session = Depends(get_db),
) -> ExecutionRecordResultOut:
    """Record one or more execution outcomes and trigger incremental IndexedMaxHeap re-ranking."""
    items = payload.executions if isinstance(payload, BatchExecutionCreateIn) else [payload]
    try:
        return execution_service.record_executions(db, items)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get("", response_model=list[TestExecutionOut])
def list_execution_history(
    test_case_id: int | None = Query(default=None, description="Filter history to a single test case ID."),
    execution_status: str | None = Query(default=None, alias="status", description="Filter by PASS, FAIL, SKIP, or ERROR."),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[TestExecutionOut]:
    """Retrieve execution history globally or for a specific test case."""
    return execution_service.list_executions(
        db=db,
        test_case_id=test_case_id,
        status=execution_status,
        limit=limit,
    )
