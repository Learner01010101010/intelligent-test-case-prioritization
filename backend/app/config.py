"""Configuration constants for scoring, risk tiers, and database settings."""

from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "prioritization.db"


@dataclass(frozen=True)
class ScoringWeights:
    """Weights for the 6-factor 0-100 prioritization model (sum = 100)."""

    failure_frequency: float = 25.0
    recent_failures_and_streak: float = 25.0
    business_criticality: float = 20.0
    component_change_impact: float = 18.0
    execution_efficiency: float = 7.0
    dependency_centrality: float = 5.0


@dataclass(frozen=True)
class ScoringConstants:
    """Hyperparameters for failure decay, blast-radius decay, and thresholds."""

    frequency_window: int = 20
    recency_window: int = 8
    recency_decay_lambda: float = 0.65
    streak_cap: int = 3
    blast_radius_hop_decay: float = 0.60
    critical_threshold: float = 75.0
    high_threshold: float = 50.0
    medium_threshold: float = 25.0


WEIGHTS = ScoringWeights()
CONSTANTS = ScoringConstants()
DATABASE_URL = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
