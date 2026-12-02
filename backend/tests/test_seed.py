"""Verification tests for the Day 2 realistic seed dataset."""

from sqlalchemy.orm import Session

from app.db.database import create_db_engine, init_db
from app.db.models import ComponentDependency, TestDependency
from app.db.seed import seed_database
from app.engine.graph import DependencyGraph


def test_seed_database_populates_valid_dags_and_is_idempotent() -> None:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)

    with Session(engine) as session:
        first = seed_database(session)
        assert not first.skipped
        assert first.components == 9
        assert first.component_dependencies == 14
        assert first.test_cases == 28
        assert first.test_dependencies == 14
        assert first.executions == 324

        # Second call without force skips cleanly
        second = seed_database(session, force=False)
        assert second.skipped
        assert second.executions == 324

        # Both dependency graphs must be valid DAGs (acyclic)
        comp_graph = DependencyGraph()
        for edge in session.query(ComponentDependency).all():
            comp_graph.add_edge(edge.component_id, edge.depends_on_component_id)
        assert comp_graph.has_cycle() is None

        test_graph = DependencyGraph()
        for edge in session.query(TestDependency).all():
            test_graph.add_edge(edge.test_case_id, edge.depends_on_test_id)
        assert test_graph.has_cycle() is None

        # force=True cleanly replaces without duplicating
        refreshed = seed_database(session, force=True)
        assert not refreshed.skipped
        assert refreshed.executions == 324
