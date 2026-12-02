"""Deterministic, realistic seed dataset for the prioritization & risk engine."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import random

from sqlalchemy.orm import Session

from app.db.database import SessionLocal, init_db
from app.db.models import (
    BusinessCriticality,
    ChangeSeverity,
    Component,
    ComponentDependency,
    ExecutionStatus,
    PrioritySnapshot,
    TestCase,
    TestDependency,
    TestExecution,
)


@dataclass(frozen=True)
class SeedSummary:
    """Summary of seeded database records."""

    components: int
    component_dependencies: int
    test_cases: int
    test_dependencies: int
    executions: int
    skipped: bool = False


_COMPONENTS_DATA = [
    ("auth-service", "Identity", 1.4, True, ChangeSeverity.MAJOR.value),
    ("user-profile-api", "Identity", 1.1, False, ChangeSeverity.NONE.value),
    ("catalog-service", "Storefront", 1.0, False, ChangeSeverity.NONE.value),
    ("pricing-engine", "Storefront", 1.25, True, ChangeSeverity.MINOR.value),
    ("cart-api", "Checkout", 1.2, False, ChangeSeverity.NONE.value),
    ("payment-gateway", "Payments", 1.5, True, ChangeSeverity.MODERATE.value),
    ("order-orchestrator", "Checkout", 1.4, False, ChangeSeverity.NONE.value),
    ("checkout-ui", "Web", 1.3, False, ChangeSeverity.NONE.value),
    ("notification-worker", "Messaging", 0.9, False, ChangeSeverity.NONE.value),
]

# (component, depends_on_component)
_COMPONENT_EDGES = [
    ("user-profile-api", "auth-service"),
    ("pricing-engine", "catalog-service"),
    ("cart-api", "auth-service"),
    ("cart-api", "catalog-service"),
    ("cart-api", "pricing-engine"),
    ("payment-gateway", "auth-service"),
    ("order-orchestrator", "cart-api"),
    ("order-orchestrator", "payment-gateway"),
    ("order-orchestrator", "user-profile-api"),
    ("checkout-ui", "cart-api"),
    ("checkout-ui", "order-orchestrator"),
    ("checkout-ui", "auth-service"),
    ("notification-worker", "order-orchestrator"),
    ("notification-worker", "user-profile-api"),
]

# (code, title, component, criticality, est_duration_sec, behavior_pattern)
# Patterns: degrading, severe_degrading, flaky, improving, stable, occasional_skip, untested
_TEST_CASES_DATA = [
    ("TC-101", "JWT token issuance and signature verification", "auth-service", BusinessCriticality.CRITICAL.value, 6.0, "severe_degrading"),
    ("TC-102", "OAuth refresh token rotation and revocation", "auth-service", BusinessCriticality.CRITICAL.value, 12.0, "degrading"),
    ("TC-103", "MFA TOTP verification rate limiter", "auth-service", BusinessCriticality.HIGH.value, 18.0, "stable"),
    ("TC-104", "User profile fetch with RBAC claims", "user-profile-api", BusinessCriticality.HIGH.value, 9.0, "degrading"),
    ("TC-105", "Profile address update validation", "user-profile-api", BusinessCriticality.MEDIUM.value, 14.0, "improving"),
    ("TC-106", "Saved payment methods masking check", "user-profile-api", BusinessCriticality.HIGH.value, 11.0, "stable"),
    ("TC-107", "Catalog full-text search relevance ranking", "catalog-service", BusinessCriticality.MEDIUM.value, 28.0, "flaky"),
    ("TC-108", "SKU inventory reservation concurrency", "catalog-service", BusinessCriticality.HIGH.value, 42.0, "improving"),
    ("TC-109", "Product category pagination and sorting", "catalog-service", BusinessCriticality.LOW.value, 15.0, "stable"),
    ("TC-110", "Tiered promotional coupon calculation", "pricing-engine", BusinessCriticality.HIGH.value, 8.0, "degrading"),
    ("TC-111", "Multi-currency tax rounding precision", "pricing-engine", BusinessCriticality.HIGH.value, 10.0, "stable"),
    ("TC-112", "Bulk cart discount threshold rules", "pricing-engine", BusinessCriticality.MEDIUM.value, 16.0, "occasional_skip"),
    ("TC-113", "Add item to authenticated shopping cart", "cart-api", BusinessCriticality.CRITICAL.value, 7.5, "degrading"),
    ("TC-114", "Cart merge on anonymous-to-authenticated login", "cart-api", BusinessCriticality.HIGH.value, 24.0, "flaky"),
    ("TC-115", "Remove expired item from persisted cart", "cart-api", BusinessCriticality.MEDIUM.value, 13.0, "stable"),
    ("TC-116", "Card authorization with 3DS challenge", "payment-gateway", BusinessCriticality.CRITICAL.value, 22.0, "severe_degrading"),
    ("TC-117", "Idempotent payment capture retry handling", "payment-gateway", BusinessCriticality.CRITICAL.value, 19.0, "degrading"),
    ("TC-118", "Partial refund ledger reconciliation", "payment-gateway", BusinessCriticality.HIGH.value, 45.0, "improving"),
    ("TC-119", "End-to-end order placement saga", "order-orchestrator", BusinessCriticality.CRITICAL.value, 65.0, "degrading"),
    ("TC-120", "Order rollback on payment timeout", "order-orchestrator", BusinessCriticality.CRITICAL.value, 54.0, "flaky"),
    ("TC-121", "Order fulfillment webhook dispatch", "order-orchestrator", BusinessCriticality.HIGH.value, 31.0, "stable"),
    ("TC-122", "Checkout UI one-click purchase flow", "checkout-ui", BusinessCriticality.CRITICAL.value, 95.0, "degrading"),
    ("TC-123", "Checkout UI invalid card inline error state", "checkout-ui", BusinessCriticality.MEDIUM.value, 48.0, "stable"),
    ("TC-124", "Checkout UI mobile viewport responsive layout", "checkout-ui", BusinessCriticality.LOW.value, 120.0, "occasional_skip"),
    ("TC-125", "Order confirmation email template rendering", "notification-worker", BusinessCriticality.MEDIUM.value, 21.0, "flaky"),
    ("TC-126", "SMS delivery dead-letter queue retry", "notification-worker", BusinessCriticality.LOW.value, 36.0, "improving"),
    ("TC-127", "Nightly full-regression invoice archive batch", "order-orchestrator", BusinessCriticality.LOW.value, 210.0, "stable"),
    ("TC-128", "Passkey WebAuthn login flow (new feature)", "auth-service", BusinessCriticality.HIGH.value, 16.0, "untested"),
]

# (test_code, depends_on_test_code)
_TEST_EDGES = [
    ("TC-102", "TC-101"),
    ("TC-104", "TC-101"),
    ("TC-106", "TC-101"),
    ("TC-113", "TC-101"),
    ("TC-114", "TC-102"),
    ("TC-114", "TC-113"),
    ("TC-116", "TC-101"),
    ("TC-117", "TC-116"),
    ("TC-119", "TC-113"),
    ("TC-119", "TC-116"),
    ("TC-120", "TC-116"),
    ("TC-122", "TC-113"),
    ("TC-122", "TC-119"),
    ("TC-125", "TC-119"),
]

_PATTERN_SEQUENCES: dict[str, list[str]] = {
    # 12 builds chronologically (index 0 oldest -> index 11 newest)
    "severe_degrading": [
        "PASS", "PASS", "PASS", "PASS", "PASS", "PASS",
        "PASS", "FAIL", "FAIL", "ERROR", "FAIL", "FAIL",
    ],
    "degrading": [
        "PASS", "PASS", "PASS", "PASS", "PASS", "PASS",
        "PASS", "PASS", "FAIL", "PASS", "FAIL", "FAIL",
    ],
    "flaky": [
        "PASS", "FAIL", "PASS", "ERROR", "PASS", "FAIL",
        "PASS", "FAIL", "PASS", "FAIL", "ERROR", "PASS",
    ],
    "improving": [
        "FAIL", "FAIL", "ERROR", "FAIL", "FAIL", "PASS",
        "PASS", "PASS", "PASS", "PASS", "PASS", "PASS",
    ],
    "stable": [
        "PASS", "PASS", "PASS", "PASS", "PASS", "PASS",
        "PASS", "PASS", "PASS", "PASS", "PASS", "PASS",
    ],
    "occasional_skip": [
        "PASS", "SKIP", "PASS", "PASS", "SKIP", "PASS",
        "PASS", "PASS", "SKIP", "PASS", "PASS", "PASS",
    ],
}


def seed_database(db: Session, force: bool = False) -> SeedSummary:
    """Populate SQLite with realistic components, dependencies, test cases, and 300+ runs."""
    existing_components = db.query(Component).count()
    if existing_components > 0 and not force:
        return SeedSummary(
            components=existing_components,
            component_dependencies=db.query(ComponentDependency).count(),
            test_cases=db.query(TestCase).count(),
            test_dependencies=db.query(TestDependency).count(),
            executions=db.query(TestExecution).count(),
            skipped=True,
        )

    if force:
        db.query(PrioritySnapshot).delete()
        db.query(TestExecution).delete()
        db.query(TestDependency).delete()
        db.query(TestCase).delete()
        db.query(ComponentDependency).delete()
        db.query(Component).delete()
        db.flush()

    base_time = datetime(2026, 11, 19, 9, 0, tzinfo=timezone.utc)
    recent_change_time = base_time + timedelta(days=11, hours=2)

    comp_map: dict[str, Component] = {}
    for name, team, crit_w, changed, severity in _COMPONENTS_DATA:
        comp = Component(
            name=name,
            owner_team=team,
            criticality_weight=crit_w,
            has_recent_change=changed,
            change_severity=severity,
            last_changed_at=recent_change_time if changed else None,
        )
        db.add(comp)
        comp_map[name] = comp
    db.flush()

    comp_edges_count = 0
    for comp_name, dep_name in _COMPONENT_EDGES:
        db.add(
            ComponentDependency(
                component_id=comp_map[comp_name].id,
                depends_on_component_id=comp_map[dep_name].id,
            )
        )
        comp_edges_count += 1

    test_map: dict[str, TestCase] = {}
    pattern_by_code: dict[str, str] = {}
    for code, title, comp_name, crit, duration, pattern in _TEST_CASES_DATA:
        tc = TestCase(
            code=code,
            title=title,
            description=f"Automated verification for {title.lower()} in {comp_name}.",
            component_id=comp_map[comp_name].id,
            business_criticality=crit,
            estimated_duration_sec=duration,
            is_active=True,
            created_at=base_time - timedelta(days=3),
        )
        db.add(tc)
        test_map[code] = tc
        pattern_by_code[code] = pattern
    db.flush()

    test_edges_count = 0
    for tc_code, dep_code in _TEST_EDGES:
        db.add(
            TestDependency(
                test_case_id=test_map[tc_code].id,
                depends_on_test_id=test_map[dep_code].id,
            )
        )
        test_edges_count += 1

    rng = random.Random(42)
    executions_count = 0
    num_builds = 12

    for build_idx in range(num_builds):
        build_version = f"v2.4.{build_idx}"
        commit_sha = f"{rng.randrange(16**7):07x}"
        build_time = base_time + timedelta(days=build_idx)

        for test_idx, (code, _, _, _, est_dur, _) in enumerate(_TEST_CASES_DATA):
            pattern = pattern_by_code[code]
            if pattern == "untested":
                continue

            status = _PATTERN_SEQUENCES[pattern][build_idx]
            jitter = rng.uniform(0.85, 1.25)
            duration_sec = 0.0 if status == ExecutionStatus.SKIP.value else round(est_dur * jitter, 2)
            note = (
                "Assertion mismatch after upstream payload change"
                if status == ExecutionStatus.FAIL.value
                else "Upstream gateway timeout (504)"
                if status == ExecutionStatus.ERROR.value
                else ""
            )

            db.add(
                TestExecution(
                    test_case_id=test_map[code].id,
                    status=status,
                    duration_sec=duration_sec,
                    build_version=build_version,
                    commit_sha=commit_sha,
                    notes=note,
                    executed_at=build_time + timedelta(minutes=test_idx * 2),
                )
            )
            executions_count += 1

    db.commit()
    return SeedSummary(
        components=len(comp_map),
        component_dependencies=comp_edges_count,
        test_cases=len(test_map),
        test_dependencies=test_edges_count,
        executions=executions_count,
        skipped=False,
    )


if __name__ == "__main__":
    init_db()
    with SessionLocal() as session:
        summary = seed_database(session, force=True)
    print(f"Seeded database: {summary}")
