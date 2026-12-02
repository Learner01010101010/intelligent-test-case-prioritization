"""FastAPI routes for component dependency graph, cycle validation, and impact simulation."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import ChangeSeverity, Component, ComponentDependency
from app.engine.graph import CycleDetectedError, DependencyGraph
from app.schemas import (
    ComponentChangeIn,
    ComponentChangeResponseOut,
    ComponentDependencyCreateIn,
    ComponentDependencyEdgeOut,
    ComponentGraphOut,
)
from app.services import analytics_service, prioritization_service

router = APIRouter(prefix="/api/components", tags=["Components & Impact"])


@router.get("", response_model=ComponentGraphOut)
def get_components_graph(db: Session = Depends(get_db)) -> ComponentGraphOut:
    """Return all software components, dependency edges, and current BFS blast-radius metrics."""
    return analytics_service.get_component_graph_summary(db)


@router.post(
    "/dependencies",
    response_model=ComponentDependencyEdgeOut,
    status_code=status.HTTP_201_CREATED,
)
def add_component_dependency(
    payload: ComponentDependencyCreateIn,
    db: Session = Depends(get_db),
) -> ComponentDependencyEdgeOut:
    """Create a directed component dependency edge after validating acyclicity with 3-color DFS."""
    comp = db.get(Component, payload.component_id)
    dep_comp = db.get(Component, payload.depends_on_component_id)
    if comp is None or dep_comp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Both component_id and depends_on_component_id must exist",
        )

    existing = (
        db.query(ComponentDependency)
        .filter(
            ComponentDependency.component_id == payload.component_id,
            ComponentDependency.depends_on_component_id == payload.depends_on_component_id,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Component dependency edge already exists",
        )

    graph = DependencyGraph()
    for row in db.query(Component.id).all():
        graph.add_node(row[0])
    for edge in db.query(ComponentDependency).all():
        graph.add_edge(edge.component_id, edge.depends_on_component_id, validate_cycle=False)

    try:
        graph.add_edge(payload.component_id, payload.depends_on_component_id, validate_cycle=True)
    except CycleDetectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    edge = ComponentDependency(
        component_id=payload.component_id,
        depends_on_component_id=payload.depends_on_component_id,
    )
    db.add(edge)
    db.commit()
    db.refresh(edge)

    prioritization_service.recalculate_all(db)

    return ComponentDependencyEdgeOut(
        id=edge.id,
        component_id=comp.id,
        component_name=comp.name,
        depends_on_component_id=dep_comp.id,
        depends_on_component_name=dep_comp.name,
    )


@router.patch("/{component_id}/change", response_model=ComponentChangeResponseOut)
def update_or_simulate_component_change(
    component_id: int,
    payload: ComponentChangeIn,
    db: Session = Depends(get_db),
) -> ComponentChangeResponseOut:
    """Update or simulate a component change status and return impacted test deltas."""
    comp = db.get(Component, component_id)
    if comp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Component {component_id} not found",
        )

    effective_severity = (
        payload.change_severity.value
        if payload.has_recent_change
        else ChangeSeverity.NONE.value
    )
    if payload.has_recent_change and effective_severity == ChangeSeverity.NONE.value:
        effective_severity = ChangeSeverity.MODERATE.value

    overrides = {component_id: (payload.has_recent_change, effective_severity)}

    if payload.simulate_only:
        affected = prioritization_service.simulate_component_change_impact(db, overrides)
        graph_out = analytics_service.get_component_graph_summary(db, component_overrides=overrides)
        return ComponentChangeResponseOut(
            simulated=True,
            components=graph_out.components,
            affected_tests=affected,
        )

    # Preview deltas before persisting so caller sees exact before->after shifts.
    affected = prioritization_service.simulate_component_change_impact(db, overrides)
    comp.has_recent_change = payload.has_recent_change
    comp.change_severity = effective_severity
    comp.last_changed_at = datetime.now(timezone.utc) if payload.has_recent_change else None
    db.commit()

    prioritization_service.recalculate_all(db)
    graph_out = analytics_service.get_component_graph_summary(db)

    return ComponentChangeResponseOut(
        simulated=False,
        components=graph_out.components,
        affected_tests=affected,
    )
