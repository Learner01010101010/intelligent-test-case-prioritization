"""FastAPI routes for dashboard KPIs, risk distribution, trends, and component hotspots."""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas import DashboardOut
from app.services import analytics_service

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard & Analytics"])


@router.get("", response_model=DashboardOut)
def get_dashboard(
    group_by: Literal["build", "date"] = Query(
        default="build",
        description="Aggregate failure trends by 'build' or 'date'.",
    ),
    db: Session = Depends(get_db),
) -> DashboardOut:
    """Return suite KPIs, risk distribution, failure trends, flaky alerts, movers, and hotspots."""
    return analytics_service.get_dashboard_summary(db=db, group_by=group_by)
