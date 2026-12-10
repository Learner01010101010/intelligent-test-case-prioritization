"""SQLAlchemy ORM models and domain enums for prioritization and risk analysis."""

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class ChangeSeverity(StrEnum):
    """Severity of a recent component modification."""

    NONE = "NONE"
    MINOR = "MINOR"
    MODERATE = "MODERATE"
    MAJOR = "MAJOR"


class BusinessCriticality(StrEnum):
    """Business criticality tier of a test case."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ExecutionStatus(StrEnum):
    """Outcome of a single test case execution."""

    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"
    ERROR = "ERROR"


class RiskLevel(StrEnum):
    """Classified risk tier derived from the 0-100 priority score."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator[datetime]):
    """Store and return timezone-aware UTC datetimes even on SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, _dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, _dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Component(Base):
    """Software module or service owned by a team and targeted by test cases."""

    __tablename__ = "components"
    __table_args__ = (
        CheckConstraint("criticality_weight > 0.0", name="ck_components_criticality_pos"),
        CheckConstraint(
            "change_severity IN ('NONE', 'MINOR', 'MODERATE', 'MAJOR')",
            name="ck_components_change_severity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    owner_team: Mapped[str] = mapped_column(String(120), nullable=False, default="Platform")
    criticality_weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    has_recent_change: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    change_severity: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ChangeSeverity.NONE.value
    )
    last_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    test_cases: Mapped[list["TestCase"]] = relationship(
        "TestCase", back_populates="component", cascade="all, delete-orphan"
    )
    dependencies: Mapped[list["ComponentDependency"]] = relationship(
        "ComponentDependency",
        foreign_keys="ComponentDependency.component_id",
        back_populates="component",
        cascade="all, delete-orphan",
    )
    dependents: Mapped[list["ComponentDependency"]] = relationship(
        "ComponentDependency",
        foreign_keys="ComponentDependency.depends_on_component_id",
        back_populates="depends_on_component",
        cascade="all, delete-orphan",
    )


class ComponentDependency(Base):
    """Directed edge: component_id depends on depends_on_component_id."""

    __tablename__ = "component_dependencies"
    __table_args__ = (
        UniqueConstraint(
            "component_id",
            "depends_on_component_id",
            name="uq_component_dependency_edge",
        ),
        CheckConstraint(
            "component_id != depends_on_component_id",
            name="ck_component_no_self_loop",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    depends_on_component_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )

    component: Mapped["Component"] = relationship(
        "Component", foreign_keys=[component_id], back_populates="dependencies"
    )
    depends_on_component: Mapped["Component"] = relationship(
        "Component", foreign_keys=[depends_on_component_id], back_populates="dependents"
    )


class TestCase(Base):
    """Automated or manual test case mapped to a software component."""

    __test__ = False
    __tablename__ = "test_cases"
    __table_args__ = (
        CheckConstraint(
            "business_criticality IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_test_cases_criticality",
        ),
        CheckConstraint("estimated_duration_sec > 0.0", name="ck_test_cases_duration_pos"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    component_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_criticality: Mapped[str] = mapped_column(
        String(16), nullable=False, default=BusinessCriticality.MEDIUM.value
    )
    estimated_duration_sec: Mapped[float] = mapped_column(Float, nullable=False, default=30.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=_utc_now
    )

    component: Mapped["Component"] = relationship("Component", back_populates="test_cases")
    executions: Mapped[list["TestExecution"]] = relationship(
        "TestExecution",
        back_populates="test_case",
        cascade="all, delete-orphan",
        order_by="TestExecution.executed_at.desc()",
    )
    snapshots: Mapped[list["PrioritySnapshot"]] = relationship(
        "PrioritySnapshot",
        back_populates="test_case",
        cascade="all, delete-orphan",
        order_by="PrioritySnapshot.calculated_at.desc()",
    )
    prerequisites: Mapped[list["TestDependency"]] = relationship(
        "TestDependency",
        foreign_keys="TestDependency.test_case_id",
        back_populates="test_case",
        cascade="all, delete-orphan",
    )
    dependents: Mapped[list["TestDependency"]] = relationship(
        "TestDependency",
        foreign_keys="TestDependency.depends_on_test_id",
        back_populates="depends_on_test",
        cascade="all, delete-orphan",
    )


class TestDependency(Base):
    """Directed edge: test_case_id requires depends_on_test_id to execute first."""

    __test__ = False
    __tablename__ = "test_dependencies"
    __table_args__ = (
        UniqueConstraint(
            "test_case_id",
            "depends_on_test_id",
            name="uq_test_dependency_edge",
        ),
        CheckConstraint(
            "test_case_id != depends_on_test_id",
            name="ck_test_no_self_loop",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    test_case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    depends_on_test_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )

    test_case: Mapped["TestCase"] = relationship(
        "TestCase", foreign_keys=[test_case_id], back_populates="prerequisites"
    )
    depends_on_test: Mapped["TestCase"] = relationship(
        "TestCase", foreign_keys=[depends_on_test_id], back_populates="dependents"
    )


class TestExecution(Base):
    """Historical execution record for a test case."""

    __test__ = False
    __tablename__ = "test_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PASS', 'FAIL', 'SKIP', 'ERROR')",
            name="ck_test_executions_status",
        ),
        CheckConstraint("duration_sec >= 0.0", name="ck_test_executions_duration_nonneg"),
        Index("ix_test_executions_case_time", "test_case_id", "executed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    test_case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    duration_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    build_version: Mapped[str] = mapped_column(String(64), nullable=False, default="local")
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    executed_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=_utc_now, index=True
    )

    test_case: Mapped["TestCase"] = relationship("TestCase", back_populates="executions")


class PrioritySnapshot(Base):
    """Persisted priority score, risk tier, ranking, and explainability breakdown."""

    __tablename__ = "priority_snapshots"
    __table_args__ = (
        CheckConstraint(
            "priority_score >= 0.0 AND priority_score <= 100.0",
            name="ck_priority_snapshots_score_range",
        ),
        CheckConstraint(
            "risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_priority_snapshots_risk_level",
        ),
        CheckConstraint("rank_position >= 1", name="ck_priority_snapshots_rank_pos"),
        CheckConstraint("schedule_position >= 1", name="ck_priority_snapshots_schedule_pos"),
        Index("ix_priority_snapshots_case_time", "test_case_id", "calculated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    test_case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    rank_position: Mapped[int] = mapped_column(Integer, nullable=False)
    schedule_position: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_rank_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    breakdown_json: Mapped[str] = mapped_column(Text, nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=_utc_now, index=True
    )

    test_case: Mapped["TestCase"] = relationship("TestCase", back_populates="snapshots")
